# Watermarking Engine

**Status:** draft

The engine lives in nyaraka_engine/. It is independent of Flask and
Celery - swappable, testable in isolation.

## 1. Contract

    # nyaraka_engine/base.py
    from abc import ABC, abstractmethod

    class WatermarkMethod(ABC):
        name: str
        detectable_by_recipient: bool
        survives: list[str]

        @abstractmethod
        def embed(self, source_path: str, payload: bytes, out_path: str) -> None:
            """Write watermarked copy of source_path to out_path."""

        @abstractmethod
        def extract(self, watermarked_path: str) -> bytes | None:
            """Return the embedded payload, or None if not recoverable."""

Payload is an opaque bytes blob - NOT a string. Methods treat it as bytes
end-to-end and must not peek inside. Content is defined by
nyaraka.services.fingerprint (see 4).

## 2. Method registry

    # nyaraka_engine/registry.py
    _METHODS = {
        "dct_page_image": DctPageImageMethod(),  # v0.1 - covert, T2 closed
        "pymupdf_text":   PyMuPDFTextMethod(),   # v0.1 - detectable fallback
        "pymupdf_text_ocr": PyMuPDFTextOcrMethod(),  # v0.1.5 - visible hex, scan-tolerant
        "aegis_freq":     AegisFreqMethod(),     # v0.1.8 - kerning-based, covert
        "homoglyph":      HomoglyphMethod(),     # v0.1 - text-only
    }

    def get_method(name): return _METHODS[name]
    def all_methods():     return list(_METHODS.values())

## 3. Methods shipped with v1

| Method | Covert? | Survives | Does NOT survive |
|--------|---------|----------|-------------------|
| dct_page_image | YES | PDF re-save, high-quality JPEG, mild crop | heavy re-render, print-scan, OCR |
| aegis_freq | YES | PDF re-save | heavy re-render, print-scan, crop (v0.2: better) |
| pymupdf_text | no | text extraction, copy | flattening, OCR |
| pymupdf_text_ocr | no | text extraction, copy, print+scan (OCR), OCR | heavy crop, re-typeset, mark removal |
| homoglyph | no | plain-text copy, HTML render | PDF (glyph encoded) |

Default for PDFs: pymupdf_text. Covert option: dct_page_image (use require_covert=true).
Fallback for text-heavy PDFs on non-sensitive plans: pymupdf_text.
homoglyph banned for docs tagged high-sensitivity (see 8).

## 4. Payload format

The payload is an **encrypted, authenticated, opaque binary blob**. Its
only purpose is to be embedded verbatim and recovered verbatim. Neither
human nor statistical analysis can tell it apart from random content.

Wire format (76 bytes):

    [ nonce (12) ] [ AES-GCM ciphertext+tag (64) ]

Plaintext (48 bytes, all big-endian):

    recipient_id (16) | document_id (16) | signed_ts_s (8) | doc_hash_prefix (8)

Cipher: AES-256-GCM. Key: NYARAKA_MASTER_KEY (32 bytes) held only by
nyaraka-mark workers.

**Why encrypted instead of signed-clear?**

A signed-clear payload (e.g. NYR1.<base64(json)>.<sig>) leaks the
recipient_id to anyone who finds the mark, advertises Nyaraka by prefix,
and is greppable. Encryption removes all three leaks at once at negligible
cost.

**Forgery resistance:** AEAD tag requires the master key. A recipient with
the payload bytes still cannot produce a valid tag for a forged recipient.

**Non-repudiation:** provided by the audit chain (row_hash / prev_hash),
not by the payload. The payload proves authenticity; the ledger proves
issuance time. Distinct concerns, distinct mechanisms. See 7.

## 4.1 Adversarial analysis (recipient-side)

Threats and mitigations:

| # | Threat | Mitigation | Status |
|---|--------|-----------|--------|
| T1 | Recipient decodes their own mark | Payload is AEAD-encrypted; recipient has no key | OK |
| T2 | Recipient detects Nyaraka marking | dct_page_image: no text layer, no visual anomaly; aegis_freq: sub-pixel kerning, imperceptible; pymupdf_text: hex text extractable | OK (per method, see 4.2) |
| T3 | Recipient strips mark before leaking | Payload carries doc_hash_prefix; distributed_hash in ledger; strip = provable alteration | OK |
| T4 | Recipient forges another recipient mark | AEAD tag requires master key | OK |
| T5 | Two recipients diff copies to isolate mark | v2: coded fingerprints (ECC) with redundancy | Planned |
| T6 | Insider with master key runs decode | RBAC + rate limit + audit; master key never on web tier | Partial |

Residual risks acknowledged:

- **Analog hole (print -> scan).** aegis_freq survives mild transforms but
  not print+scan. v2 adds OCR-tolerant embedding. If a leak was scanned,
  attribution returns confidence=low; the doc_hash_prefix is still
  recoverable if the mark survives at all.
- **Insider with the master key.** By definition can decrypt anything.
  Not preventable; detectable via audit (every decode writes an audit row,
  even on failure).
- **Collusion without mark-removal.** Two recipients can see their own two
  ciphertexts. They can neither read either blob nor predict the embedding
  location for aegis_freq without knowing the algorithm. v2 coded
  fingerprints still catch them if they attempt removal.

## 5. Embed lifecycle (worker)

    task mark(distribution_id):
        dist = db.get(Distribution, distribution_id)
        method = registry.get_method(dist.marking_method)

        # 1. build opaque payload
        payload = fingerprint.build(
            recipient_id=dist.recipient_id,
            document_id=dist.document_id,
            doc_hash=dist.document.original_hash,
            signed_ts=None,  # now
        )

        # 2. embed into a temp file
        method.embed(master_path, payload, tmp_out)

        # 3. store watermarked copy
        uri, sha = storage.put("distributed", read(tmp_out))

        # 4. update ledger row
        dist.watermarked_uri = uri
        dist.watermarked_hash = sha
        dist.status = "done"
        dist.distributed_at = now()
        dist.signed_timestamp = from_ts(payload_ts)

        # 5. append audit
        ledger.write_audit(
            "DISTRIBUTE",
            target_type="distribution",
            target_id=dist.id,
            metadata={"method": dist.marking_method, "sha": sha},
        )
        db.commit()

## 6. Extract lifecycle (worker)

    task decode(evidence_id):
        evidence = db.get(Evidence, evidence_id)

        for method in registry.all_methods():
            raw = method.extract(evidence_path)
            if raw is None:
                continue
            parsed = fingerprint.parse(raw)
            if parsed is None:
                continue  # not ours, or tampered, or wrong key
            dist = find_distribution(parsed)
            break

        if not parsed:
            record_failure(evidence, "no_matching_payload")
            return

        # compute confidence
        confidence = "high"
        if not verify_doc_hash_prefix(evidence, parsed):
            confidence = "low"   # leak file was modified post-distribution
        if multiple_candidates(dist):
            confidence = "medium"

        record_match(evidence, parsed, dist, confidence)
        ledger.write_audit(
            "DECODE",
            target_type="evidence",
            target_id=evidence.id,
            metadata={"confidence": confidence, "method": method.name},
        )

## 7. Non-repudiation model

Two distinct guarantees, two distinct mechanisms:

| Guarantee | Mechanism | Proves |
|-----------|-----------|--------|
| Payload authenticity | AES-256-GCM tag | This payload was emitted by *this* server with *this* master key |
| Issuance timestamp | Audit chain row_hash | This distribution existed at time T, before the leak |

Non-repudiation requires **both**. A payload alone proves the mark is ours,
but a malicious admin could claim a recipient forged their own mark if
there was no ledger. The ledger alone proves we distributed *something* at
time T, but does not prove the leaked copy came from a specific recipient
without a payload match. Together: payload proves which copy, ledger
proves we issued it before the leak.

Asymmetric signing (Ed25519) is deferred to v2 for the cross-tenant case
(a third party verifies a mark without our key). Not needed for single-
tenant attribution.

## 8. Covertness contract

Every method declares detectable_by_recipient. The distribute endpoint
enforces:

    POST /documents/<id>/distribute
        { "recipient_ids": [...], "method": "aegis_freq", "require_covert": true }

    If require_covert=true and method.detectable_by_recipient=true:
        -> 400 COVERTNESS_REQUIRED

Organisation policy (future): high-sensitivity docs must use
require_covert=true. Their leaks are always attributable without the
recipient noticing the mark.

## 9. Collusion resistance (v2)

Today: one payload per distribution, one mark position per page.

v2: coded fingerprints (Tardos or orthogonal ECC). Every copy embeds a
different set of redundant code bits across regions; removal of a subset
still identifies at least one of the colluding recipients. Tracked in
docs/changelog.md.

## 4.2 Method tradeoffs (v0.1)

Two working methods ship in v0.1. Neither is strictly better - they serve
different document classes. Choose per-document via the `method` field on
`POST /documents/<id>/distribute`.

| Property | pymupdf_text | dct_page_image |
|----------|--------------|----------------|
| Text extractable from page 1? | yes | **no** |
| Copy-paste / search on page 1? | yes | **no** |
| Screen-reader accessible? | yes | **no** (page 1 only) |
| Visible to pdfminer / pdftotext? | **yes** (hex string) | **no** |
| Robust to JPEG recompress? | yes | yes (high quality) |
| Robust to print+scan? | yes | partial |
| Page 1 file size | unchanged | ~5-10x |
| Survives PDF re-save? | yes | yes |
| Detectable by recipient? | **yes** | **no** |
| Survives print+scan? | no | no (both methods) — use `pymupdf_text_ocr` |
| Covert (require_covert ok)? | no | **yes** |

### Decision guide

- **Non-sensitive docs, need searchability** -> `pymupdf_text` (default).
- **Sensitive docs (contracts, NDAs, board packs)** -> `dct_page_image`
  with `require_covert=true`. Recipient cannot detect the mark.
- **Legacy text-only uploads** -> `homoglyph` (v0.2).

### Why dct_page_image preserves visible content but not text

Page 1 is rendered at 200 DPI to grayscale, marked in the DCT domain,
and re-embedded as a PNG. The rendered pixels are essentially identical
to the original (DELTA=6 => <0.1 gray-level amplitude perturbation). To
a reader, the page looks *exactly* the same. But the PDF no longer
contains a text layer on page 1 - it contains an image. That trade-off
is the entire point: no text, no detectable mark.

### v0.2 improvements planned

- **Per-document stride** (currently stride derives from page size only).
  Two marked copies of the same doc have the same block pattern; a
  collusion attack could diff their DCT coefficient maps. v0.2 will
  seed stride from the doc hash + a per-distribution nonce.
- **Image-domain redundancy** - embed in a subset of PNG palette
  entries in addition to DCT, for extra robustness against heavy
  recompression.
- **True `aegis_freq`** - the current stub is reserved for a proper
  frequency-domain implementation with sync markers and error-
  correcting codes.
