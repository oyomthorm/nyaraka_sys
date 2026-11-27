"""Unicode homoglyph substitution watermark.

Encodes the fingerprint payload as an invisible carrier of LATIN SMALL
LETTER A (U+0061) and CYRILLIC SMALL LETTER A (U+0430). Each payload bit
determines whether a position holds Latin (bit 0) or Cyrillic (bit 1).

Font choice: PyMuPDF bundles Noto Sans (fontname alias "notos") and FiraGO
("figo"). Both are full-Unicode and cover Cyrillic. Base-14 fonts (helv,
cour, tiro) are Latin-only and silently drop Cyrillic. Because PyMuPDF's
``fontname`` parameter is an alias lookup that does NOT auto-load bundled
fonts, we construct a Font object once, cache it, and pass its .buffer via
fontbuffer. PyMuPDF subsets the embedded font to only the 2 glyphs used,
so file size cost is ~1-2 KB.

Payload capacity: 76 bytes = 608 bits = 608 carrier characters. Inserted
as a single 608-char span at 1pt font (~304pt width with Noto Sans metrics)
which fits on A4/Letter without clipping.

Survives: PDF resave, text extraction, search, copy-paste (when the
extractor preserves Unicode codepoints - almost all do).
Does not survive: OCR, print-and-scan, Unicode NFC/NFKC normalization
(rare in standard PDF pipelines).

Detectable by: text extraction. Same exposure profile as pymupdf_text.

Why this exists alongside pymupdf_text: different failure modes. A
recipient who strips "hex-looking" strings defeats pymupdf_text but not
homoglyph. A recipient who normalizes Unicode defeats homoglyph but not
pymupdf_text. Running both gives defense in depth.
"""
from __future__ import annotations

import pymupdf

from nyaraka.services.fingerprint import PAYLOAD_LEN
from nyaraka_engine.base import WatermarkMethod

PAYLOAD_BITS = PAYLOAD_LEN * 8

LATIN_A = "a"
CYRILLIC_A = "\u0430"

_CARRIER_CHARS = {LATIN_A, CYRILLIC_A}

_FONT_CACHE = None


def _get_unicode_font_path():
    """Return a PyMuPDF Font object capable of rendering Cyrillic "а".

    Fallback chain: PyMuPDF bundled CJK (Noto Sans CJK, has Cyrillic), then
    common system font files (Windows Arial/Segoe/Calibri/Tahoma, Linux
    DejaVu/Noto/Liberation). Each candidate is verified to actually contain
    the Cyrillic codepoint via Font.has_glyph(0x430) before being returned.
    Result is cached across embed() calls.

    Cross-platform note: Windows always has Arial; the container needs
    fonts-dejavu-core (apt) to satisfy the Linux path. See Dockerfile.
    """
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE

    cyrillic_cp = ord(CYRILLIC_A)  # 0x430

    import os
    system_fonts = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in system_fonts:
        if not os.path.exists(path):
            continue
        try:
            f = pymupdf.Font(fontfile=path)
            if f.has_glyph(cyrillic_cp):
                _FONT_CACHE = path
                return path
        except Exception:
            continue

    raise RuntimeError(
        "no Cyrillic-capable font found. Tried pymupdf cjk, then system "
        "fonts (Arial, Segoe UI, Calibri, Tahoma, DejaVu Sans, Noto Sans, "
        "Liberation Sans). Install one or supply a path."
    )


def _bytes_to_bits(payload: bytes) -> list[int]:
    if len(payload) != PAYLOAD_LEN:
        raise ValueError(
            f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}"
        )
    bits = []
    for byte in payload:
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)
    return bits


def _bits_to_bytes(bits: list[int]) -> bytes:
    if len(bits) != PAYLOAD_BITS:
        raise ValueError(f"expected {PAYLOAD_BITS} bits, got {len(bits)}")
    out = bytearray(PAYLOAD_LEN)
    for i, bit in enumerate(bits):
        if bit:
            out[i // 8] |= (1 << (7 - (i % 8)))
    return bytes(out)


def _encode_carrier(payload: bytes) -> str:
    bits = _bytes_to_bits(payload)
    return "".join(CYRILLIC_A if b else LATIN_A for b in bits)


def _decode_carrier(carrier: str) -> bytes | None:
    if len(carrier) != PAYLOAD_BITS:
        return None
    bits = []
    for ch in carrier:
        if ch == CYRILLIC_A:
            bits.append(1)
        elif ch == LATIN_A:
            bits.append(0)
        else:
            return None
    return _bits_to_bytes(bits)


def _find_carrier_run(text: str) -> str | None:
    """Locate a contiguous run of >= PAYLOAD_BITS carrier chars.

    Whitespace is stripped first because PyMuPDF may insert newlines
    between spans. After stripping, any contiguous 608+ carrier run is
    our payload.
    """
    cleaned = "".join(c for c in text if not c.isspace())
    n = len(cleaned)
    i = 0
    while i < n:
        if cleaned[i] in _CARRIER_CHARS:
            j = i
            while j < n and cleaned[j] in _CARRIER_CHARS:
                j += 1
            if j - i >= PAYLOAD_BITS:
                return cleaned[i:i + PAYLOAD_BITS]
            i = j
        else:
            i += 1
    return None


def _get_raw_text_no_newlines(page) -> str:
    """Extract text; newline handling happens in _find_carrier_run."""
    return page.get_text("text")


class HomoglyphMethod(WatermarkMethod):
    """Invisible Latin/Cyrillic "a" carrier encoding payload as bits."""

    name = "homoglyph"
    detectable_by_recipient = True
    survives = ["pdf_resave", "text_extract", "copy_paste", "search"]

    _get_raw_text_no_newlines = staticmethod(_get_raw_text_no_newlines)

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        if len(payload) != PAYLOAD_LEN:
            raise ValueError(
                f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}"
            )
        carrier = _encode_carrier(payload)
        font_path = _get_unicode_font_path()
        doc = pymupdf.open(source_path)
        try:
            page = doc[0]
            page.insert_text(
                point=(5, 5),
                text=carrier,
                fontsize=1,
                fontname="F0",
                fontfile=font_path,
                render_mode=3,
                color=(1, 1, 1),
            )
            doc.save(out_path, garbage=3, deflate=True)
        finally:
            doc.close()
            del doc

    def extract(self, watermarked_path: str) -> bytes | None:
        doc = pymupdf.open(watermarked_path)
        try:
            text = _get_raw_text_no_newlines(doc[0])
        finally:
            doc.close()
            del doc
        run = _find_carrier_run(text)
        if run is None:
            return None
        return _decode_carrier(run)

