"""Smoke test: pymupdf_text_ocr method."""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf

from nyaraka.services import fingerprint
from nyaraka_engine.methods.pymupdf_text_ocr import PyMuPDFTextOcrMethod


def _make_pdf(path: str, lines: list[str]) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 100
    for line in lines:
        page.insert_text(point=(72, y), text=line, fontsize=14)
        y += 28
    doc.save(path)
    doc.close()


def _simulate_scan(src_path: str, out_path: str) -> None:
    """Print+scan simulation: render each page at 200 DPI, replace with image."""
    src = pymupdf.open(src_path)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72))
        new_page = out.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(page.rect, pixmap=pix)
    out.save(out_path)
    src.close()
    out.close()


def main() -> None:
    os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

    method = PyMuPDFTextOcrMethod()
    assert method.name == "pymupdf_text_ocr"
    assert method.detectable_by_recipient is True
    print("contract: ok (detectable=True)")

    rid, did = uuid4(), uuid4()
    payload = fingerprint.build(rid, did, "ab" * 32)

    with tempfile.TemporaryDirectory() as tmp:
        src = str(Path(tmp) / "src.pdf")
        marked = str(Path(tmp) / "marked.pdf")
        scanned = str(Path(tmp) / "scanned.pdf")

        _make_pdf(src, ["My document line 1", "My document line 2", "My document line 3"])
        print("source PDF built: ok")

        method.embed(src, payload, marked)
        assert Path(marked).is_file()
        print("embed: ok")

        # Direct text extraction path (works without OCR)
        extracted = method.extract(marked)
        assert extracted == payload, f"direct extract failed: {extracted!r} != {payload!r}"
        print("direct extract: ok")

        parsed = fingerprint.parse(extracted)
        assert parsed is not None
        assert parsed.recipient_id == rid
        print("fingerprint.parse: ok")

        # Simulate print+scan
        _simulate_scan(marked, scanned)
        print("simulate scan: ok")

        # Check tesseract availability (skip OCR test if not installed)
        try:
            import pytesseract
            pytesseract.get_tesseract_version()
        except Exception as e:
            print(f"SKIP ocr fallback: tesseract not available ({type(e).__name__}: {e})")
            return

        # OCR extraction
        extracted2 = method.extract(scanned)
        assert extracted2 == payload, f"ocr extract failed: {extracted2!r} != {payload!r}"
        print("ocr extract: ok")

        parsed2 = fingerprint.parse(extracted2)
        assert parsed2 is not None
        assert parsed2.recipient_id == rid
        print("fingerprint.parse (ocr): ok")

        # Clean PDF -> None
        clean = str(Path(tmp) / "clean.pdf")
        _make_pdf(clean, ["No mark at all"])
        assert method.extract(clean) is None
        print("clean PDF -> None: ok")


if __name__ == "__main__":
    main()
