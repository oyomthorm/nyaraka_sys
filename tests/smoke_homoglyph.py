"""Homoglyph watermark smoke test."""
import io
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nyaraka_engine.methods.homoglyph import HomoglyphMethod
from nyaraka.services import fingerprint


def _make_pdf(text):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = io.BytesIO()
    doc.save(buf, garbage=4, deflate=True)
    doc.close()
    return buf.getvalue()


def main():
    m = HomoglyphMethod()
    assert m.name == "homoglyph"
    assert m.detectable_by_recipient is True

    rid = uuid4()
    did = uuid4()
    payload = fingerprint.build(rid, did, "ab" * 32)
    pdf_bytes = _make_pdf("Homoglyph test document")

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        out = Path(tmp) / "out.pdf"
        src.write_bytes(pdf_bytes)

        m.embed(str(src), payload, str(out))
        assert out.exists()
        out_bytes = out.read_bytes()
        assert out_bytes != pdf_bytes, "embed must modify the PDF"
        print("embed: ok")

        doc = pymupdf.open(str(out))
        visible = doc[0].get_text("text")
        doc.close()
        assert "Homoglyph test document" in visible, visible[:200]
        print("visible content preserved: ok")

        extracted = m.extract(str(out))
        if extracted is None:
            doc = pymupdf.open(str(out))
            raw = m._get_raw_text_no_newlines(doc[0])
            doc.close()
            print("DEBUG raw length:", len(raw))
            print("DEBUG raw[:80]:", repr(raw[:80]))
            print("DEBUG raw[-80:]:", repr(raw[-80:]))
            carrier_idx = [i for i, c in enumerate(raw) if c in (chr(97), chr(0x430))]
            print("DEBUG carrier count:", len(carrier_idx))
            print("DEBUG first 5 carrier idx:", carrier_idx[:5])
            print("DEBUG last 5 carrier idx:", carrier_idx[-5:])
            raise AssertionError("extract returned None")
        assert len(extracted) == 76, len(extracted)
        assert extracted == payload, "extracted payload mismatch"
        print("roundtrip: ok")

        parsed = fingerprint.parse(extracted)
        assert parsed is not None
        assert parsed.recipient_id == rid
        assert parsed.document_id == did
        print("fingerprint.parse: ok")

        doc = pymupdf.open(str(out))
        resaved = Path(tmp) / "resaved.pdf"
        doc.save(str(resaved))
        doc.close()
        extracted2 = m.extract(str(resaved))
        assert extracted2 == payload, "payload does not survive re-save"
        print("re-save: ok")

        clean = m.extract(str(src))
        assert clean is None, "clean source should return None"
        print("clean source returns None: ok")

    print("")
    print("homoglyph smoke: PASS")


if __name__ == "__main__":
    main()

