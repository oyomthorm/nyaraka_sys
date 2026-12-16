# Security Model

**Status:** draft

## 1. Trust boundaries

    [Internet]
        |  TLS (nyaraka-gateway)
    +---v----------+
    | Public zone  |  only :443 exposed, JWT + RBAC enforced
    +---+----------+
        |  internal docker network (no external ports)
    +---v------------------------------------------------+
    | NYARAKA private zone                               |
    | web <-> db       (ledger, append-only audit)       |
    | web <-> redis    (broker)                          |
    | worker <-> db / redis / storage                    |
    | secrets: docker secrets (master key, JWT key)      |
    +--------------------+-------------------------------+
                         |
                 +-------v--------+
                 | Nyaraka Storage| masters, distributed, evidence
                 +----------------+

## 2. RBAC

| Role | Can |
|------|-----|
| admin | upload, distribute, download masters, run forensics, manage users |
| auditor | read ledger, run forensics, view evidence reports |
| recipient (implicit) | download only their own distribution |

Enforced by nyaraka/middleware/rbac.py decorators on every route.

## 3. Secrets

| Secret | Where | Rotation |
|--------|-------|----------|
| NYARAKA_SECRET_KEY | Flask signing, docker secret | quarterly |
| NYARAKA_JWT_SECRET | JWT signing | quarterly |
| NYARAKA_MASTER_KEY | payload AEAD encryption, **only in nyaraka-mark and nyaraka-decode** | yearly, dual-key overlap |
| POSTGRES_PASSWORD | db | quarterly |

**nyaraka-web never has NYARAKA_MASTER_KEY.** Only nyaraka-mark can
encrypt or decrypt fingerprints. This means:

- An attacker who owns the web tier can steal documents and sessions, but
  cannot read or forge any recipient fingerprint.
- An attacker who owns a marking worker can read the ledger and decrypt
  fingerprints for docs still in the DB, but cannot read masters
  (they only see a signed URL of the master).
- Only an attacker who owns both web AND marking worker can fully
  compromise the system.

Deployment enforces the separation: NYARAKA_MASTER_KEY is injected via
Docker secret only into the nyaraka-mark container.

**Note:** The boundary is enforced by deployment, not code isolation. `nyaraka.services.fingerprint` reads `NYARAKA_MASTER_KEY` from the environment if present. Web-tier code paths must not call into it; the absence of the env var in the web container is the structural safeguard.

## 4. Audit integrity

audit_log is a hash chain:

    row_hash[n] = sha256( prev_hash[n] || canonical_json(row[n]) )

- App DB role has INSERT only on audit_log - no UPDATE, no DELETE.
- Nightly verify walks the chain; alerts on first mismatch.
- Every decode attempt (success or failure) writes an audit row.

## 5. Threats (STRIDE + adversarial)

| Threat | Mitigation |
|--------|-----------|
| Spoofing - forged JWT | short-lived tokens, rotation, refresh-only flow |
| Tampering - ledger edits | append-only role, hash chain, nightly verify |
| Repudiation - "you added the mark after leak" | signed timestamp + audit chain |
| Info disclosure - master leak | masters admin-only, never via recipient routes |
| DoS - upload spam | rate limiter per-IP and per-user on upload/decode |
| Elevation - role bypass | central RBAC decorator, audited role changes |
| **T1** recipient reads own mark | AEAD-encrypted payload, key not on recipient side |
| **T2** recipient detects marking | dct_page_image: no text, no visual anomaly (T2 closed); pymupdf_text: hex extractable (accepted for non-sensitive docs) |
| **T3** recipient strips mark | doc_hash_prefix binds payload to issued copy |
| **T4** recipient forges mark | AEAD tag requires master key |
| **T5** collusion | v2 coded fingerprints |
| **T6** insider decode | see 5.1 |

## 5.1 Insider threat model

Assumptions:

- Admins are trusted to upload, distribute, and start investigations.
- Auditors are trusted to read the ledger and evidence reports.
- Neither is trusted to have root access to the marking worker container.

Controls against insider misuse:

1. **Master key isolation.** NYARAKA_MASTER_KEY lives only in the
   nyaraka-mark container environment. Shelling into nyaraka-web or
   nyaraka-decode gives no access to it.
2. **Every decode is audited.** Success and failure both write an
   audit_log row with actor_id, evidence_id, timestamp, and the extracted
   payload (encrypted). An admin cannot silently run trial decodes against
   many candidate files.
3. **Rate limit on /forensics/decode.** Default: 20/hour per user, 200/day
   per org. Prevents mass trial-and-error guessing (which is already
   cryptographically infeasible but still auditable).
4. **Separation of duties (process control).** In production, the person
   who creates distributions should not be the same person who runs leak
   investigations. Enforced by operational policy + roster, not by RBAC,
   in v1.
5. **Evidence immutability.** Evidence files are content-addressed;
   re-submission reuses the row. Original evidence is never overwritten,
   even by an admin.

Residual insider risks (accepted for v1):

- An insider with shell access to nyaraka-mark can decrypt any stored
  payload. Detectable only via out-of-band host monitoring.
- An insider can retrieve the master key and forge payloads. Mitigated by
  rotating the master key (yearly, dual-key overlap) and by cross-checking
  every suspicious payload against the ledger.

## 6. Out of scope for v1

- Hardware security module (HSM) for master key
- End-to-end encryption of evidence storage
- Multi-tenant isolation (single tenant per deployment in v1)
- Asymmetric cross-tenant proofs (Ed25519, v2)
