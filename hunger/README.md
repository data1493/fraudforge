# Hunger list (Phase 1)

Ranked gap tickets Scout must pull from. Approver ranks. Scout claims. Nobody browses a database to find work.

| File | Job |
|---|---|
| [SCHEMA.md](SCHEMA.md) | Ticket fields, gap types, status, scoring rules, and the eight promote types. Strength floor ≥ 70 |
| [ranker.py](ranker.py) | Offline priority scorer (`python -m hunger.ranker`; `--self-test` on fixtures) |
| [SCOUT_RUNBOOK.md](SCOUT_RUNBOOK.md) | Claim top N, one-tab, done, bounce |
| [fixtures/seed_tickets.json](fixtures/seed_tickets.json) | Synthetic examples for tests only |

**Phase 2 package builder:** [`packages/`](../packages/README.md) — package builder scores here; a bounce opens a `package_bounce` ticket (see [SCOUT_RUNBOOK.md](SCOUT_RUNBOOK.md) §4). Still no lawyer contact, `.db` edits, or merge to `main`.

**Phase 3 retrain:** [`retrain/`](../retrain/README.md) — fail-closed trigger + eval gate. An eval **fail** opens a `stale_score` ticket. Still no auto-apply, `.db` edits, or merge to `main`.

**Phase 4 counsel:** [`counsel/`](../counsel/README.md) — draft-only CRM. Still no lawyer contact, `.db` edits, or merge to `main`.
