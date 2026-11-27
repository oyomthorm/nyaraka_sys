# Operations - Backup and Restore

**Status:** stub

## 1. Backup (nightly)

- pg_dump of nyaraka-db -> encrypted to S3 (s3://<bucket>/nyaraka/db/)
- storage/masters/ -> synced to S3 (s3://<bucket>/nyaraka/masters/)
- storage/distributed/ -> synced to S3 (s3://<bucket>/nyaraka/distributed/)
- storage/evidence/ -> synced to S3 (s3://<bucket>/nyaraka/evidence/)

Retention: 30 daily, 12 monthly, 7 yearly.

## 2. Backup verification (weekly)

- Restore latest pg_dump into a scratch DB
- Run flask nyaraka verify-audit-chain against scratch DB
- Alert on mismatch, quarantine the dump

## 3. Restore

    1. Stop web + workers
    2. pg_restore from latest dump
    3. Sync storage/masters and storage/distributed from S3
    4. flask nyaraka verify-audit-chain
    5. Start workers, then web

## 4. Disaster recovery targets

| Metric | Target |
|--------|--------|
| RPO (Recovery Point Objective) | 24 hours |
| RTO (Recovery Time Objective) | 4 hours |

## 5. Open items

- Full runbook tested quarterly (schedule TBD)
- Encryption key for S3 backups stored in ops vault (TBD)
- Cross-region replication strategy (v2)
