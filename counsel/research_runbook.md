# Research runbook — public sources only (counsel)

**Owner:** clerk  
**Valve:** approver  
**Store:** [`SCHEMA.md`](SCHEMA.md) · [`crm.py`](crm.py)  
**Inbox:** drafts for packages that are already **Strength ≥ 70** (Phase 2 package builder).  
**Halt:** any prompt to “just email them,” harvest a mailing list, or open external data.

This runbook is how the clerk **proposes** a CRM row and a draft for a package sitting in `packages/inbox/human_review/` **or** for the synthetic ≥ 70 fixture that this landing binds. It is not how anyone contacts a lawyer.

---

## 0. What you are allowed to open

Public pages only:

| Source | Why it is allowed | What you copy |
|---|---|---|
| Firm / unit **public** site (About, Practice, Qui Tam, Healthcare) | Gate 2 allows research for a **draft** CRM row | Firm name, practice note, city/venue, lawyer **names already on the page**, page URL |
| State bar directory (public) | Confirms a name is a lawyer in a venue | Name + bar page URL |
| PACER / court **captions** that are public | Prior FWA work as a caption, not a rumor | Case name, court, date, URL or caption string |
| DOJ / HHS-OIG / state AG / MFCU press | Who is named as relator counsel on a **public** release | Caption + URL |
| OIG OI / MFCU public intake pages | Agency-shaped target template | Unit name + intake URL (still do-not-contact) |

You do **not** open:

- external data
- The tokenized `.db` “to find more counsel”
- Personal email dumps, LinkedIn InMail, conference badge lists
- `mailto:` harvests for a spam list
- Closed counsel portals

If the only way to fill a field is a non-public source: leave the row unwritten and open a hunger ticket (`provenance_hole` or `package_bounce` if the package itself is the gap).

---

## 1. When to propose a target

Propose a CRM row **only** when:

1. A package exists with Strength **≥ 70** and Cover triad `send | fix | decline` (from the package builder flow: `packages/inbox/human_review/`, or the Phase 2 fixture `packages/fixtures/pkg-20260904-0000000991-v1.md` used by this landing), **and**
2. You can name one public URL that justifies specialty + venue, **and**
3. You will set `do_not_contact=true` and `last_contact=null`.

LEAD inventory without a ≥ 70 package is **not** a reason to research counsel. That is still hunger (Phase 1 / Phase 2 bounce).

---

## 2. How to write the row

Copy the fixture shape in [`fixtures/firms.json`](fixtures/firms.json). Required fields are in [`SCHEMA.md`](SCHEMA.md).

Checklist:

- [ ] `firm_id` is new (`firm-…`). Fixtures stay `firm-fixture-00N`.
- [ ] `lawyers[].name` is on a public page. No personal email/phone fields.
- [ ] `source_urls` are http(s). No `mailto:`.
- [ ] `prior_fwa_work` is a public caption or the words **none asserted**.
- [ ] `status` is `research` (or `hold` / `closed`). Never `engaged` / `retained`.
- [ ] `do_not_contact` is `true`.
- [ ] `last_contact` is `null`.
- [ ] Notes do not say “I reached out” or “they are expecting this.”

Validate:

```
python -c "from counsel.crm import load_firms; load_firms('counsel/fixtures/firms.json')"
```

Live [`firms.json`](firms.json) stays **empty** on this landing. A later clerk PR may append a researched row on a `bot/` branch. That still is not contact.

---

## 3. How to bind a draft

1. Copy [`DRAFT_EMAIL_TEMPLATE.md`](DRAFT_EMAIL_TEMPLATE.md) and [`COVER_TEMPLATE.md`](COVER_TEMPLATE.md).
2. Write first person as **approver**. Fill every bracket. Keep **send | fix | decline** on the page.
3. Bind `package_id` / `package_path` to the ≥ 70 package. Do not invent dollars.
4. Bind `firm_id` to the proposed CRM row (fixture or a future live row).
5. Put JSON + markdown in `counsel/inbox/draft/`.
6. Advance with the state machine (`clerk`, `explicit_approval=false`):

```
python -m counsel.states --self-test
```

`transition("draft", "human_review", explicit_approval=False, actor="clerk", draft=…)` is the only clerk step. The clerk cannot label `send | fix | decline`. The clerk cannot write `sent`.

---

## 4. What you never do

- Send, cc, bcc, schedule, or “preview send.”
- Call the firm to “confirm they take qui tam.”
- Flip `do_not_contact` because the package is LEAD or ≥ 70.
- Treat a CRM “ready” flag as permission.
- Jump `draft` → `sent` even if someone types `explicit_approval=true` (must be labeled `send` first, then explicit approval).
- Merge to `main`.

Approver’s triad on the draft is the product. Transmission is outside this machine and still needs `explicit_approval=true`.
