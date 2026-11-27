# Contributing

**Status:** draft

## Branching

- main - always deployable
- feat/<short> - features
- fix/<short> - bug fixes
- docs/<short> - documentation only

## Commit convention

    <type>(<scope>): <imperative summary>

    <body>

    Refs: #<issue>

Types: feat, fix, docs, refactor, test, chore, perf.

Example:

    feat(engine): add AegisFreqMethod.embed

## Tests

- tests/unit/ - pure functions (engine, crypto, hashing)
- tests/integration/ - Flask + DB, no Celery
- tests/e2e/ - full distribute -> leak -> decode round trip

    docker compose exec nyaraka-web pytest tests/unit -q
    docker compose exec nyaraka-web pytest tests/integration -q
    docker compose exec nyaraka-web pytest tests/e2e -q

Target: at least 85 percent coverage on nyaraka_engine and nyaraka/services.

## PR checklist

- [ ] Doc updated (which file? listed in PR body)
- [ ] Tests added/updated
- [ ] alembic migration if schema changed
- [ ] CHANGELOG entry under Unreleased
- [ ] No secrets in diff
- [ ] Reviewer tagged (at least 1)

## Style

- Python: ruff + black, line length 100
- SQL: lowercase keywords
- PowerShell: Set-StrictMode -Version Latest in scripts
- Markdown: ATX headings, tables aligned, code blocks indented 4 spaces
