# Clerk / Scout runbook

**Owner:** clerk (runs the package builder) · Scout (evidence pull) · approver (dock / hunger)
**Feedstock gate:** [FEEDSTOCK_GATE.md](FEEDSTOCK_GATE.md) · `python -m packages.feedstock_gate` (B11; `--require-referral` before the package builder runs)
**Scorer:** `python -m packages.strength` (offline; no external data; no `.db`)
**Strength floor:** **≥ 70 / 100**. Below the floor is a bounce, not a soft lead.
**Hunger:** [hunger/SCOUT_RUNBOOK.md](../hunger/SCOUT_RUNBOOK.md)

This runbook is how the clerk builds a package with the package builder and how a bounce becomes a `package_bounce` hunger ticket. It is not a license to send, contact lawyers, or open external data.

---

## 0. Feedstock probe (before anything else)

**Code gate first** (`packages/feedstock_gate.py`). Do not build a referral package until this exits 0:

```
python -m packages.feedstock_gate --npi <NPI> --db <tokenized.db> --require-referral
# or citeable JSON / Cover text (offline, no external data):
python -m packages.feedstock_gate --from-json packages/demo/feedstock/demo-0000000881-ready.json --require-referral
```

`!lawyer_ready` or missing row → **B11 / tip-only** unless `--approver-override --named-by approver`.
Month×AO readiness uses months + claims + benes, not `SUM(paid)` alone.

For each subject NPI, keep a citeable probe result:

```sql
SELECT npi, has_medicaid_months, month_count, ao_name, ao_source, lawyer_ready
FROM npi_feedstock WHERE npi = '<NPI>';
```

| Result | Action |
|---|---|
| `lawyer_ready = 1` | Proceed to §1 |
| `lawyer_ready = 0` / missing | **B11 bounce** or tip-only. Do not build a referral package. |
| approver named override | Note on Cover; proceed |

AO is from `person_entity_links` (`authorized_official`) only. Do not invent one from `nppes_active`.

Data desk refresh (explicit approval): `scripts/build_npi_feedstock_20260904.py`.

---

## 1. What the clerk consumes

Hunger tickets first. The package builder does not read a private case inventory.

Allowed feedstock (cite only):

- A claimed hunger ticket’s `pull_bound` / `evidence_hint`
- Already-in-git LEAD / ring / DHCS drafts named on that ticket
- Public registries (NPPES, LEIE, DOJ captions)
- `npi_feedstock` / `exhibit_monthly` / `suspect_registry` probe results (cite flags + months; do not paste external data paths into the package body)
- The clerk's gap inventory (not in this clone)

Feedstock is **inventory**. Templates with `XX.X%`, brace-brace stubs, or empty Cover/§9 are not packages.

Fixtures under `packages/fixtures/` are for the unit test. Do not move them into `human_review/`.

---

## 2. How the clerk builds

States: `collecting → draft_package → human_review → approved_hold → sent`.

| State | Who writes | Rule |
|---|---|---|
| `collecting` | Scout / clerk | Citeable extracts only. No package ID yet. Feedstock probe logged. |
| `draft_package` | clerk | Copy [TEMPLATE.md](TEMPLATE.md) to `inbox/draft_package/pkg-YYYYMMDD-<npi-or-ring>-vN.md`. Fill **all ten** sections. |
| `human_review` | clerk (via the package builder) | **Only** if Strength ≥ 70, zero bounce rules (incl. B11), triad on the Cover. |
| `approved_hold` | **approver only** | explicit approval. Still not a send. |
| `sent` | **approver only** | The package builder never writes this directory. |

```
python -m packages.strength packages/inbox/draft_package/pkg-….md
```

If `eligible_for_inbox` is true: move (or copy) the file to `packages/inbox/human_review/`. Do not mark it sent.

Phase 3 one-command loop (demo feedstock; workspace is `packages/builder_out/`, not the live inbox):

```
python -m packages.package_builder
python -m packages.package_builder --from-json packages/demo/feedstock/demo-0000000882-bounce.json
```

See [PACKAGE_BUILDER.md](PACKAGE_BUILDER.md). The loop never writes `sent/`.

If `eligible_for_inbox` is false: **stop packaging**. Bounce (section 3).

Cover must already show:

- `DRAFT — APPROVER REVIEW`
- package ID
- program tags that appear in the body
- triad **`send | fix | decline`** (never implicit send)
- Strength table (Evidence / Dates / Graph / No scaffold / Provenance / Asks)
- feedstock `lawyer_ready` (or approver override)

Biggest feedstock holes (from the 2026-09-04 clerk inventory): Cover triad + Strength table, §9 What we are not claiming, Graph proven/inferred, Provenance without external data/SHAP, No scaffold on brace-brace / `XX.X%`, **missing feedstock probe**.

---

## 3. Bounce → `package_bounce` hunger ticket

When the scorer returns Strength **< 70** or any B1–B11 rule (scaffold leakage / feedstock fail included):

1. Do **not** put the file in `human_review/`.
2. Do **not** quietly keep packaging.
3. Emit a hunger ticket and leave it for approver to drop into `hunger/tickets/` (live queue is not auto-written):

   ```
   python -m packages.strength path/to/draft.md --bounce-ticket SYN-NNNN
   ```

   The JSON is a `package_bounce` row: bounce id (B1–B11) + pillar deficits + package id. That is what [hunger/ranker.py](../hunger/ranker.py) requires.

4. Scout’s next pull is that ticket ([hunger/SCOUT_RUNBOOK.md](../hunger/SCOUT_RUNBOOK.md) §4). Close it only when the package builder rescores **≥ 70** or approver `decline`s with a logged reason.

Decline-class bounces (B6 PHI/external data/SHAP, B8 closed without instrument, B10 invented commercial): **decline the draft**. Do not redact later in the same file.

---

## 4. What the clerk and the package builder do not do

- Contact lawyers / agencies / defendants / journalists.
- Treat LEAD or Strength ≥ 70 as permission to send (Gate 7).
- Advance `approved_hold` or `sent` (approver only).
- Open external data or edit `.db` (Data desk + explicit approval only).
- Invent unique benes, days, SOS officers, dollars, live ML %, or NPIs.
- Ship brace-brace placeholders, `XX.X%`, or a missing §9.
- Attach SHAP internals or an external data path.
- Treat `nppes_active` as full NPPES / invent AO.
- Render HTML to “add points” (theme adds 0).

---

## 5. Gate check before a draft leaves the bot

1. Branch is `bot/…` until approver-named cutover. No silent `main` rewrite.
2. No lawyer / agency contact. No send.
3. Cover shows **`send | fix | decline`**.
4. Feedstock probe passed (`lawyer_ready=1`) or approver override named.
5. No `.db` bytes changed by the package builder.
6. No external data path and no PHI in the package body.
7. Work maps to a hunger ticket or an approver-named task.
8. LEAD / inbox item was not treated as transmitted.

If any box is unchecked, the file is not in the inbox.
