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
            # NYR: sentinel kills the "line3-ends-in-e3" whitespace-strip
            # collision (see _find_hex). Split hex 76+76 across 2 lines.
            line1 = "NYR:" + hex_str[:76]
            line2 = hex_str[76:]
            y = page.rect.height - 40
            page.insert_text(
                (30, y), line1,
                fontsize=8, fontname="cour", color=(0.3, 0.3, 0.3),
            )
            page.insert_text(
                (30, y + 12), line2,
                fontsize=8, fontname="cour", color=(0.3, 0.3, 0.3),
            )
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()

    def extract(self, watermarked_path: str) -> bytes | None:
        # 1. Direct text extraction (fast path)
        try:
            doc = pymupdf.open(watermarked_path)
            try:
                text = doc[0].get_text("text")
            finally:
                doc.close()
            candidate = self._find_hex(text)
            if candidate:
                return bytes.fromhex(candidate)
        except Exception:
            pass

        # 2. OCR fallback for print+scan documents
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
                ocr_text = pytesseract.image_to_string(img, config="--psm 6 --oem 1")
            finally:
                doc.close()
            candidate = self._find_hex(ocr_text)
            if candidate:
                return bytes.fromhex(candidate)
        except Exception:
            return None

        return None

    @staticmethod
    def _find_hex(text: str) -> str | None:
        if not text:
            return None
        lines = text.splitlines()

        # Fast path 1: NYR: prefix on line i, hex continues on line i+1.
        # Line i looks like "NYR:{76 hex chars}"; line i+1 is "{76 hex chars}".
        for i in range(len(lines) - 1):
            s1 = lines[i].strip()
            s2 = lines[i + 1].strip()
            if s1.startswith("NYR:"):
                h1 = s1[4:]
                if (re.fullmatch(r"[0-9a-f]{76}", h1)
                        and re.fullmatch(r"[0-9a-f]{76}", s2)):
                    return h1 + s2

        # Fast path 2: 2-line hex without prefix (backward compat).
        for i in range(len(lines) - 1):
            s1 = lines[i].strip()
            s2 = lines[i + 1].strip()
            if (re.fullmatch(r"[0-9a-f]{76}", s1)
                    and re.fullmatch(r"[0-9a-f]{76}", s2)):
                return s1 + s2

        # Fast path 3: single-line hex.
        for line in lines:
            s = line.strip()
            if re.fullmatch(r"[0-9a-f]{152}", s):
                return s

        # OCR fallback — whitespace-stripped text. The NYR: sentinel
        # prevents "line3-ends-in-e3" style collisions.
        cleaned = re.sub(r"\s+", "", text)
        m = re.search(r"NYR:([0-9a-f]{152})", cleaned)
        if m:
            return m.group(1)
        # Last resort: any 152-char hex run (may false-match, but AEAD
        # verification in fingerprint.parse() upstream rejects wrong
        # candidates)
        m = re.search(r"[0-9a-f]{152}", cleaned)
        if m:
            return m.group(0)
        return None
