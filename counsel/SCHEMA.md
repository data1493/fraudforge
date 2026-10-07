# Counsel CRM schema (Phase 4)

**Owner:** clerk (rows) · approver (valve)
**Store:** [`counsel/`](.)
**Gates:**  §2, §3, §7
**Machine:** [`states.py`](states.py) — explicit approval `sent` requires `explicit_approval=true`

This is a **research + draft** store. It is not a contact list, not a retainer book, and not an outbox.

---

## Firm row

JSON object. Live file: [`firms.json`](firms.json) (`firms: []` on this landing). Synthetic rows: [`fixtures/firms.json`](fixtures/firms.json). Validator: [`crm.py`](crm.py).

| Field | Type | Required | Rule |
|---|---|---|---|
| `firm_id` | string | yes | `firm-` + slug. Fixtures use `firm-fixture-00N`. |
| `firm` | string | yes | Display name. Fixtures are **anonymized / synthetic**. |
| `lawyers` | array of objects | yes | Each: `name` (anonymized ok), optional `role`, optional `public_bio_url`. No personal email. |
| `specialty` | string | yes | Public practice note (qui tam / MFCU / OIG OI / FCA). Not an engagement. |
| `venue` | string | yes | Court or unit geography from a **public** page. |
| `prior_fwa_work` | string | yes | Public captions only. Do not invent a matter. “none asserted” is valid. |
| `source_urls` | array of strings | yes | Public http(s) pages that justify the row. `example.test` is the fixture host. No `mailto:`. |
| `last_contact` | `null` or ISO-8601 | yes | **Must be `null`** until approver records an actual send in the changelog. |
| `status` | string | yes | `research \| hold \| closed` only. Never `engaged`, `retained`, `contacted`, `sent`. |
| `do_not_contact` | bool | yes | **`true` by default.** LEAD / CRM “ready” / Strength ≥ 70 does **not** flip this. |
| `practice_note` | string | no | One-line public-page summary. |
| `notes` | string | no | clerk hygiene. Must not claim a send. |

`do_not_contact=false` is **not** a clerk field. This landing’s validator rejects any row that is not `true`. Only a later approver-named change to this schema may allow a flip, and that still is not a send.

---

## Draft row

JSON object next to the markdown body in [`inbox/`](inbox/).

| Field | Type | Required | Rule |
|---|---|---|---|
| `draft_id` | string | yes | `draft-YYYYMMDD-<npi-or-ring>-vN` |
| `package_id` | string | yes | Must match a Strength-scored package (`pkg-…`) |
| `package_path` | string | yes | Repo path. Inbox entry requires Strength ≥ 70. |
| `firm_id` | string | yes | CRM row. Must exist and stay `do_not_contact=true`. |
| `kind` | string | yes | `referral` or `cover` |
| `state` | string | yes | See states below |
| `triad` | string | yes | Exactly `send \| fix \| decline` |
| `do_not_contact` | bool | yes | Must be `true` |
| `classification` | string | yes | `DRAFT — APPROVER REVIEW` until approver names otherwise |
| `subject` | string | no | Draft subject line (never a sent header) |
| `body_path` | string | yes | Markdown filled from the templates |
| `created_at` / `updated_at` | ISO-8601 | yes | Stamp when the draft row is written or edited |

---

## States (explicit approval)

```
draft → human_review → { send | fix | decline }
send  → sent     ONLY if explicit_approval=true on that call
fix   → draft    clerk re-enters
decline is terminal
```

| State | Who | Meaning |
|---|---|---|
| `draft` | clerk | Body exists. Not in approver’s pile yet. |
| `human_review` | clerk | Bound to a ≥ 70 package. Triad showing. Still not a send. |
| `send` | **approver only** | Triad label: approver *may* transmit later. **Not transmitted.** |
| `fix` | **approver only** | Bounce. Named defect. Re-enter draft. |
| `decline` | **approver only** | Dead. Logged as a training signal. Not LEAD. |
| `sent` | **approver + explicit approval** | Transmission record. Requires `explicit_approval=true` in [`transition()`](states.py). |

**Hard rule (explicit approval-style):** `sent` is unreachable unless `explicit_approval=true` is passed to `transition()`. Actor name `"approver"` is **not** a substitute. Silence is not a substitute. `AUTO_SEND` is `false` and must stay false.

`send` ≠ `sent`. Labeling `send` does not transmit. There is no SMTP, no counsel portal, no schedule-send in this tree.

---

## Training signal

Approver’s `send | fix | decline` is a **label**. The clerk appends one JSONL object via [`labels.py`](labels.py). Fixture log: [`fixtures/labels.jsonl`](fixtures/labels.jsonl).

| Field | Rule |
|---|---|
| `kind` | `approver_triad` |
| `label` | `send` or `fix` or `decline` |
| `outbound` | always `false` in this module |
| `training_signal` | `true` |

A `send` label in the log is **not** a transmission record. `sent` is a different state and still needs `explicit_approval=true`.

---

## Forbidden

- Real lawyer spam lists
- `mailto:` harvest
- Implied retainer / engagement / “we have counsel”
- Auto-send, SMTP, portal upload
- Flipping `do_not_contact` because a package is LEAD or ≥ 70
- Writing `inbox/sent/` from a bot
- external data / PHI / `.db` reads
