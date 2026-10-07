# Scout runbook — Hunger list (queue)

**Owner:** Scout (pull) · approver (rank / unblock)  
**Schema:** [`SCHEMA.md`](SCHEMA.md)  
**Ranker:** `python -m hunger.ranker` (offline; no external data; no `.db`)  
**Strength floor:** packages need **≥ 70 / 100**. A lead below that floor is hunger, not send-ready.

This runbook is how Scout takes work. It is not a license to send, contact lawyers, or open external data.

---

## 0. Empty list

This clone ships no live queue. `hunger/tickets/` does not exist until the approver writes the first live ticket; the only tickets here are the synthetic examples in `hunger/fixtures/seed_tickets.json`. To see what the ranker prints, run it on those:

```
python -m hunger.ranker hunger/fixtures/seed_tickets.json
```

Once the approver has created `hunger/tickets/`, rank the live queue with `python -m hunger.ranker hunger/tickets`. If that folder is missing or holds no open tickets, the ranker prints the empty-list sentence and exits 0.

If the output is the empty-list sentence, stop. Approver writes tickets. Scout does not browse a private case inventory, does not query claim flats, and does not mount external data.

Claim from the ranker output. Default **N = 1**. The synthetic examples are `hunger/fixtures/seed_tickets.json`. Do not claim them as live work.

---

## 1. Rank, then claim top N

Default **N = 1**. Approver may name a larger N in the ticket batch note. Scout does not raise N to stay busy.

1. From repo root, on a `bot/` branch, rank the live queue (`hunger/tickets/`, created by the approver; not in this clone):

   ```
   python -m hunger.ranker hunger/tickets
   ```

2. Take the first **N** rows (`status` must be `open`).
3. **Claim** each taken ticket in the JSON file:
   - `status` → `claimed`
   - `owner` → Scout handle
   - `last_attempt` → now (UTC)
   - `updated_at` → now
4. Commit the claim on the same `bot/` branch before starting the pull. Two Scouts do not share one `open` row.

If the ranker and an approver-stamped dump disagree, **approver wins** after they re-run the ranker. Scout does not hand-edit `priority_score` to jump the queue.

---

## 2. One-tab discipline

One claimed ticket is one tab.

| Do | Do not |
|---|---|
| Read `pull_bound` / `evidence_hint` and the cited git path / public registry named there | Open a second escalate file “while I’m here” |
| Write the pull so a later package can cite **file + date + program** | Invent dollars, ranks, or a fraud % |
| Use live engines only after the pull is bounded | Dump external data, paste PHI, or run ingest |
| If the hint is empty: ask approver to add a hint or mark `blocked` | Query `.db` to invent a hint |

Allowed pull surfaces:  §4–§5 and KERNEL **Pull**. Public NPPES / LEIE / DOJ captions are fine. Tokenized aggregates only if already extracted in git.

**Halt:** any external data prefix, beneficiary row, or “just peek at the tokenized db.”

---

## 3. What “done” means (by gap type)

`done` means the **named gap is closed with a cite**, or a follow-on ticket exists and this one should not be pulled again. It does not mean LEAD, packaged, or sent. Close rules match .

| `gap_type` | Done |
|---|---|
| `escalate_missing_dates` | Investigation file (git) now has a billing **start and end month** with a program tag, **or** Scout logged that the months are not in git and opened `blocked` / a Data desk ask. No invented months. |
| `package_bounce` | Named B-rule defect is fixed; package builder rescores **≥ 70** **or** approver `decline`s with a logged reason. Do not recycle as soft LEAD. Do not put a &lt; 70 draft in a send pile. |
| `weak_lead` | Demoted off escalate **or** converted to a concrete dates / graph / provenance ticket. |
| `missing_graph` | Sourced people-entity edge **or** singleton statement with search log. Scout does not copy external data `sos/`. |
| `provenance_hole` | Every numeric cell tagged Medi-Cal vs Medicare vs CMS quality. |
| `label_debt` | Data desk ticket only (named approver OK). Scout does not write `.db`. News-only stays MONITOR. |
| `stale_score` | Live-engine score block written (pipeline + sML + hospice dual-run if hospice). No invented %. |
| `unworked_cluster` | First citeable pull logged against a **documented** ring id; then re-type if a package builder gap remains. |

Then:

- `status` → `done`
- `reason` appends a one-line **cite** (path + date)
- `updated_at` → now
- Commit on `bot/`. Do not merge `main`.

---

Clerk runbook (Phase 2): [packages/CLERK_RUNBOOK.md](../packages/CLERK_RUNBOOK.md) — how a scored draft becomes inbox or a `package_bounce` ticket.

---

## 4. Bounce → `package_bounce`

If during pull, score, or a package builder draft pass **any** PACKAGE_SPEC bounce rule B1–B10 fires:

1. Do **not** quietly keep packaging.
2. Finish or park the current ticket (`done` if the original gap is closed; else leave `claimed` / `blocked` with a note).
3. Approver (or Scout with approver glance) opens a **new** ticket:

   - `gap_type`: `package_bounce`
   - `reason`: `B<n> — <one line>` + pillar deficits; package id if one exists
   - `pull_bound` / `evidence_hint`: PACKAGE_SPEC bounce row + the draft path in git (no external data)
   - `status`: `open`

4. The new ticket is what the next Scout pulls. That is how pull quality improves.

Do not contact counsel to “get a label.” Do not treat LEAD as sent (Gate 7).

---

## 5. Blocked

Set `blocked` when the next step requires:

- a named approver OK (Data desk extract, external data, send — send is still approver-only and is **not** a Scout unblock),
- a git artifact that does not exist,
- or a gap type that is not in this schema.

Write what is missing. Stop. The approver ranks or writes the ask. Automation cannot waive this.

---

## 6. Gate check before the claim commit leaves the bot

1. Branch is `bot/…`. `main` untouched.
2. No lawyer / agency contact. No send.
3. No `.db` bytes changed.
4. No external data path and no PHI in the ticket or the pull note.
5. Work is this ticket (or an approver-named task).
6. LEAD was not treated as transmitted.

Triad on any draft that appears: **`send | fix | decline`**. Default is never implicit send.
