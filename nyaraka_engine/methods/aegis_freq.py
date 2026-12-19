"""aegis_freq — position-modulation watermark (v0.2, in development).

Session 7b (Batch 8e): embed() via TJ kerning perturbations.

Algorithm:
  - 76-byte payload → 608 bits
  - 3x repetition → 1824 code bits
  - assign bit[i] to glyph[i] in reading order
  - bit=0 → perturb glyph x by +0.15pt; bit=1 → -0.15pt
  - perturbation implemented as TJ kerning offsets (x-only)
  - recovery (session 7c): infer natural x from inter-glyph spacing,
    recover bit per glyph, majority vote per 3-glyph group

Requirements:
  - Page 1 must have ≥1824 glyphs (else ValueError with hint)
  - Single font per page recommended for accurate perturbation unit
    (mixed-font case uses first span's font size)

Status: embed works; extract raises NotImplementedError until session 7c.
"""
import numpy as np
import pymupdf

from nyaraka.services.fingerprint import PAYLOAD_LEN
from nyaraka_engine.base import WatermarkMethod
from nyaraka_engine.methods._pdf_stream import (
    tokenize,
    find_TJ_arrays,
    count_TJ_glyphs,
    build_TJ_with_perturbations,
)

EPS_PT = 0.15  # ±0.15pt per design doc
REPETITION = 3


class AegisFreqMethod(WatermarkMethod):
    """Position-modulation watermark. Covert. 7b: embed; 7c: extract."""

    name = "aegis_freq"
    detectable_by_recipient = False
    survives = ["pdf_resave", "mild_compression"]

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        if len(payload) != PAYLOAD_LEN:
            raise ValueError(
                f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}"
            )

        # 1. Payload → bits → 3x repetition → 1824 code bits
        payload_bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
        code_bits = np.repeat(payload_bits, REPETITION)
        n_code_bits = len(code_bits)

        # 2. Open PDF, count glyphs, get font size
        doc = pymupdf.open(source_path)
        try:
            page = doc[0]
            raw = page.get_text("rawdict")

            n_glyphs = 0
            font_size = None
            for block in raw["blocks"]:
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        n_glyphs += len(span["chars"])
                        if font_size is None:
                            font_size = span.get("size", 12.0)

            if font_size is None:
                raise ValueError("no glyphs found on page 1")

            if n_glyphs < n_code_bits:
                raise ValueError(
                    f"page 1 has {n_glyphs} glyphs; aegis_freq needs {n_code_bits} "
                    f"(1824 for 3x repetition of 608 payload bits). For short "
                    f"documents, use pymupdf_text_ocr instead."
                )

            # 3. Perturbation magnitude in PDF kerning units
            eps_units = EPS_PT * 1000.0 / font_size

            # 4. Bit → glyph → perturbation
            perturbations: dict[int, float] = {}
            for i in range(n_code_bits):
                perturbations[i] = +eps_units if code_bits[i] == 0 else -eps_units

            # 5. Get TJ arrays from concatenated page content
            content = page.read_contents()
            tj_arrays = find_TJ_arrays(content)
            if not tj_arrays:
                raise ValueError("no TJ arrays found in page 1 content")

            # 6. Map glyphs to arrays (concatenated order)
            array_info = []
            cumulative = 0
            for tj in tj_arrays:
                arr_bytes = content[tj["arr_start"]:tj["arr_end"]]
                n = count_TJ_glyphs(arr_bytes)
                array_info.append((tj, cumulative, n))
                cumulative += n

            if cumulative < n_code_bits:
                raise ValueError(
                    f"TJ arrays contain {cumulative} glyphs; need {n_code_bits}"
                )

            # 7. Modify arrays in reverse (highest offsets first - earlier
            # offsets stay valid)
            new_content = content
            for tj, gstart, n in reversed(array_info):
                arr_start, arr_end = tj["arr_start"], tj["arr_end"]
                arr_bytes = new_content[arr_start:arr_end]

                local_perturbations = {
                    local_i: perturbations[gstart + local_i]
                    for local_i in range(n)
                    if (gstart + local_i) in perturbations
                }

                if local_perturbations:
                    new_arr = build_TJ_with_perturbations(arr_bytes, local_perturbations)
                    new_content = (
                        new_content[:arr_start] + new_arr + new_content[arr_end:]
                    )

            # 8. Write back - put full modified content in first xref, clear rest
            xrefs = page.get_contents()
            if not xrefs:
                raise ValueError("no content streams to update")
            doc.update_stream(xrefs[0], new_content)
            for x in xrefs[1:]:
                doc.update_stream(x, b"")

            # 9. Save
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()

    def extract(self, watermarked_path: str) -> bytes | None:
        """Extract the AEAD payload, or None if not recoverable.

        Algorithm (session 7c):
          1. Read all TJ arrays from page 1 content stream
          2. Walk glyphs in content-stream order, tracking cumulative
             kerning applied before each glyph
          3. eps_pt = -cumulative_kerning * font_size / 1000
          4. |eps_pt| < 0.05 -> ambiguous (unmarked glyph, skip)
             eps_pt > 0.05  -> bit 0 (glyph was shifted right)
             eps_pt < -0.05 -> bit 1 (glyph was shifted left)
          5. Take first 1824 code bits, majority-vote per 3 -> 608 payload bits
          6. Pack into 76 bytes

        Returns None if:
          - page 1 has < 1824 glyphs (marked docs always have >= 1824)
          - >50% of first 1824 code bits are ambiguous (no mark present)
        """
        doc = pymupdf.open(watermarked_path)
        try:
            page = doc[0]

            # Font size (for kerning unit conversion)
            raw = page.get_text("rawdict")
            font_size = None
            for block in raw["blocks"]:
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        if font_size is None:
                            font_size = span.get("size", 12.0)

            if font_size is None:
                return None

            content = page.read_contents()
            tj_arrays = find_TJ_arrays(content)
            if not tj_arrays:
                return None

            all_bits: list[int] = []
            all_ambiguous: list[bool] = []

            for tj in tj_arrays:
                arr_bytes = content[tj["arr_start"]:tj["arr_end"]]
                inner = arr_bytes[1:-1]
                cumulative = 0.0

                for kind, val, start, end in tokenize(inner):
                    if kind == "number":
                        cumulative += val
                    elif kind == "hex":
                        n = (end - start - 2) // 2
                        for _ in range(n):
                            eps_units = -cumulative
                            eps_pt = eps_units * font_size / 1000.0
                            if abs(eps_pt) < 0.05:
                                all_bits.append(0)  # placeholder
                                all_ambiguous.append(True)
                            elif eps_pt > 0:
                                all_bits.append(0)  # shift right -> bit 0
                                all_ambiguous.append(False)
                            else:
                                all_bits.append(1)  # shift left -> bit 1
                                all_ambiguous.append(False)

            if len(all_bits) < 1824:
                return None

            # Too many ambiguous = likely no mark
            if sum(all_ambiguous[:1824]) > 1824 * 0.5:
                return None

            # Majority vote per 3 -> 608 payload bits
            code_bits = all_bits[:1824]
            payload_bits: list[int] = []
            for i in range(0, 1824, 3):
                group = code_bits[i:i + 3]
                payload_bits.append(1 if sum(group) >= 2 else 0)

            # Pack 608 bits into 76 bytes (MSB first, matches np.packbits)
            payload = bytearray(76)
            for byte_i in range(76):
                byte_val = 0
                for bit_j in range(8):
                    byte_val = (byte_val << 1) | payload_bits[byte_i * 8 + bit_j]
                payload[byte_i] = byte_val

            return bytes(payload)
        finally:
            doc.close()