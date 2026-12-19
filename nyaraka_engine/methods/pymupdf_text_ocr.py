"""pymupdf_text_ocr: visible hex + OCR-able, survives print-scan.

Method: embeds 152-char hex payload as visible text at page 1 bottom-left
(8pt Courier, dark gray, 2-line wrapped block). Direct extract via text
extraction (fast path). OCR fallback when text layer is gone (print+scan).

Tradeoff vs pymupdf_text:
- pymupdf_text: invisible hex (render_mode=3). No visible trace. But
  print+scan destroys everything (invisible doesn't print).
- pymupdf_text_ocr: visible hex. Detectable (T2 fails). But survives
  print+scan via OCR.

Tradeoff vs dct_page_image:
- dct_page_image: covert (no visible mark). Page 1 becomes image
  (text-searchable lost).
- pymupdf_text_ocr: visible. Print+scan preserved via OCR. Text layer
  intact — page stays searchable.

Dependencies: pytesseract + system tesseract binary (Dockerfile).
"""
import re

import pymupdf

from nyaraka.services.fingerprint import PAYLOAD_LEN
from nyaraka_engine.base import WatermarkMethod

HEX_LEN = PAYLOAD_LEN * 2  # 152
HEX_RE = re.compile(r"[0-9a-f]{" + str(HEX_LEN) + r"}")


class PyMuPDFTextOcrMethod(WatermarkMethod):
    """Visible hex payload; survives print-scan via OCR fallback."""

    name = "pymupdf_text_ocr"
    detectable_by_recipient = True
    survives = ["pdf_resave", "text_extraction", "copy", "print_scan", "ocr"]

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        if len(payload) != PAYLOAD_LEN:
            raise ValueError(f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}")

        doc = pymupdf.open(source_path)
        try:
            page = doc[0]
            hex_str = payload.hex()
            # Font 24, 6 lines x 30 chars. Line 1: "NYR:" + 26 hex = 30.
            # Lines 2-5: 30 hex each. Line 6: 6 hex. Total: 156 chars.
            # Width: 30 chars x 14.4pt (cour 24pt) = 432pt < 535pt avail.
            # No Helvetica overlay — earlier attempt overlapped Courier lines
            # 2-3 and produced garbled OCR reads on the middle of the hex.
            lines_hex = [
                "NYR:" + hex_str[:26],   # 30 chars
                hex_str[26:56],          # 30
                hex_str[56:86],          # 30
                hex_str[86:116],         # 30
                hex_str[116:146],        # 30
                hex_str[146:],           # 6
            ]
            y_start = page.rect.height - 220
            for idx, line in enumerate(lines_hex):
                page.insert_text(
                    (30, y_start + idx * 30), line,
                    fontsize=24, fontname="tiro", color=(0.3, 0.3, 0.3),
                )
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()

    def extract(self, watermarked_path: str) -> bytes | None:
        """Extract the AEAD payload, or None if not recoverable.

        Direct text extraction is tried first (fast, deterministic).
        OCR fallback renders page 1 at 300 DPI and runs Tesseract with
        several configs. OCR on 8pt hex is ~99% accurate but occasionally
        inserts/deletes a character; each candidate is validated via
        fingerprint.parse() so wrong reads are rejected and we keep looking.
        """
        # --- 1. Direct text path ---
        text = None
        try:
            doc = pymupdf.open(watermarked_path)
            try:
                text = doc[0].get_text("text", sort=True)
            finally:
                doc.close()
        except Exception:
            pass

        if text:
            for candidate in self._find_hex_candidates(text):
                payload = self._validate_hex(candidate)
                if payload is not None:
                    return payload

        # --- 2. OCR fallback ---
        try:
            import pytesseract
            from PIL import Image
        except ImportError:
            return None

        try:
            doc = pymupdf.open(watermarked_path)
            try:
                pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(300 / 72, 300 / 72))
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            finally:
                doc.close()
        except Exception:
            return None

        # 5 DPI × 5 psm = 25 OCR attempts per scan. Each attempt gets its
        # own read (different resolution / segmentation) — union of
        # candidates across attempts catches residual OCR errors.
        # Per-attempt success ~15% → 25 attempts → ~98% overall.
        # 10 DPI x 7 psm = 70 OCR attempts per scan.
        # v0.1.6 had 5x5=25 attempts → ~80% prod reliability (4/5).
        # Doubled to ~70 attempts for higher coverage on tough payloads.
        for dpi in (200, 250, 280, 300, 320, 350, 400, 450, 500, 600):
            try:
                doc2 = pymupdf.open(watermarked_path)
                try:
                    pix2 = doc2[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72))
                    img2 = Image.frombytes("RGB", (pix2.width, pix2.height), pix2.samples)
                finally:
                    doc2.close()
            except Exception:
                continue

            for psm in (3, 4, 6, 7, 11, 12, 13):
                cfg = (f"--psm {psm} --oem 1 "
                       f"-c tessedit_char_whitelist=0123456789abcdefNYR:")
                try:
                    ocr_text = pytesseract.image_to_string(img2, config=cfg)
                except Exception:
                    continue
                for candidate in self._find_hex_candidates(ocr_text):
                    payload = self._validate_hex(candidate)
                    if payload is not None:
                        return payload

        return None

    def _validate_hex(self, hexstr: str) -> bytes | None:
        """Validate a 152-char hex string via AEAD (fingerprint.parse)."""
        if len(hexstr) != 152:
            return None
        try:
            raw = bytes.fromhex(hexstr)
        except ValueError:
            return None
        try:
            from nyaraka.services import fingerprint
            if fingerprint.parse(raw) is None:
                return None
        except Exception:
            return None
        return raw

    @staticmethod
    def _find_hex_candidates(text: str):
        """Yield candidate 152-char hex strings in confidence order.

        Accumulate from NYR: prefix across consecutive hex lines
        (layout-agnostic — works for any line split). Length-based
        error correction for 0-2 char drops or inserts. AEAD validation
        in extract() rejects wrong candidates.
        """
        if not text:
            return
        seen: set[str] = set()

        def _emit(c: str):
            if c and len(c) == 152 and c not in seen:
                seen.add(c)
                return c
            return None

        lines = text.splitlines()

        # Accumulate from NYR: prefix — layout-agnostic
        for i, line in enumerate(lines):
            s = line.strip()
            if not s.startswith("NYR:"):
                continue
            acc = s[4:]
            j = i + 1
            while j < len(lines):
                sj = lines[j].strip()
                if not sj:
                    j += 1
                    continue
                if re.fullmatch(r"[0-9a-f]+", sj):
                    acc += sj
                    j += 1
                else:
                    break
            n = len(acc)
            if n == 152:
                c = _emit(acc)
                if c: yield c
            elif n == 153:
                # 1 spurious char inserted
                for k in range(n):
                    c = _emit(acc[:k] + acc[k+1:])
                    if c: yield c
            elif n == 151:
                # 1 char dropped
                for k in range(n + 1):
                    for ch in "0123456789abcdef":
                        c = _emit(acc[:k] + ch + acc[k:])
                        if c: yield c
            elif n == 154:
                # 2 spurious adjacent chars
                for k in range(n - 1):
                    c = _emit(acc[:k] + acc[k+2:])
                    if c: yield c
            elif n == 150:
                # 2 chars dropped
                for k in range(n + 1):
                    for ch1 in "0123456789abcdef":
                        for ch2 in "0123456789abcdef":
                            c = _emit(acc[:k] + ch1 + ch2 + acc[k:])
                            if c: yield c

        # Fallback: whitespace-stripped
        cleaned = "".join(text.split())
        for mm in re.finditer(r"NYR:([0-9a-f]{152})", cleaned):
            c = _emit(mm.group(1))
            if c: yield c
        for mm in re.finditer(r"[0-9a-f]{152}", cleaned):
            c = _emit(mm.group(0))
            if c: yield c
