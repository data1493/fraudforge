# PACKAGE TEMPLATE — not a package. Do not copy this file into `human_review`.

**Status:** clerk template. The ten required sections are below, **in order**.
**Classification until the clerk fills a real file:** not `DRAFT — APPROVER REVIEW` yet — this file is the stencil.
**Strength floor:** ≥ 70 / 100. Empty sections fail **No scaffold (20)**.
**Do not write:** percent stubs with X-dot-X, brace-brace placeholders, square-bracket amount stubs, the tokens TODO or TBD, lorem, or Pending drill-down.

The clerk (with the package builder tool) copies this stencil to `packages/inbox/draft_package/pkg-YYYYMMDD-<npi-or-ring>-vN.md`, fills every section from **citeable** artifacts, then runs `python -m packages.strength <file>`. Score ≥ 70 and zero bounce rules → `human_review`. Else `bounce_to_hunger`.

Triad on every draft (never implicit send): **`send | fix | decline`**.

---

## 1. Cover

The clerk fills: title; package date (`YYYY-MM-DD`); package ID `pkg-YYYYMMDD-<npi-or-ring>-vN`; classification `DRAFT — APPROVER REVIEW`; program tags that will appear in the body (Medi-Cal / Medicare Part A / CMS quality); triad `send | fix | decline` as the clerk’s recommendation display (default is never implicit send); Strength v1 table (Evidence / Dates / Graph / No scaffold / Provenance / Asks / Total) pasted from the scorer.

| Field | clerk writes |
|---|---|
| Title | Legal name + pattern in one line |
| Date | Package date, ISO |
| Package ID | `pkg-` + date + subject + `-vN` |
| Classification | `DRAFT — APPROVER REVIEW` until approver names otherwise |
| Program tags | Only programs that appear below |
| Triad | `send \| fix \| decline` |
| Strength table | Integer pillar points, no extra credit |
| Feedstock probe | `lawyer_ready=1` (or approver named override). Run `python -m packages.feedstock_gate --require-referral` first. AO from `person_entity_links` only. |

---

## 2. One-paragraph theory

The clerk writes one cold-read paragraph: pattern name (GIP billing pattern, nominee AO, dual-entity rate split) + why this is a **coordinated network or a single billing entity**, not a messy bookkeeper. No novel. No adjective pile. No invented dollars.

---

## 3. Subject roster

Table of entities and people with **public IDs only**:

| NPI / public ID | Legal name | Taxonomy | State | SOS entity # | Role | person_id | Inventory status |
|---|---|---|---|---|---|---|---|
| clerk fills | clerk fills | clerk fills | clerk fills | if used | billing provider / AO / agent / incorporator / alleged controller | tokenized graph id if already in git — not a new external data dump | escalate / closed / monitor as **inventory**, not send permission |

---

## 4. Dated billing exhibit

The clerk fills:

- Time window with **start and end months** (`YYYY-MM` and `YYYY-MM`).
- Code-level pattern (0650 → 0659, T1019, …) with **counts and dollars**.
- Pure-GIP months / live-discharge / days-per-bene **only** when the dated exhibit states that claim.
- Every numeric cell: **source file or table + program + extract date**.

Do not invent unique benes, days, or officers that are not in git.

---

## 5. Graph / control

The clerk fills:

- How subjects connect: address/suite, AO, agent, phone cluster, PECOS enrollment, SOS officer.
- What is **proven** vs **inferred**.
- Negative statement: what this graph does **not** prove (no “therefore they intended”).
- At least one sourced people/entity link **or** an explicit singleton statement with a search log.

No “connected somehow.” No unnamed network.

---

## 6. Public-record / enforcement audit

The clerk fills LEIE, DOJ, state AG, MFCU, CMS revocation, news — **with dates and URLs or captions**. Explicit “none found” plus the search date is valid and scores. Silence is scaffold. If inventory status is `closed/`, cite the government instrument. Do not invent charges.

---

## 7. Provenance banner

Paste this one-liner:

> Fixture data only.

Then list the fixture path and date. State that **external data is not attached** and **SHAP internals are not attached**.

---

## 8. Asks

Numbered asks a lawyer could act on **if approver sends**. Bounded. Not contact.

1. The clerk writes one bounded ask (confirm a named public instrument; request a dated records window that approver would transmit; compare roster to an existing matter with a sourced non-overlap statement).

Asks are **not**: “please call the defendant,” “we have users,” “wire the engagement,” “please advise” only.

Cover triad stays visible: **`send | fix | decline`**.

---

## 9. What we are not claiming

Required. The clerk keeps this block (edit only to add a case-specific negative, never to delete a row):

- No revenue, no book of business, no “first sale.”
- No beneficiary names.
- No medical-necessity conclusion unless a public instrument already says it.
- LEAD / ML % is **not** a legal finding.
- Strength ≥ 70 is fit for approver’s inbox, not a send (Gate 7).

---

## 10. Appendix

- Score block: pipeline, sML version, GIP tier if hospice, graph overlay if used. **No SHAP internals.** Model id is a fixture label only.
- Method pointers: the feedstock file cited in the exhibit.
- Bounce log if this is a `fix` revision (B-id + pillar deficits).
