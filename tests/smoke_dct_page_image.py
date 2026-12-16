"""Smoke test: dct_page_image watermark method.

Proves:
  - embed -> extract roundtrip
  - T2: page 1 has NO text after marking (image-only)
  - no hex bytes leak in text extraction
  - survives re-save
  - tampered payload rejected by AEAD
  - unmarked doc produces no false attribution
"""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

from nyaraka.services import fingerprint
from nyaraka_engine.methods.dct_page_image import DctPageImageMethod


def _make_pdf(path: str, lines: list[str]) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 100
    for line in lines:
        page.insert_text(point=(72, y), text=line, fontsize=14)
        y += 28
    doc.save(path)
    doc.close()


def _text_of(path: str) -> str:
    doc = pymupdf.open(path)
    try:
        return doc[0].get_text("text")
    finally:
        doc.close()


def main() -> None:
    os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

    method = DctPageImageMethod()
    assert method.name == "dct_page_image"
    assert method.detectable_by_recipient is False
    print("contract: ok (covert=True)")

    rid, did = uuid4(), uuid4()
    doc_hash = "ab" * 32
    payload = fingerprint.build(rid, did, doc_hash)

    with tempfile.TemporaryDirectory() as tmp:
        src = str(Path(tmp) / "src.pdf")
        marked = str(Path(tmp) / "marked.pdf")
        resaved = str(Path(tmp) / "resaved.pdf")

        _make_pdf(src, [
            "CONFIDENTIAL - NYARAKA DCT TEST",
            "This document must render correctly.",
            "But no hex should appear in text extraction.",
        ])
        src_text = _text_of(src)
        assert "CONFIDENTIAL" in src_text
        print("source PDF built: ok")

        method.embed(src, payload, marked)
        assert Path(marked).is_file()
        assert Path(marked).stat().st_size > 0
        print("embed: ok")

        # THE critical T2 assertion
        marked_text = _text_of(marked)
        assert "CONFIDENTIAL" not in marked_text, (
            f"page 1 still has text! {marked_text[:200]!r}"
        )
        assert payload.hex() not in marked_text
        print("T2 page 1 has zero text: ok")

        extracted = method.extract(marked)
        assert extracted == payload, "extract mismatch"
        print("extract roundtrip: ok")

        parsed = fingerprint.parse(extracted)
        assert parsed is not None
        assert parsed.recipient_id == rid
        assert parsed.document_id == did
        assert parsed.doc_hash_prefix == bytes.fromhex(doc_hash)[:8]
        print("fingerprint.parse recovers ids: ok")

        # survives a standard re-save
        doc = pymupdf.open(marked)
        doc.save(resaved)
        doc.close()
        extracted2 = method.extract(resaved)
        assert extracted2 == payload, "extract after re-save mismatch"
        print("survives re-save: ok")

        # tamper -> AEAD rejects
        tampered = bytearray(extracted)
        tampered[20] ^= 0x01
        assert fingerprint.parse(bytes(tampered)) is None
        print("tampered payload rejected by AEAD: ok")

        # an unmarked doc must not falsely attribute
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            clean = tf.name
        _make_pdf(clean, ["Clean document.", "Not watermarked at all."])
        cand = method.extract(clean)
        if cand is not None:
            assert fingerprint.parse(cand) is None, (
                "false attribution from clean doc!"
            )
        print("clean doc -> no valid payload: ok")

        Path(clean).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
