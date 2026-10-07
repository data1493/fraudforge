# Retrain policy (Phase 3 scaffold + Phase 4 bot attempt)

**Phase:** 4 (bot fail-closed demo attempt) on the Phase 3 scaffold  
**Owner (standing rule):** **Data desk** only, after a **named approver OK**, for a *real* train or promote. This Phase 4 record is **not** that act.  
**Store:** `retrain/`  
**Trigger:** [`trigger.py`](trigger.py) — offline counts in, `should_retrain` out. No `.db`.  
**Eval gate:** [`eval_gate.py`](eval_gate.py) — new score must **beat** old or **KEEP OLD**.  
**Bot attempt:** [`attempt.py`](attempt.py) — freeze builder land/bounce labels, train candidate, run the gate. `apply` is never a bot default. **Not a promote.**  
**Runbook:** [`RUNBOOK.md`](RUNBOOK.md)

The Phase 3 landing is the fail-closed **scaffold**. It decides whether a retrain *may be attempted* and whether a candidate *may be held for approver*. Phase 4 is a **bot-documented fail-closed demo attempt** under that scaffold: freeze `freeze-2026-09-06-phase4`, train a stdlib builder-label candidate, miss because no promoted `old_score` exists, **keep the empty live registry**. It is **not** an approver-named live train and **not** a promote.

---

## Named constants (do not silently retune to force a train)

| Constant | Value | Where | Why this number |
|---|---|---|---|
| **`CLOSURE_DELTA_N`** | **10** | `trigger.py` | Conservative starting integer. Plan: *N is an approver-named integer when retrain starts; do not silently pick N to force a train.* **10** is the named conservative floor for this landing. Approver may rename it in this file + the constant together. |
| **`CALENDAR_FLOOR_DAYS`** | **28** | `trigger.py` | Monthly cron floor (1st-of-month). LEIE quarterly refresh is an *additional* operator cadence, not a second silent N. |
| **`EVAL_FLOOR`** | **0.80** | `eval_gate.py` | Cross-validation AUC minimum. Implementation detail. Does **not** replace explicit approval. |

Changing N, the calendar floor, or the eval floor to make a train fire is a gate break unless approver names the new integer in this file.

---

## Trigger (either)

A retrain **may be considered** when **either**:

1. **`+N` confirmed closed NPIs** since the last *promoted* train (`closure_count_now - closure_count_at_train >= CLOSURE_DELTA_N`), **or**
2. **Calendar floor** (`as_of - train_date >= CALENDAR_FLOOR_DAYS`). Missing `train_date` does **not** fire the calendar (that would silently force a first train).

`should_retrain` is that boolean. It is **not** permission to train and **not** permission to apply.

### Confirmed closed (what counts)

A count increment is a **unique NPI** whose investigation file is in `retrain/fixtures/closures/` **and** cites a government instrument (DOJ / HHS-OIG / state AG / MFCU). A file in that directory is the declaration.

Do **not** count:

- LEAD / `escalate/` inventory
- News-only MONITOR
- ML-score “looks closed”
- Duplicate files for the same NPI
- Labels invented to juice a delta

`trigger.py` does not open a database. Data desk (or a fixture) passes the integer in. Scout does not run retrain.

---

## Frozen eval set — required before any train

Procedure:

1. Freeze an eval set **before** adding the new labels to train.
2. Record the **freeze id** on the attempt before any train command.
3. Train candidate (Data desk + explicit approval — **not this landing**).
4. Score the **frozen** eval (not the rows just added).
5. Run `eval_gate.py`.

If `freeze_id` is missing or empty: `can_start` is **false** even when `should_retrain` is true. No freeze → no train. Fail-closed.

external data paths are not a freeze id. Halt (Gate 5).

---

## Eval gate — beat old or KEEP OLD

| Result | When | Registry pointer | Next |
|---|---|---|---|
| **fail** | `new_score` is missing, not strictly **>** `old_score`, or `< EVAL_FLOOR` | **Keep incumbent** | Highlight the miss. Open a `stale_score` hunger ticket for “why.” |
| **hold** | `new_score > old_score` **and** `new_score >= EVAL_FLOOR` **and** freeze id present | **Keep incumbent** until approver names promote | Data desk **stops**. Approver names **promote** or **discard**. |
| **apply** | Never from this module | — | There is no `--apply`. Weights are not a side effect of a green CLI. |

Tie (`new == old`) is a **fail**. “Beat” is strict.

`keep_incumbent` is **true** on both fail and hold. Promotion is a Data desk act + named approver OK, not a return value from `eval_gate.py`. Existing `scripts/monthly_retrain.py` going green is **not** a promote ( §4).

---

## Registry

Schema: [`registry.schema.json`](registry.schema.json).

| Field | Meaning |
|---|---|
| `version` | Model id (fixture-safe on this landing) |
| `train_date` | ISO date of the train that produced this row |
| `eval_score` | Frozen-eval score (AUC). Null only for an empty/unscored stub |
| `closure_count_at_train` | Confirmed closed NPI count **at that train** |
| `status` | `incumbent` \| `candidate` \| `hold` \| `failed` \| `discarded` |

Live [`registry.json`](registry.json) stays **empty** (`models: []`). No promoted train is claimed on this branch. The Phase 4 miss is recorded on the attempt result, not as an incumbent row. Fixture rows live under [`fixtures/`](fixtures/).

---

## Who may do what

| Act | Who | explicit approval? |
|---|---|---|
| Run `trigger.py` / `eval_gate.py` on **fixtures** | Anyone on a `bot/` branch | No (offline scaffold) |
| Count confirmed closed for a **live** attempt | Data desk | Yes (attempt OK, not apply OK) |
| Freeze eval + train candidate | Data desk | Yes |
| Promote / apply weights / repoint registry | Data desk | **Separate** explicit approval after a **hold** |
| Edit `*.db` | Data desk | Yes + highlight. **Not this landing.** |
| Scout “just running retrain” | Nobody | Halt |
| Auto-apply because CI is green | Nobody | Halt |

automation cannot name-ok a promote.

---

## Highlight (every attempt)

Even a fixture-only or docs-only landing writes :

- what was attempted (trigger reason / eval decision)
- freeze id (or “no freeze → did not start”)
- which DB (none, on this scaffold)
- incumbent preserved (yes)
- apply (no)

Silence never means “maybe we migrated.”

---

## Bot Phase 4 attempt

**Not a promote.** `keep_incumbent=true`. Not an approver-named live train (no invented explicit approval quote).

| Field | Value |
|---|---|
| Attempt id | `attempt-2026-09-06-phase4` |
| Freeze id | `freeze-2026-09-06-phase4` |
| Trigger | `closure_delta` +21 (N=10). Calendar did not fire. |
| Candidate | `phase4-builder-label-v0` (stdlib ranker, not XGBoost) |
| Eval | `old_score` missing → **fail**. Operator freeze score stays on the attempt JSON only. **Not a product tile.** Model eval trend = **UNKNOWN**. |
| Incumbent | Empty live registry **preserved** (`keep_incumbent=true`) |
| Apply | **false** |
| Highlight | Recorded on the attempt result. No separate highlight file ships in this clone. |

That miss is the Phase 4 exit. A later explicit approval promote is a different act.

## Explicitly not this policy

- Training a real XGBoost / GraphSAGE / Isolation Forest run
- Connecting to external data
- Inserting labels by hand SQL
- Auto-applying weights
- Lawyer contact / send
- Merge to `main`
- Treating the builder-label candidate AUC as a live investor trend
