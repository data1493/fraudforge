# Bounce log — package builder

The table below is the bounce-rule list. This file records **how** the package builder applies them and the Phase 2 **honest feedstock bounce**. It is not a send pile.

---

## B1–B11 (package builder actions)

| # | Rule | Package builder action |
|---|---|---|
| B1 | Strength < 70 | `fix` + `bounce_to_hunger` (pillar deficits) |
| B2 | Required section missing or empty; Cover missing `DRAFT — APPROVER REVIEW` or Strength table (Evidence/Dates columns) | `fix` |
| B3 | Scaffold / placeholder (`TODO`, `TBD`, `XX.X%`, `[amount]`, `lorem`, `Pending drill-down`, brace-brace) | `fix`; No scaffold = 0 |
| B4 | Dollar or rank without program tag (or "the database says") | `fix`; Provenance = 0 |
| B5 | Hospice finding with only ML or only the GIP/quality family (GIP tier **or** GIP % / pure-GIP / CMS late live discharge / HCI) | `fix` |
| B6 | PHI, external data path, beneficiary row, or unstripped SHAP | `decline` the draft |
| B7 | Asks that perform or imply contact | `fix` (strip) or `decline` |
| B8 | `closed` / charges without a government instrument | `decline` or demote inventory |
| B9 | Package treats LEAD as already sent | `fix`; Gate 7 |
| B10 | Invented users, revenue, sold package, valuation | `decline` that section |
| **B11** | `npi_feedstock.lawyer_ready = 0` (or missing) without approver override | `fix` or **tip-only**; no referral package |

A bounce is a label. `python -m packages.strength <file> --bounce-ticket SYN-NNNN` prints a `package_bounce` hunger ticket. Phase 3 `python -m packages.package_builder` writes that ticket under `packages/builder_out/hunger/` (not the live `hunger/tickets/` queue). Approver / Scout may later copy one into `hunger/tickets/`.

See also [FEEDSTOCK_GATE.md](FEEDSTOCK_GATE.md) and `python -m packages.feedstock_gate --require-referral`.

---

## Fixture bounce

Score the files under `packages/fixtures/` and `packages/demo/`. A live `package_bounce` ticket is not auto-opened. Fixture bounce tickets stay in tests. Nothing here is copied to `packages/inbox/human_review/`.

**2026-09-04 index batch:** LEAD without `suspect_registry.lawyer_ready` is inventory/hunger, not referral. Probe before package builder (`packages/feedstock_gate.py`).

---

## Inbox vs bounce

| Location | Meaning |
|---|---|
| `packages/inbox/human_review/` | Strength ≥ 70, zero B-rules (incl. B11), triad present. Still not sent. |
| Hunger `package_bounce` | Named defect. Pull this next. |
