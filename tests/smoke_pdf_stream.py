"""Smoke test: _pdf_stream helpers — read/modify Td/TD/Tm in content streams."""
import math
import os

import pymupdf

os.environ.setdefault("NYARAKA_MASTER_KEY", "11" * 32)

from nyaraka_engine.methods._pdf_stream import (
    find_positioning_operators,
    modify_operator,
    tokenize,
)


def _make_pdf(text="X", pos=(100, 700), fontsize=12):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(pos, text, fontsize=fontsize)
    pdf = doc.tobytes()
    doc.close()
    return pdf


def _content_of(pdf_bytes):
    """Read ALL content streams for page 0, concatenated.

    pymupdf creates a separate content stream per insert_text call.
    get_contents()[0] only reads the first stream - misses the rest.
    read_contents() concatenates all of them.
    """
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    content = doc[0].read_contents()
    doc.close()
    return content


def test_find_basic_operator():
    """Find at least one positioning operator from a single-glyph PDF."""
    pdf = _make_pdf("X")
    content = _content_of(pdf)
    ops = find_positioning_operators(content)
    assert len(ops) >= 1, f"expected >=1, got {len(ops)}"
    op = ops[0]
    # x near 100 (either sign, both Td and Tm put x there)
    assert 50 < op["x"] < 150, f"unexpected x: {op['x']}"
    print(f"find basic operator: ok ({op['op']}, x={op['x']})")


def test_modify_roundtrip():
    """Modify the x-value by +0.5, reload, confirm it persisted."""
    pdf = _make_pdf("X")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    xref = doc[0].get_contents()[0]
    content = doc.xref_stream(xref)

    ops = find_positioning_operators(content)
    orig_x = ops[0]["x"]
    modified = modify_operator(content, ops[0], orig_x + 0.5, ops[0]["y"])
    doc.update_stream(xref, modified)
    new_pdf = doc.tobytes()
    doc.close()

    # Reload from bytes and re-find
    doc2 = pymupdf.open(stream=new_pdf, filetype="pdf")
    content2 = doc2.xref_stream(doc2[0].get_contents()[0])
    ops2 = find_positioning_operators(content2)
    doc2.close()

    assert math.isclose(ops2[0]["x"], orig_x + 0.5, abs_tol=1e-3), (
        f"x didn't change: {orig_x} -> {ops2[0]['x']}"
    )
    print(f"modify roundtrip: ok (x {orig_x} -> {ops2[0]['x']})")


def test_skip_string_content():
    """A 'Td' inside a text string must not be matched."""
    pdf = _make_pdf("real Td 500 200 text")
    content = _content_of(pdf)
    ops = find_positioning_operators(content)
    # Real operator has x~100, y~700-ish. Spurious one (in string) would be x~500.
    bad = [op for op in ops if 400 < op["x"] < 600]
    assert len(bad) == 0, f"matched Td inside string: {bad}"
    assert len(ops) >= 1
    print(f"skip string content: ok ({len(ops)} real ops)")


def test_multiple_lines():
    """Multi-line PDF with varying x/y — forces per-line Td/Tm operators.

    Note: uniform-spacing insert_text calls (same x, stepping y) make
    pymupdf emit one Tm + multiple T* (next-line, uses TL leading).
    T* carries no coordinates — find_positioning_operators correctly
    returns only the Tm/Td. Vary x per line to force separate Td/Tm.
    """
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    positions = [(100, 700), (150, 650), (200, 600)]  # varying x AND y
    for i, (x, y) in enumerate(positions):
        page.insert_text((x, y), f"line {i}", fontsize=12)
    pdf = doc.tobytes()
    doc.close()

    content = _content_of(pdf)
    ops = find_positioning_operators(content)
    assert len(ops) >= 3, f"expected >=3, got {len(ops)}"
    print(f"multiple lines: ok ({len(ops)} ops)")


def test_glyph_actually_moves():
    """End-to-end: modifying Td/Tm x by +0.5 must shift the glyph's
    extracted x-coordinate by ~0.5."""
    pdf = _make_pdf("X", pos=(100, 700))

    doc = pymupdf.open(stream=pdf, filetype="pdf")
    words_before = doc[0].get_text("words")
    x_before = words_before[0][0]
    xref = doc[0].get_contents()[0]
    content = doc.xref_stream(xref)

    ops = find_positioning_operators(content)
    modified = modify_operator(content, ops[0], ops[0]["x"] + 0.5, ops[0]["y"])
    doc.update_stream(xref, modified)
    new_pdf = doc.tobytes()
    doc.close()

    doc2 = pymupdf.open(stream=new_pdf, filetype="pdf")
    words_after = doc2[0].get_text("words")
    x_after = words_after[0][0]
    doc2.close()

    delta = x_after - x_before
    assert abs(delta - 0.5) < 0.1, f"delta {delta}, expected 0.5"
    print(f"glyph moved: ok (x {x_before} -> {x_after}, delta={delta:.3f})")


if __name__ == "__main__":
    test_find_basic_operator()
    test_modify_roundtrip()
    test_skip_string_content()
    test_multiple_lines()
    test_glyph_actually_moves()
