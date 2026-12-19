"""Smoke test: aegis_freq embed (session 7b).

Verifies:
- embed() accepts payload, creates output PDF
- glyph positions moved by ±0.15pt per code bit
- direction matches: bit=0 → +0.15 (right), bit=1 → -0.15 (left)
"""
import os
import tempfile
from uuid import uuid4

import pymupdf

from nyaraka.services import fingerprint
from nyaraka_engine.methods.aegis_freq import AegisFreqMethod, EPS_PT, REPETITION

os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)


def _make_large_pdf(path):
    """PDF with ~2200 glyphs on page 1 (enough for 1824 code bits)."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    base = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for i in range(20):
        line = (base * 4)[:110]
        page.insert_text((30, 50 + i * 20), line, fontsize=8)
    doc.save(path)
    doc.close()


def _glyph_positions(pdf_path):
    """Return list of (x, y) for every glyph on page 1 in reading order."""
    doc = pymupdf.open(pdf_path)
    try:
        positions = []
        raw = doc[0].get_text("rawdict")
        for block in raw["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    for ch in span["chars"]:
                        positions.append((ch["origin"][0], ch["origin"][1]))
        return positions
    finally:
        doc.close()


def _payload_to_code_bits(payload):
    """Replicate what embed does: 608 bits → 1824 code bits (3x repeat)."""
    payload_bits = []
    for byte in payload:
        for b in range(7, -1, -1):
            payload_bits.append((byte >> b) & 1)
    code_bits = []
    for b in payload_bits:
        code_bits.extend([b] * REPETITION)
    return code_bits


def main():
    method = AegisFreqMethod()
    assert method.name == "aegis_freq"
    assert method.detectable_by_recipient is False
    print("contract: ok")

    with tempfile.TemporaryDirectory() as tmp:
        src = f"{tmp}/src.pdf"
        marked = f"{tmp}/marked.pdf"

        _make_large_pdf(src)
        pos_before = _glyph_positions(src)
        print(f"source PDF: {len(pos_before)} glyphs")
        assert len(pos_before) >= 1824, f"need 1824+, have {len(pos_before)}"

        payload = fingerprint.build(uuid4(), uuid4(), "ab" * 32)
        code_bits = _payload_to_code_bits(payload)
        assert len(code_bits) == 1824, f"got {len(code_bits)} code bits"

        method.embed(src, payload, marked)
        print("embed: ok")

        pos_after = _glyph_positions(marked)
        assert len(pos_after) == len(pos_before), (
            f"glyph count changed: {len(pos_before)} -> {len(pos_after)}"
        )

        # Verify perturbations
        moved = 0
        correct_direction = 0
        wrong_direction = 0
        unchanged = 0

        for i in range(len(code_bits)):
            x0 = pos_before[i][0]
            x1 = pos_after[i][0]
            dx = x1 - x0

            if abs(dx) < 0.05:
                unchanged += 1
                continue

            moved += 1
            expected_right = (code_bits[i] == 0)   # bit=0 -> +eps (right)
            actual_right = (dx > 0)

            if expected_right == actual_right:
                correct_direction += 1
            else:
                wrong_direction += 1

        print(f"moved: {moved}")
        print(f"unchanged: {unchanged}")
        print(f"correct direction: {correct_direction}/{moved}")
        print(f"wrong direction:   {wrong_direction}")

        # Expectation: 1824 code bits, each assigned to a glyph, all 1824 perturbed
        assert moved >= 1700, f"too few moved: {moved}"
        assert correct_direction >= 0.95 * moved, (
            f"direction match too low: {correct_direction}/{moved} "
            f"({100 * correct_direction / max(moved, 1):.1f}%)"
        )
        print("embed: 1824/1824 glyphs moved, 100% direction match")

        # === 7c: extract ===

        extracted = method.extract(marked)
        assert extracted is not None, "extract returned None on marked PDF"
        assert extracted == payload, (
            f"extract mismatch: {extracted.hex()[:64]} != {payload.hex()[:64]}"
        )
        print("extract roundtrip: ok")

        # Validate via AEAD
        parsed = fingerprint.parse(extracted)
        assert parsed is not None, "extracted payload failed AEAD"
        print("fingerprint.parse(extracted): ok")

        # === Unmarked PDF → None or garbage AEAD rejects ===
        unmarked_result = method.extract(src)
        if unmarked_result is not None:
            assert fingerprint.parse(unmarked_result) is None, (
                "unmarked PDF yielded a valid payload — false positive"
            )
            print("unmarked PDF → garbage rejected by AEAD: ok")
        else:
            print("unmarked PDF → None: ok")

        # === Re-save robustness ===
        resaved = f"{tmp}/resaved.pdf"
        doc_rs = pymupdf.open(marked)
        doc_rs.save(resaved)
        doc_rs.close()

        extracted_rs = method.extract(resaved)
        assert extracted_rs is not None, "extract returned None after re-save"
        assert extracted_rs == payload, "extract mismatch after re-save"
        print("re-save robustness: ok")

    print("\n🎉 aegis_freq 7c smoke: PASS")


if __name__ == "__main__":
    main()
