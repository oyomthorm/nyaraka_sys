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
        raise NotImplementedError("aegis_freq extract lands in session 7c")