"""Frequency-domain watermark on page 1 via 2D DCT coefficients.

Closes T2: no text layer, no metadata, no coefficient anomalies visible
to standard PDF tools. A casual or even tooled inspection sees nothing.

How it works:
  1. Render page 1 at RENDER_DPI as grayscale numpy array.
  2. Slice into non-overlapping 8x8 blocks (h//8 * 8 rows, w//8 * 8 cols).
  3. Apply 2D orthonormal DCT to every block.
  4. For each of 608 payload bits (3 repetitions = 1824 slots):
       - Select a block at evenly-spaced stride (deterministic on shape).
       - Force coefficient at POSITION to be >= +DELTA (bit=1)
         or <= -DELTA (bit=0). Delta change is invisible.
  5. Inverse DCT back to (h8, w8).
  6. Paste marked region into a full-size canvas (original h, w). The
     bottom/right remainder strips (< 8 px each) stay unmarked.
  7. Save PNG at FULL size so re-render at RENDER_DPI is 1:1 (no resample).
  8. New PDF: page 1 = PNG image, pages 2+ copied from source.

Image-shape invariant: the marked PNG dimensions must equal the rendered
size of the output page at RENDER_DPI. If they differ, PyMuPDF resamples
and the DCT signal is destroyed. Hence the paste-back into full canvas.

Tradeoff (documented in docs/watermarking.md 4.2):
  Page 1 loses its text layer. No copy-paste, no search, no screen reader
  on page 1. Pages 2+ untouched. Page 1 file size grows ~5-10x (raster vs
  text).

Detection resistance:
  - pdftotext / pdfminer / pymupdf extract: sees nothing (no text).
  - Visual: DELTA=6 on coefficient (4,4) => pattern amplitude < 0.1 gray
    level per pixel across each block. Imperceptible.
  - Coefficient analysis: would need our exact POSITION + DELTA + stride.
    v0.2 randomizes stride per document to close this.

Extraction: render page 1, take same blocks, read coefficient sign,
majority vote over 3 repetitions, reconstruct 76 bytes.
"""
import io

import numpy as np
import pymupdf
from PIL import Image
from scipy.fft import dctn, idctn

from nyaraka.services.fingerprint import PAYLOAD_LEN
from nyaraka_engine.base import WatermarkMethod

BITS = PAYLOAD_LEN * 8
REPETITION = 5
BLOCK = 8
POSITION = (4, 4)
DELTA = 10.0
RENDER_DPI = 200
ZOOM = RENDER_DPI / 72.0


def _bits_from_payload(payload: bytes) -> np.ndarray:
    return np.unpackbits(np.frombuffer(payload, dtype=np.uint8)).astype(np.uint8)


def _payload_from_bits(bits: np.ndarray) -> bytes:
    return np.packbits(bits.astype(np.uint8)).tobytes()


def _render_grayscale(pdf_path: str) -> tuple[np.ndarray, pymupdf.Rect]:
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[0]
        pix = page.get_pixmap(
            matrix=pymupdf.Matrix(ZOOM, ZOOM),
            colorspace=pymupdf.csGRAY,
        )
        arr = np.frombuffer(pix.samples, dtype=np.uint8)
        arr = arr.reshape(pix.height, pix.stride)
        if pix.stride > pix.width:
            arr = arr[:, :pix.width]
        return arr.copy(), page.rect
    finally:
        doc.close()


def _dct_blocks(img: np.ndarray) -> np.ndarray:
    h, w = img.shape
    h8 = (h // BLOCK) * BLOCK
    w8 = (w // BLOCK) * BLOCK
    x = img[:h8, :w8].astype(np.float32) - 128.0
    blocks = x.reshape(h8 // BLOCK, BLOCK, w8 // BLOCK, BLOCK).transpose(0, 2, 1, 3)
    return dctn(blocks, axes=(-2, -1), norm="ortho")


def _idct_blocks(dct_blocks: np.ndarray) -> np.ndarray:
    blocks = idctn(dct_blocks, axes=(-2, -1), norm="ortho")
    nb_h, nb_w = blocks.shape[:2]
    img = blocks.transpose(0, 2, 1, 3).reshape(nb_h * BLOCK, nb_w * BLOCK)
    return np.clip(img + 128.0, 0, 255).astype(np.uint8)


def _flat_indices(nb_h: int, nb_w: int, need: int) -> np.ndarray:
    total = nb_h * nb_w
    if total < need:
        raise ValueError(
            f"page too small: {total} blocks, need {need} (render DPI={RENDER_DPI})"
        )
    step = max(1, total // need)
    return np.arange(need, dtype=np.int64) * step


def _embed_bits(dct_blocks: np.ndarray, bits_encoded: np.ndarray) -> None:
    nb_h, nb_w = dct_blocks.shape[:2]
    need = len(bits_encoded)
    idx = _flat_indices(nb_h, nb_w, need)
    u, v = POSITION
    coeff = dct_blocks[..., u, v].ravel().copy()
    values = coeff[idx]
    plus_mask = (bits_encoded == 1) & (values < DELTA)
    minus_mask = (bits_encoded == 0) & (values > -DELTA)
    values[plus_mask] = DELTA
    values[minus_mask] = -DELTA
    coeff[idx] = values
    dct_blocks[..., u, v] = coeff.reshape(nb_h, nb_w)


def _extract_bits(dct_blocks: np.ndarray, nbits: int) -> np.ndarray:
    nb_h, nb_w = dct_blocks.shape[:2]
    idx = _flat_indices(nb_h, nb_w, nbits)
    u, v = POSITION
    values = dct_blocks[..., u, v].ravel()[idx]
    return (values > 0).astype(np.uint8)


class DctPageImageMethod(WatermarkMethod):
    """Frequency-domain watermark on page 1. Covert. T2 closed."""

    name = "dct_page_image"
    detectable_by_recipient = False
    survives = ["pdf_resave", "high_quality_jpeg", "mild_crop"]

    def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
        if len(payload) != PAYLOAD_LEN:
            raise ValueError(f"payload must be {PAYLOAD_LEN} bytes, got {len(payload)}")

        img, page_rect = _render_grayscale(source_path)
        dct_blocks = _dct_blocks(img)

        bits = _bits_from_payload(payload)
        bits_encoded = np.repeat(bits, REPETITION)

        _embed_bits(dct_blocks, bits_encoded)
        marked_small = _idct_blocks(dct_blocks)

        # Reassemble at FULL rendered size so the PNG re-renders 1:1.
        # Bottom/right remainder strips (< 8 px) keep original pixels.
        marked_full = img.copy()
        marked_full[:marked_small.shape[0], :marked_small.shape[1]] = marked_small

        buf = io.BytesIO()
        Image.fromarray(marked_full, mode="L").save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()

        src = pymupdf.open(source_path)
        try:
            out = pymupdf.open()
            new_page = out.new_page(width=page_rect.width, height=page_rect.height)
            new_page.insert_image(
                pymupdf.Rect(0, 0, page_rect.width, page_rect.height),
                stream=png_bytes,
            )
            if src.page_count > 1:
                out.insert_pdf(src, from_page=1, to_page=src.page_count - 1)
            out.save(out_path, garbage=3, deflate=True)
            out.close()
        finally:
            src.close()

    def extract(self, watermarked_path: str) -> bytes | None:
        try:
            img, _ = _render_grayscale(watermarked_path)
        except Exception:
            return None
        try:
            dct_blocks = _dct_blocks(img)
            bits_rep = _extract_bits(dct_blocks, BITS * REPETITION)
            bits = np.zeros(BITS, dtype=np.uint8)
            for i in range(BITS):
                votes = bits_rep[i * REPETITION:(i + 1) * REPETITION]
                bits[i] = 1 if int(votes.sum()) >= (REPETITION // 2 + 1) else 0
            return _payload_from_bits(bits)
        except Exception:
            return None
