"""Invisible-text watermark on the first page of a PDF.

Implementation:

  - Payload (76 bytes) is hex-encoded to 152 ASCII characters.
  - Inserted on page 1 via PyMuPDF render_mode=3 (render mode 3 =
    neither fill nor stroke = invisible to viewers and printers).
  - Extracted by reading page text and finding a hex run of exactly 152
    chars that decodes back to the payload length.

Detectability: text extractors (pdfminer, PyMuPDF, pdftotext) will show
the hex string. So this method is NOT covert from a determined recipient's
perspective - hence detectable_by_recipient = True. It IS invisible to
normal readers and prints.

This is the v0.1 workhorse method. v0.2 replaces it as default with the
frequency-domain aegis_freq method.
"""
import re

import pymupdf

from nyaraka.services.fingerprint import PAYLOAD_LEN
from nyaraka_engine.base import WatermarkMethod

HEX_LEN = PAYLOAD_LEN * 2  # 152

# Match a contiguous run of exactly HEX_LEN lowercase hex chars.
# Runs shorter or longer are ignored - they belong to the source document.
_HEX_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{" + str(HEX_LEN) + r"}(?![0-9a-f])")


class PyMuPDFTextMethod(WatermarkMethod):
    """PDF render-mode 3 text layer. Detectable by recipient. v0.1 default."""

    name = "pymupdf_text"
    detectable_by_recipient = True
    survives = ["pdf_resave", "text_extract", "print"]

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        if len(payload) != PAYLOAD_LEN:
            raise ValueError(
                f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}"
            )
        hex_payload = payload.hex()
        assert len(hex_payload) == HEX_LEN

        doc = pymupdf.open(source_path)
        try:
            page = doc[0]
            # Insert as small, invisible text in the top-left corner.
            # render_mode=3 => neither fill nor stroke => fully invisible.
            page.insert_text(
                point=(5, 5),
                text=hex_payload,
                fontsize=1,
                fontname="cour",
                render_mode=3,
                color=(1, 1, 1),
            )
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()

    def extract(self, watermarked_path: str) -> bytes | None:
        doc = pymupdf.open(watermarked_path)
        try:
            page = doc[0]
            # get_text("text") returns the invisible layer too.
            text = page.get_text("text")
        finally:
            doc.close()

        for m in _HEX_RE.finditer(text):
            candidate = m.group(0)
            try:
                raw = bytes.fromhex(candidate)
            except ValueError:
                continue
            if len(raw) == PAYLOAD_LEN:
                return raw
        return None
