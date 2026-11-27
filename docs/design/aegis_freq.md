# Design: aegis_freq watermark method

Status: design only, not implemented. Scheduled for Batch 7 (next session).

## Goal

Add a frequency-domain watermark method that survives transformations
`pymupdf_text` cannot: cropping, mild re-typesetting, region-level erasure.
The name derives from the classic spread-spectrum watermark family. The
specific instantiation is glyph-position modulation with Hadamard coding.

## Why not just improve pymupdf_text

`pymupdf_text` inserts one 152-character run on page 1. Any of the following
defeats it entirely:

- Crop the top-left corner (removes the run)
- Replace page 1 with a scan (kills the whole watermark)
- Search for a 152-char hex run and strip it (the run is distinctive)

`aegis_freq` distributes the payload across the entire page as sub-pixel
positional perturbations of every glyph. Cropping a region removes redundancy,
but Hadamard coding means the full payload remains recoverable from any
sufficiently large region.

## Algorithm: encoding

1. Read glyph positions via `page.get_text("rawdict")`. Each glyph has
   `(x, y)`, font size, and codepoint. Only page 1 in v1.

2. Payload coding. 76-byte payload = 608 bits. Apply Hadamard [N, k] with
   N = 3 * 608 = 1824 and k = 608. Each bit becomes three copies; majority
   vote gives recovery from up to ~50% corrupted positions in practice
   (Hadamard guarantees are stronger than 50% but adversarial attacks target
   it; plan for 15-30% real-world loss).

3. Distribute bits across glyphs. For each of the 1824 code bits, choose a
   glyph and perturb its baseline (x, y) by epsilon = +/- 0.15 pt:
   bit=0 -> x += epsilon; bit=1 -> x -= epsilon. Sign of epsilon is chosen
   deterministically from the Hadamard index so correlated perturbations do
   not cancel.

4. Rewrite the PDF. PyMuPDF has no "move glyph" primitive. Two strategies:

   **Strategy A (redact + reinsert).** For each glyph: add_redact_annot on
   the glyph bbox, apply_redactions, then insert_text at the new position.
   Fragile. Breaks extraction order. Pixel-visible if font matching fails.

   **Strategy B (raw content-stream edit).** Parse the PDF content stream for
   page 1, find each Tj/TJ operator, adjust the preceding Td/Tm matrix by
   the perturbation, write back. Zero rendering drift.

   **Recommendation: Strategy B.** The fidelity is worth the complexity.

## Algorithm: decoding

1. Read glyph positions from the candidate document.
2. Do not require the original (we only have doc_hash_prefix).
3. Self-referential decoding. For each code index, identify the glyph and
   measure x_i minus x_expected, where x_expected is inferred from local
   inter-glyph spacing. Sign of deviation gives the bit.
4. Majority vote over the Hadamard 3-redundancy to recover 608 payload bits.
5. Verify via fingerprint.parse(). If it returns None, decoding failed.

Confidence scoring is unchanged: high if doc_hash_prefix matches the original
hash prefix, low otherwise. The AEAD tag does the integrity work.

## Parameters (first cut)

| Parameter | Value | Rationale |
|---|---|---|
| Block size | 608 bits | Whole payload in one pass |
| Hadamard redundancy | 3x | Trade capacity for robustness |
| Epsilon | 0.15 pt at 10 pt font | 1.5% of em; visually imperceptible |
| Page | 1 only | v2 will extend to multi-page for better crop survival |

## Failure modes and mitigations

| Failure | Cause | Mitigation |
|---|---|---|
| Extract returns None | Content stream written incorrectly | Round-trip tests on real PDFs, font variety |
| Bit error rate > 15% | Epsilon too small relative to coordinate rounding | Increase to 0.2 pt; test at 8 pt font |
| Glyph order scrambled | Strategy A breaking extraction order | Strategy B avoids this |
| Visible artifact | Epsilon too large for the font weight | Cap at 1.5% of em; visual test at 100% and 400% zoom |
| Slow on large PDFs | Full content-stream parse per page | Cache parsed stream; page 1 only in v1 |

## Multi-session plan

**Session 7a: content-stream parsing (~3 hours).**
`nyaraka_engine/methods/_pdf_stream.py` parse/modify page content streams.
Unit tests on synthetic PDFs (one glyph, one line, multi-line, multi-font).
Prove I can read a glyph Td operator and write it back. No watermark yet.

**Session 7b: embed with Hadamard (~3 hours).**
`aegis_freq.py` implementing embed() using _pdf_stream. Hadamard code tables.
Round-trip test: embed, open, positions differ by +/- epsilon.

**Session 7c: extract and robustness (~3 hours).**
Implement extract() with self-referential decoding and majority vote.
Robustness tests: re-save, mild re-render, crop half-page, crop quarter-page.
Integrate into registry.

**Session 7d: end-to-end and docs (~2 hours).**
`tests/smoke_aegis_freq.py` with 10+ assertions. Register in decoder
candidate list. Update `docs/watermarking.md` section 4.1 (T3 upgrade from
partial to solved for crop scenarios).

Total: ~11 hours across four sessions.

## Out of scope for aegis_freq

- **Print-and-scan**: raster-domain problem. Separate method (dct_raster) if
  ever needed. Not planned.
- **Collusion resistance**: coded fingerprints (T5), added on top of
  aegis_freq in a later batch. The 608-bit payload can encode a codeword
  instead of a recipient UUID.
- **Per-paragraph encoding**: v2 if needed.

## Alternatives considered

- **DCT raster watermark**: strongest print robustness, but destroys text
  extraction (breaks the forensic workflow) and grows file size ~50x.
  Rejected.
- **Positional chunking**: cheaper but does not survive cropping. Rejected as
  insufficiently differentiated from pymupdf_text.
- **Homoglyph substitution**: already shipped this session. Complementary
  failure modes, not a replacement.

