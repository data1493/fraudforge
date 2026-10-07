# Data desk runbook — Fail-closed retrain (retrain)

**Owner:** Data desk  
**Valve:** approver explicit approval (attempt ≠ apply)  
**Policy:** [`POLICY.md`](POLICY.md)  
**Offline CLIs:** `python -m retrain.trigger` · `python -m retrain.eval_gate`

This runbook is what Data desk does **after approver names OK to attempt**. It is not a license to apply weights, open external data, edit a `.db`, or send anything.

This Phase 3 landing is **scaffold + fixtures**. Phase 4 is a **bot-documented fail-closed demo attempt**: freeze builder land/bounce labels, train a stdlib candidate, miss-close because no promoted incumbent exists. **Not a promote.** `keep_incumbent=true`. **Still no apply.** It is not an approver-named live train. Production XGBoost / tokenized-DB train remains a later explicit approval Data desk act, not a bot default.

---

## 0. explicit approval first

Approver names **two** different acts. Do not collapse them.

| OK | Allows | Does not allow |
|---|---|---|
| **Attempt OK** | Count closed, freeze eval, train a **candidate**, run the eval gate | Promote, edit `.db`, apply weights |
| **Apply OK** | After a **hold**, Data desk repoints the incumbent (existing model-manager path) + highlight | Auto-apply from a green `eval_gate` |

No explicit approval → stop. automation cannot proxy this.

---

## 1. Count confirmed closed (no `.db`)

From git, not from SQLite/DuckDB/external data:

1. List unique NPIs under `retrain/fixtures/closures/` that cite a government instrument.
2. That integer is `closure_count_now`.
3. Read `closure_count_at_train` from the last **incumbent** registry row (live `retrain/registry.json` or, until a live row exists, the last promoted train Data desk already recorded). Do not invent it from `ml_features`.
4. Write a **counts JSON** (same shape as [`fixtures/counts_at_n.json`](fixtures/counts_at_n.json)).

```
python -m retrain.trigger path/to/counts.json
```

- `should_retrain` false → stop. No hunger ticket required. Highlight “trigger did not fire.”
- `should_retrain` true and `can_start` false → freeze is missing. **Do not train.** Write the freeze first (step 2).
- `can_start` true → continue.

`--self-test` is fixtures only. It is not an attempt.

---

## 2. Freeze the eval set **before** new labels enter train

1. Snapshot the holdout / frozen-eval membership **before** the new closed NPIs are added to the training set.
2. Assign a freeze id (`freeze-YYYY-MM-DD-<short>`). Not an external data path.
3. Record that id on the attempt **before** any train command.
4. Re-run the trigger with `freeze_id` set. `can_start` must be true.

No freeze id in the highlight → the attempt did not start.

---

## 3. Train candidate

Phase 4 bot path (stdlib; no `.db`; **not a promote**):

```
python -m retrain.attempt
```

That command harvests Phase 3 builder land/bounce labels, freezes `freeze-2026-09-06-phase4`, fits `phase4-builder-label-v0`, and runs the eval gate. It does **not** write `retrain/registry.json`. There is no `--apply`.

Existing operator path (Data desk + **separate** attempt OK; still not apply):

- Monthly / List of Excluded Individuals/Entities (LEIE) cadence: 
- `scripts/monthly_retrain.py` / per-type `--retrain`

Those scripts write models and can touch the tokenized DB. Phase 4 did **not** run them.

People-graph ingest for new defendants is **not** this landing.

---

## 4. Score frozen eval + run the gate

Pass the incumbent score and the candidate’s **frozen-eval** score (not training-set AUC):

```
python -m retrain.eval_gate path/to/eval.json
```

| `decision` | Data desk does |
|---|---|
| **fail** | Keep the old registry pointer. Highlight the miss (incumbent version + both scores + freeze id). Emit a `stale_score` hunger ticket (`--hunger-ticket SYN-NNNN`) and leave it for approver. Do not apply. |
| **hold** | **Stop.** Do not apply. Highlight “candidate beat incumbent; waiting approver promote \| discard.” |

```
python -m retrain.eval_gate path/to/eval.json --hunger-ticket SYN-NNNN
```

There is no `--apply`. A hold is not a promote.

---

## 5. Approver names promote or discard

On **hold** only:

- **promote** — Data desk (apply OK) updates the incumbent pointer via the existing model-manager / `data/models/model_registry.json` path **and** appends a `retrain/registry.json` row (`status: incumbent`). Highlight what changed, why, which DB (models, not claim rows unless ingest was separately OK’d), and rollback (old version + hash).
- **discard** — row `status: discarded`. Incumbent unchanged. Highlight.

On **fail**, there is nothing to promote. Incumbent stays.

---

## 6. Never

- Scout running retrain because a hunger ticket exists
- Editing `.db` to insert labels by hand
- Opening external data to “check the tokenized db”
- Treating `scripts/monthly_retrain.py` green as promote
- Applying because `new_score > old_score` without named apply OK
- Lawyer contact, send, or merge to `main`

---

## Fixture walkthrough (this landing — not a live attempt)

Documented fail-closed **miss** with incumbent preserved:

```
python -m retrain.eval_gate retrain/fixtures/eval_miss.json
```

`decision=fail`, `keep_incumbent=true`, `apply=false`. Scores are synthetic. No weights moved.

Documented **hold** (still no apply):

```
python -m retrain.eval_gate retrain/fixtures/eval_beat.json
```

---

## Bot walkthrough (Phase 4 — fail-closed demo miss; not a promote)

```
python -m retrain.attempt
```

`decision=fail` because no promoted `old_score` exists. `keep_incumbent=true`. `apply=false`. Live `retrain/registry.json` stays `models: []`. Freeze id `freeze-2026-09-06-phase4` is under `retrain/freezes/`. The attempt writes `stale_score` ticket `SYN-0400` next to its own output, not into live `hunger/tickets/`. Operator freeze score is not a product tile. Model eval trend stays **UNKNOWN**.
