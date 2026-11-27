# Glossary

**Status:** draft

| Term | Meaning |
|------|---------|
| Nyaraka | Swahili for "documents"; the system name |
| Master document | The original upload, never distributed directly |
| Recipient | A person or entity receiving a fingerprinted copy |
| Fingerprint / payload | The unique, signed blob embedded in a copy |
| Distribution | One (document, recipient, payload) triple - a ledger row |
| Marking | The act of embedding a payload into a copy |
| Decoding | The act of extracting a payload from a leaked file |
| Ledger | The distributions table + append-only audit_log |
| Control plane | Flask app (nyaraka-web) - orchestration, auth |
| Data plane | Celery workers (nyaraka-mark, nyaraka-decode) |
| Watermark method | An algorithm implementing WatermarkMethod.embed/extract |
| Frequency-domain watermark | Robust scheme (e.g. Aegis) that survives re-encoding |
| Homoglyph | Visually identical character used to encode payload bits |
| Zero-width character | Invisible codepoints inserted to encode bits |
| Analog hole | Loss of digital watermark through print -> scan |
| Collusion attack | Two recipients diffing copies to hide their fingerprints |
| Coded fingerprint | ECC-based payload set designed to resist collusion |
| Traceability ledger | The signed, hash-chained record of every distribution |
| Evidence | A leaked file submitted for decoding |
| Confidence | high / medium / low / none - decode certainty |
| TSA | Trusted timestamp authority - external non-repudiation proof |
