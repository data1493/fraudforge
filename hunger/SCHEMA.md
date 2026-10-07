# Hunger ticket schema (queue)

**Phase:** 1  
**Store:** [`fixtures/seed_tickets.json`](fixtures/seed_tickets.json)  
**Ranker:** [`ranker.py`](ranker.py) — rule-based, offline, no external data, no `.db`  
**Runbook:** [`SCOUT_RUNBOOK.md`](SCOUT_RUNBOOK.md)

A hunger ticket is **ranked ignorance**. It names one gap a Scout can close in one pull. It is not a fraud score, not a dollar figure, and not permission to send.

**Strength floor: ≥ 70 / 100.** A lead below that floor is hunger, not package-builder-ready and not send-ready.

The seed file is synthetic. It is not a live queue.

---

## Ticket fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `id` | string | yes | Stable ticket id. Format `SYN-NNNN` (zero-padded). Fixtures use `SYN-0001`… |
| `gap_type` | enum | yes | One of approver’s eight promote types below. |
| `subject` | object | yes | Who/what the gap is about. `{kind, id}` — see Subject. |
| `pointers` | list of strings | no | Existing artifacts only (NPI or a path in this repository). Hygiene field. |
| `pull_bound` | string or null | no | What Scout may read — **no external data**. If empty, `evidence_hint` is the bound. |
| `priority_score` | integer or null | no | Ranker weight (higher = pull sooner). Ranker **recomputes**; stored value is a dump. |
| `rank` | integer or null | no | 1-based pull order after ranking (hygiene: **lower = pull first**). Stamped by the ranker. |
| `reason` | string | yes | Why this ticket exists. Cite an **existing** artifact or a named bounce rule. No invented dollars, ranks, or enforcement claims. `package_bounce` must carry bounce id (B1–B10) or pillar deficits. |
| `status` | enum | yes | Operational: `open` \| `claimed` \| `done` \| `blocked`. Hygiene promote aliases also accepted: `pulled` \| `scored` \| `packaged` \| `closed`. |
| `owner` | string or null | no | Role or handle while claimed/pulled. Null when `open`. |
| `created_at` | ISO-8601 UTC | yes | Ticket birth. |
| `updated_at` | ISO-8601 UTC | yes | Last field change. |
| `last_attempt` | ISO-8601 UTC or null | no | Last Scout pull / claim clock. Null = never pulled. |
| `evidence_hint` | string or null | no | Alias / extra pull surface. Same external data ban as `pull_bound`. |

Do not add fields that look like investigation metrics (`fraud_pct`, `paid_usd`, `users`). Those are not hunger fields.

---

## Subject

`subject.kind` is exactly one of:

| kind | `id` shape | Example (fixture-safe) |
|---|---|---|
| `npi` | 10-digit string, or `NPI-FIXTURE-*` | `"0000000001"` |
| `person` | tokenized `person_id` **or** a clearly labeled fixture token | `"FIXTURE-PERSON-A"` |
| `state` | USPS-2 | `"NV"` |
| `cluster` | documented cluster id, or `FIXTURE-RING-*` | `"FIXTURE-RING-C3E"` |

`subject.id` on live tickets must point at something already in git or a public identifier. Fixtures must be obviously fake.

---

## Gap types (approver promote vocabulary)

These eight types are the Phase 1 vocabulary, listed in the table below. The approver does not invent a ninth type in a ticket; add a type to this schema first.

| `gap_type` | What the gap is | Close / promote when |
|---|---|---|
| `escalate_missing_dates` | LEAD / escalate file lacks a dated billing window (start+end month) or last-paid month | Dated exhibit lands (citeable source + program tag). |
| `package_bounce` | package builder bounced a package (strength **&lt; 70** or B1–B10). Ticket carries pillar deficits / bounce # | Fix lands; package builder rescores ≥ 70 **or** approver `decline`s with a logged reason. |
| `weak_lead` | LEAD inventory would fail package strength (scaffold, one-signal hospice, provenance hole) | Demote off escalate **or** convert to a concrete dates / graph / provenance ticket. |
| `missing_graph` | Needs a people-entity link and has none (and no explicit singleton + search log) | Sourced edge **or** singleton statement with search log. Not an external data `sos/` open. |
| `provenance_hole` | Dollars/rates/ranks without Medi-Cal vs Medicare vs CMS quality tag | Every numeric cell tagged. |
| `label_debt` | `closed/` government instrument not yet in last train set | Data desk ticket only (named approver OK). Approver ranks; does not write `.db`. |
| `stale_score` | Score block missing pipeline / sML / (hospice) GIP+ML dual / model version | Scout re-scores with live engines; no invented %. |
| `unworked_cluster` | Documented ring/cluster with no pull yet | First citeable pull logged; then re-type if needed. |

Retired Phase-1-draft names (do not use): `closure_peer_gap` → `label_debt`; `sos_state_coverage` → `missing_graph`; `leie_stale` → `stale_score` (public-record / score-block freshness).

---

## Status

Operational queue (Scout claim):

| Status | Who sets it | Meaning |
|---|---|---|
| `open` | approver (create) | Pullable. Ranker includes it in the Scout list. |
| `claimed` | Scout | One Scout owns it. Hygiene alias: `pulled`. |
| `done` | Scout + approver glance | Gap closed with a cite, or a follow-on ticket exists. Hygiene aliases: `scored` / `packaged` / `closed` (write the outcome in `reason`). |
| `blocked` | Scout or approver | Cannot pull without a named approver OK, Data desk extract, or a missing git artifact. |

Hygiene promote path: `open` → `pulled` → `scored` → `packaged`. **Decline** = dead with a one-line reason; not recycled as “almost LEAD.”

---

## Priority scoring (unblock strength ≥ 70 — not a fraud metric)

The ranker assigns an integer **ticket weight**, not a provider fraud %. It uses only ticket fields. It does not read Medi-Cal, Medicare, CMS flats, external data, or any `.db`.

Hygiene check: rank **prefers gaps that unblock package strength ≥ 70**, not raw LEAD count. `unworked_cluster` and `label_debt` sit below package-shape gaps.

### Base by `gap_type`

| `gap_type` | Base | Unblocks ≥ 70? | Why this order |
|---|---|---|---|
| `package_bounce` | 90 | yes | Named B-rule / floor miss. The build is stuck until the defect is fixed. |
| `escalate_missing_dates` | 85 | yes | Dates pillar (15). A LEAD cannot become a package without a window. |
| `weak_lead` | 80 | yes | Inventory that would fail strength; hygiene before more LEAD. |
| `provenance_hole` | 75 | yes | Provenance pillar (15); B4. |
| `missing_graph` | 70 | yes | Graph pillar (15). |
| `stale_score` | 60 | partial | Score block is required appendix; not a floor-by-itself. |
| `label_debt` | 50 | no | retrain labels. Data desk + explicit approval. Not a package-builder input. |
| `unworked_cluster` | 40 | no | First pull. Do not outrank a strength defect. |

### Modifiers

| Condition | Delta | Why |
|---|---|---|
| `pull_bound` or `evidence_hint` non-empty | +5 | Pull is bounded without external data (Gate 5). |
| `last_attempt` is null | +3 | Never pulled; do not starve fresh tickets. |
| `status == blocked` | −50 | approver unblocks; Scout does not pull. |
| claimed / pulled / scored / packaged / closed / done | not pullable (`done`/`closed` dump score 0) | Already owned or closed. |

No date-vs-“today” aging.

### Pullable rank

```
weight = base(gap_type) + hint_bonus + never_attempted_bonus + blocked_penalty
pullable = status == "open"
order = weight DESC, id ASC
rank = 1, 2, 3… in that order   # hygiene: lower rank = pull first
```

Empty pullable list → **approver writes tickets**. Scout does not query a database.

---

## Ranker validation (hygiene)

Fail any row → bounce the ranker output (`fix`); do not invent a parallel queue.

1. `gap_type` is one of the eight types above.
2. Rank prefers strength-unblocking types over `unworked_cluster` / raw LEAD count.
3. No `pull_bound` / `evidence_hint` / `pointers` cites external data.
4. No ticket treats LEAD as send permission.
5. `package_bounce` carries bounce id (B1–B10) or pillar deficits.
6. Strength floor constant is **70**.

---

## File layout

| Path | Role |
|---|---|
| `hunger/tickets/*.json` | **Live** queue. Not in this clone; the approver creates the folder with the first live ticket. |
| `hunger/tickets/README.md` | Empty-queue rule for Scout (created with the folder). |
| `hunger/fixtures/seed_tickets.json` | Synthetic examples for the ranker unit test. |

---

## What this schema is not

- Not a CRM and not a send queue (Gate 2, Gate 7).
- Not a license to open external data or edit `.db` (Gate 4, Gate 5).
- Not provider-level scoring. Pipeline / sML / GIP scores belong on the **pull output**, using live engines, after a claim.
- LEAD ≠ permission to send. Strength ≥ 70 ≠ send.
