# Nyaraka Documentation

Welcome. Nyaraka is a document distribution system that fingerprints every
copy so leaks can be traced to a single recipient.

## Contents

| Doc | Audience | Purpose |
|-----|----------|---------|
| architecture.md | All | Layered architecture, components, data flows |
| getting-started.md | Devs | Clone -> running stack in <30 min |
| database-schema.md | Devs / DBA | Every table, column, index |
| watermarking.md | Devs | Engine contract, method registry, tradeoffs |
| api-reference.md | Devs / Integrators | Every endpoint, request, response |
| security.md | All | Trust boundaries, RBAC, key handling, threats |
| deployment.md | Ops | Docker Compose -> production |
| operations.md | Ops | Backup, key rotation, incident response |
| glossary.md | All | Terms: fingerprint, payload, ledger, ... |
| contributing.md | Devs | Branching, tests, PR standards |
| changelog.md | All | Version history |
| design/ | All | Deep-dive design notes per subsystem |
| operations/ | Ops | Runbooks per alert |

## Status legend

- stable - reflects implemented behavior
- draft - under active discussion
- stub - placeholder, do not rely on yet

Every doc file has a status line at the top. Update it as the doc matures.
