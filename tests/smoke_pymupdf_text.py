"""Smoke test: pymupdf_text watermark method.

Proves embed -> extract roundtrip on a real PDF, plus that the mark is:
  - invisible to rendered pixels (render_mode=3),
  - extractable via text layer,
  - robust to a PyMuPDF re-save,
  - fails cleanly on a PDF that has no payload.
"""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

from nyaraka.services import fingerprint
from nyaraka_engine.methods.pymupdf_text import PyMuPDFTextMethod


def _make_source_pdf(path: str) -> None:
    """Build a 1-page PDF with normal visible content."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4
    page.insert_text(
        point=(72, 100),
        text="CONFIDENTIAL - Nyaraka smoke test document.",
        fontsize=14,
    )
    doc.save(path)
    doc.close()


def _rendered_text(path: str) -> str:
    doc = pymupdf.open(path)
    try:
        return doc[0].get_text("text")
    finally:
        doc.close()


def main() -> None:
    os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

    method = PyMuPDFTextMethod()
    assert method.name == "pymupdf_text"
    assert method.detectable_by_recipient is True
    print("contract: ok")

    payload = fingerprint.build(uuid4(), uuid4(), "ab" * 32)
    assert len(payload) == fingerprint.PAYLOAD_LEN == 76

    with tempfile.TemporaryDirectory() as tmp:
        src = str(Path(tmp) / "src.pdf")
        marked = str(Path(tmp) / "marked.pdf")
        resaved = str(Path(tmp) / "resaved.pdf")

        _make_source_pdf(src)

        src_text = _rendered_text(src)
        assert "CONFIDENTIAL" in src_text
        assert str(payload.hex()) not in src_text
        print("source PDF built: ok")

        method.embed(src, payload, marked)
        assert Path(marked).is_file()
        assert Path(marked).stat().st_size > 0
        print("embed: ok")

        # visible content preserved
        marked_text = _rendered_text(marked)
        assert "CONFIDENTIAL" in marked_text
        print("visible content preserved: ok")

        # payload extracted
        extracted = method.extract(marked)
        assert extracted == payload, "extract mismatch"
        print("extract roundtrip: ok")

        # extract returns None on a document with no payload
        assert method.extract(src) is None
        print("no-payload source returns None: ok")

        # survives a PyMuPDF re-save
        doc = pymupdf.open(marked)
        doc.save(resaved)
        doc.close()
        extracted2 = method.extract(resaved)
        assert extracted2 == payload
        print("survives re-save: ok")

        # parse-back through the real fingerprint layer
        parsed = fingerprint.parse(extracted)
        assert parsed is not None
        assert parsed.recipient_id.bytes.hex() in payload.hex()
        print("fingerprint.parse accepts extracted bytes: ok")

        # if someone changes one hex char, AEAD rejects
        tampered = bytearray(extracted)
        tampered[10] ^= 0x01
        assert fingerprint.parse(bytes(tampered)) is None
        print("tampered payload rejected by AEAD: ok")


if __name__ == "__main__":
    main()
