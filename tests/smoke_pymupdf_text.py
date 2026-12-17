"""Smoke test: pymupdf_text watermark method."""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

from nyaraka.services import fingerprint
from nyaraka_engine.methods.pymupdf_text import PyMuPDFTextMethod


def _make_source_pdf(path: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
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

    rid, did = uuid4(), uuid4()
    doc_hash = "ab" * 32
    payload = fingerprint.build(rid, did, doc_hash)
    assert len(payload) == fingerprint.PAYLOAD_LEN == 76

    with tempfile.TemporaryDirectory() as tmp:
        src = str(Path(tmp) / "src.pdf")
        marked = str(Path(tmp) / "marked.pdf")
        resaved = str(Path(tmp) / "resaved.pdf")

        _make_source_pdf(src)
        src_text = _rendered_text(src)
        assert "CONFIDENTIAL" in src_text
        assert payload.hex() not in src_text
        print("source PDF built: ok")

        method.embed(src, payload, marked)
        assert Path(marked).is_file()
        print("embed: ok")

        marked_text = _rendered_text(marked)
        assert "CONFIDENTIAL" in marked_text
        print("visible content preserved: ok")

        extracted = method.extract(marked)
        assert extracted == payload, "extract mismatch"
        print("extract roundtrip: ok")

        assert method.extract(src) is None
        print("no-payload source returns None: ok")

        doc = pymupdf.open(marked)
        doc.save(resaved)
        doc.close()
        assert method.extract(resaved) == payload
        print("survives re-save: ok")

        parsed = fingerprint.parse(extracted)
        assert parsed is not None
        assert parsed.recipient_id == rid
        assert parsed.document_id == did
        assert parsed.doc_hash_prefix == bytes.fromhex(doc_hash)[:8]
        print("fingerprint.parse recovers ids: ok")

        tampered = bytearray(extracted)
        tampered[10] ^= 0x01
        assert fingerprint.parse(bytes(tampered)) is None
        print("tampered payload rejected by AEAD: ok")


if __name__ == "__main__":
    main()
