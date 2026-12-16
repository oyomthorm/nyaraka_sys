# Changelog

All notable changes. Format: Keep a Changelog, versioning: SemVer.

## [Unreleased]

### Added

- `dct_page_image` - covert 8x8 DCT frequency-domain watermark (closes T2)
  - Renders page 1 at 200 DPI, embeds 608-bit payload via DCT coefficient sign
  - REPETITION=5 majority vote, DELTA=10 for robustness
  - Page 1 becomes image-only: text extractors see zero bytes, no visual anomaly
  - Survives PDF re-save, high-quality JPEG, mild crop
  - Requires scipy + Pillow
- Documentation tree (docs/) - architecture, schema, watermarking,
  API, security, deployment, operations, glossary, contributing.

### Changed

- Registry order: dct_page_image, pymupdf_text, aegis_freq (stub), homoglyph
- `aegis_freq` documented as v0.2 stub (raises NotImplementedError)

### Security

- T2 (recipient detects marking) closed by dct_page_image for covert path

## [0.1.0] - TBD

### Planned

- Flask control plane with auth, upload, distribute, forensics routes
- Celery workers: nyaraka-mark, nyaraka-decode
- Engine: aegis_freq, pymupdf_text, homoglyph
- Append-only audit log with hash chain
- Docker Compose dev + prod stacks

## [0.2.0] - TBD

### Planned

- Real `aegis_freq` frequency-domain implementation (spread-spectrum, Hadamard)
- Coded fingerprints (Tardos / ECC) for collusion resistance
- OCR preprocessing for scanned leaks (analog hole mitigation)
- Prometheus metrics endpoint
- S3/MinIO storage backend GA

## [0.3.0] - TBD

### Planned

- Multi-tenant isolation
- HSM integration for master key
- Kubernetes manifests
