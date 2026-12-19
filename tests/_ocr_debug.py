"""Show what the smoke test's OCR actually produces."""
import os, tempfile, re
from pathlib import Path
from uuid import uuid4
import pymupdf, pytesseract
from PIL import Image

os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)
from nyaraka.services import fingerprint
from nyaraka_engine.methods.pymupdf_text_ocr import PyMuPDFTextOcrMethod

method = PyMuPDFTextOcrMethod()
rid, did = uuid4(), uuid4()
payload = fingerprint.build(rid, did, "ab" * 32)

with tempfile.TemporaryDirectory() as tmp:
    src = str(Path(tmp) / "src.pdf")
    marked = str(Path(tmp) / "marked.pdf")
    scanned = str(Path(tmp) / "scanned.pdf")

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for i, t in enumerate(["My document line 1", "My document line 2", "My document line 3"]):
        page.insert_text(point=(72, 100 + i*28), text=t, fontsize=14)
    doc.save(src); doc.close()

    method.embed(src, payload, marked)

    src_doc = pymupdf.open(marked)
    out = pymupdf.open()
    for pg in src_doc:
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(200/72, 200/72))
        np_ = out.new_page(width=pg.rect.width, height=pg.rect.height)
        np_.insert_image(pg.rect, pixmap=pix)
    out.save(scanned); out.close(); src_doc.close()

    # OCR exactly as extract() does
    d = pymupdf.open(scanned)
    pix = d[0].get_pixmap(matrix=pymupdf.Matrix(300/72, 300/72))
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    ocr_text = pytesseract.image_to_string(
        img,
        config="--psm 6 --oem 1 -c tessedit_char_whitelist=0123456789abcdefNYR:"
    )
    d.close()

    print("=== OCR text (repr per line) ===")
    for i, l in enumerate(ocr_text.splitlines()):
        if l.strip():
            print(f"  {i:3}: {l!r} ({len(l.strip())} chars)")

    print(f"\n=== expected hex ({len(payload.hex())} chars) ===")
    print(f"  {payload.hex()}")

    print(f"\n=== candidates from _find_hex_candidates ===")
    for i, cand in enumerate(PyMuPDFTextOcrMethod._find_hex_candidates(ocr_text)):
        match = "✓" if cand == payload.hex() else "✗"
        print(f"  cand[{i}]: {match} {cand[:40]}... ({len(cand)} chars)")

    print(f"\n=== extract() result ===")
    result = method.extract(scanned)
    print(f"  equals payload: {result == payload}")
    if result and result != payload:
        print(f"  got:  {result.hex()}")
        print(f"  want: {payload.hex()}")
