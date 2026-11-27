# Changelog

All notable changes. Format: Keep a Changelog, versioning: SemVer.

## [Unreleased]

### Added

- Documentation tree (docs/) - architecture, schema, watermarking,
  API, security, deployment, operations, glossary, contributing.

## [0.1.0] - TBD

### Planned

- Flask control plane with auth, upload, distribute, forensics routes
- Celery workers: nyaraka-mark, nyaraka-decode
- Engine: aegis_freq, pymupdf_text, homoglyph
- Append-only audit log with hash chain
- Docker Compose dev + prod stacks

## [0.2.0] - TBD

### Planned

- Coded fingerprints (Tardos / ECC) for collusion resistance
- OCR preprocessing for scanned leaks (analog hole mitigation)
- Prometheus metrics endpoint
- S3/MinIO storage backend GA

## [0.3.0] - TBD

### Planned

- Multi-tenant isolation
- HSM integration for master key
- Kubernetes manifests
