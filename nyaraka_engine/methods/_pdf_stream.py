"""PDF content-stream parser for aegis_freq glyph-position modulation.

Session 7a of aegis_freq (Batch 8e): foundation.

Provides:
- tokenize(content)                -> (kind, value, start, end) tuples
- find_positioning_operators(content) -> list of Td/TD/Tm matches
- modify_operator(content, op, new_x, new_y) -> new content bytes

Handles: string literals (...), arrays [...], dicts <<...>>, hex strings
<...>, comments %... — never false-matches operators inside those.

Full embed/extract implementations come in sessions 7b/7c.
"""
import pymupdf

WHITESPACE = b" \t\n\r\f"
DELIMITERS = b"()<>[]{}/%"


def tokenize(content: bytes):
    """Yield (kind, value, start, end) tokens from a PDF content stream.

    Kinds: number, name, string, hex, array, dict, operator, other.
    Skips nested content: string literals, arrays, dicts, hex strings,
    and comments.
    """
    i, n = 0, len(content)
    while i < n:
        c = content[i:i+1]
        if c in WHITESPACE:
            i += 1
            continue
        if c == b"%":
            while i < n and content[i:i+1] != b"\n":
                i += 1
            continue
        if c == b"(":
            start = i
            i += 1
            depth = 1
            while i < n and depth > 0:
                if content[i:i+1] == b"\\":
                    i += 2
                    continue
                if content[i:i+1] == b"(":
                    depth += 1
                elif content[i:i+1] == b")":
                    depth -= 1
                i += 1
            yield ("string", None, start, i)
            continue
        if c == b"<":
            if content[i+1:i+2] == b"<":
                start = i
                i += 2
                depth = 1
                while i < n and depth > 0:
                    if content[i:i+2] == b"<<":
                        depth += 1
                        i += 2
                    elif content[i:i+2] == b">>":
                        depth -= 1
                        i += 2
                    elif content[i:i+1] == b"(":
                        i += 1
                        d = 1
                        while i < n and d > 0:
                            if content[i:i+1] == b"\\":
                                i += 2
                                continue
                            if content[i:i+1] == b"(":
                                d += 1
                            elif content[i:i+1] == b")":
                                d -= 1
                            i += 1
                    else:
                        i += 1
                yield ("dict", None, start, i)
                continue
            else:
                start = i
                while i < n and content[i:i+1] != b">":
                    i += 1
                i += 1
                yield ("hex", None, start, i)
                continue
        if c == b"[":
            start = i
            i += 1
            depth = 1
            while i < n and depth > 0:
                if content[i:i+1] == b"[":
                    depth += 1
                elif content[i:i+1] == b"]":
                    depth -= 1
                elif content[i:i+1] == b"(":
                    i += 1
                    d = 1
                    while i < n and d > 0:
                        if content[i:i+1] == b"\\":
                            i += 2
                            continue
                        if content[i:i+1] == b"(":
                            d += 1
                        elif content[i:i+1] == b")":
                            d -= 1
                        i += 1
                    continue
                i += 1
            yield ("array", None, start, i)
            continue
        if c == b"/":
            start = i
            i += 1
            while i < n and content[i:i+1] not in WHITESPACE + DELIMITERS:
                i += 1
            yield ("name", content[start:i].decode("latin-1"), start, i)
            continue
        if c in b"-+.0123456789":
            start = i
            while i < n and content[i:i+1] in b"-+.0123456789eE":
                i += 1
            try:
                yield ("number", float(content[start:i].decode("latin-1")), start, i)
            except ValueError:
                yield ("other", content[start:i], start, i)
            continue
        if c.isalpha() or c in (b"'", b'"'):
            start = i
            while i < n and content[i:i+1] not in WHITESPACE + DELIMITERS:
                i += 1
            yield ("operator", content[start:i].decode("latin-1"), start, i)
            continue
        yield ("other", content[i:i+1], i, i+1)
        i += 1


def find_positioning_operators(content: bytes) -> list[dict]:
    """Find all text-positioning operators (Td, TD, Tm) in content.

    Returns list of dicts:
      op: str ('Td', 'TD', or 'Tm')
      x, y: float (effective translation: for Td/TD these are dx,dy;
                   for Tm they are e,f)
      x_start, x_end: byte offset of the x-number
      y_start, y_end: byte offset of the y-number
      op_start, op_end: byte offset of the operator token
    """
    results = []
    prev_numbers = []  # last up to 6 (number, start, end) tuples

    for kind, val, start, end in tokenize(content):
        if kind == "number":
            prev_numbers.append((val, start, end))
            if len(prev_numbers) > 6:
                prev_numbers.pop(0)
        elif kind == "operator":
            if val in ("Td", "TD") and len(prev_numbers) >= 2:
                x = prev_numbers[-2]
                y = prev_numbers[-1]
                results.append({
                    "op": val, "x": x[0], "y": y[0],
                    "x_start": x[1], "x_end": x[2],
                    "y_start": y[1], "y_end": y[2],
                    "op_start": start, "op_end": end,
                })
                prev_numbers = []
            elif val == "Tm" and len(prev_numbers) >= 6:
                e = prev_numbers[-2]
                f = prev_numbers[-1]
                results.append({
                    "op": "Tm", "x": e[0], "y": f[0],
                    "x_start": e[1], "x_end": e[2],
                    "y_start": f[1], "y_end": f[2],
                    "op_start": start, "op_end": end,
                })
                prev_numbers = []
            else:
                prev_numbers = []
    return results


def _fmt_num(v: float) -> str:
    """Format a float as a PDF number string (no unnecessary trailing zeros)."""
    v = float(v)
    if abs(v) < 1e-9:
        return "0"
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s if s else "0"


def modify_operator(content: bytes, op_dict: dict,
                    new_x: float, new_y: float) -> bytes:
    """Return content with the specific operator's x/y numbers replaced.

    Modifies the later offset first so earlier offsets stay valid.
    Preserves formatting of surrounding tokens.
    """
    x_start, x_end = op_dict["x_start"], op_dict["x_end"]
    y_start, y_end = op_dict["y_start"], op_dict["y_end"]

    x_str = _fmt_num(new_x).encode("latin-1")
    y_str = _fmt_num(new_y).encode("latin-1")

    # Modify the LATER offset first
    if y_start > x_start:
        content = content[:y_start] + y_str + content[y_end:]
        content = content[:x_start] + x_str + content[x_end:]
    else:
        content = content[:x_start] + x_str + content[x_end:]
        content = content[:y_start] + y_str + content[y_end:]
    return content

def find_all_positioning_ops(content: bytes) -> list[dict]:
    """Like find_positioning_operators, but also includes T* and TL.

    Returns:
      - Td / TD / Tm  — with x, y byte offsets (as before)
      - T*            — operator only (no coords)
      - TL            — with x=leading value, y=None (byte offsets for leading arg)

    Useful for aegis_freq (session 7b) which may need to modify either
    the Td/Tm coordinate or the leading value that T* relies on.
    """
    results = find_positioning_operators(content)
    prev_numbers = []
    for kind, val, start, end in tokenize(content):
        if kind == "number":
            prev_numbers.append((val, start, end))
            if len(prev_numbers) > 2:
                prev_numbers.pop(0)
        elif kind == "operator":
            if val == "T*":
                results.append({
                    "op": "T*", "x": None, "y": None,
                    "x_start": None, "x_end": None,
                    "y_start": None, "y_end": None,
                    "op_start": start, "op_end": end,
                })
                prev_numbers = []
            elif val == "TL" and len(prev_numbers) >= 1:
                lead = prev_numbers[-1]
                results.append({
                    "op": "TL",
                    "x": lead[0], "y": None,
                    "x_start": lead[1], "x_end": lead[2],
                    "y_start": None, "y_end": None,
                    "op_start": start, "op_end": end,
                })
                prev_numbers = []
            else:
                prev_numbers = []
    # Sort by op_start to preserve document order
    return sorted(results, key=lambda r: r["op_start"])

def find_TJ_arrays(content: bytes) -> list[dict]:
    """Find all TJ operators with their array byte offsets.

    Returns list of dicts:
      {op_start, op_end, arr_start, arr_end}
    where arr_start = byte offset of '[', arr_end = byte after ']'.
    """
    results = []
    last_array = None
    for kind, val, start, end in tokenize(content):
        if kind == "array":
            last_array = (start, end)
        elif kind == "operator" and val == "TJ" and last_array is not None:
            results.append({
                "op_start": start, "op_end": end,
                "arr_start": last_array[0], "arr_end": last_array[1],
            })
            last_array = None
        else:
            last_array = None
    return results


def count_TJ_glyphs(arr_bytes: bytes) -> int:
    """Count total glyphs across all hex strings in a TJ array."""
    inner = arr_bytes[1:-1]
    total = 0
    for kind, val, start, end in tokenize(inner):
        if kind == "hex":
            total += (end - start - 2) // 2
    return total


def build_TJ_with_perturbations(arr_bytes: bytes, perturbations: dict[int, float]) -> bytes:
    """Build new TJ array with kerning perturbations for specific glyphs.

    perturbations: {glyph_idx_in_array: shift_in_kerning_units}
      - glyph_idx = 0-based across all glyphs in the array (hex strings combined)
      - shift is 1000ths of font size (PDF kerning units)
      - positive = shift RIGHT, negative = LEFT
    (PDF kerning is subtractive: a positive number in the array shifts
     the cursor LEFT. We emit -(cumulative eps) as the kerning so the
     net glyph shift is +eps.)

    For a hex string <H...> with glyph perturbations, the hex is split at
    each perturbed boundary. Kerning numbers are inserted so glyph k lands at
    natural_position + eps_k. A number emitted between two glyphs k-1 and k
    is (eps_k - eps_{k-1}) - the delta needed.

    Assume: within a hex string, perturbations are per-glyph (relative to
    the hex string's own start, not cumulative from prior hex strings).
    This matches pymupdf insert_text output (one hex string per TJ array).
    """
    if not perturbations:
        return arr_bytes

    inner = arr_bytes[1:-1].strip()
    items = []
    glyph_idx = 0
    for kind, val, start, end in tokenize(inner):
        if kind == "hex":
            n = (end - start - 2) // 2
            items.append(("hex", inner[start:end], glyph_idx, n))
            glyph_idx += n
        elif kind == "number":
            items.append(("num", inner[start:end], None, None))

    out = [b"["]
    for kind, tok_bytes, gstart, n_glyphs in items:
        if kind == "num":
            out.append(b" " + tok_bytes + b" ")
        elif kind == "hex":
            hex_chars = tok_bytes[1:-1]
            prev_eps = 0.0
            for i in range(n_glyphs):
                gi = gstart + i
                eps = perturbations.get(gi, 0.0)
                delta = prev_eps - eps  # PDF kerning is subtractive
                if abs(delta) > 1e-4:
                    out.append(f"{delta:.2f} ".encode())
                glyph_hex = hex_chars[i * 2 : (i + 1) * 2]
                out.append(b"<" + glyph_hex + b"> ")
                prev_eps = eps
            # restore at end of hex string (for any subsequent glyphs)
            if abs(prev_eps) > 1e-4:
                out.append(f"{prev_eps:.2f} ".encode())
    out.append(b"]")
    return b"".join(out)
