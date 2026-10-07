# Retrain (Phase 3 scaffold + Phase 4 bot attempt)

**Not a promote.** `keep_incumbent=true`. `apply=false`. Live `registry.json` is empty.

Fail-closed ML retrain scaffold. `python -m retrain.attempt` is a **bot-documented fail-closed demo attempt**, not an approver-named live train, not a registry promote. Model eval trend stays **UNKNOWN**. Nobody auto-applies.

| File | Job |
|---|---|
| [POLICY.md](POLICY.md) | `CLOSURE_DELTA_N=10`, calendar floor, freeze required, beat-or-keep-old |
| [trigger.py](trigger.py) | Offline: fixture counts → `should_retrain` + reason. No `.db`. |
| [eval_gate.py](eval_gate.py) | Offline: `new_score` vs `old_score`. Fail-closed. No `--apply`. |
| [attempt.py](attempt.py) | Bot Phase 4 fail-closed demo attempt: freeze builder land/bounce labels, train candidate, run the gate. **Not a promote.** |
| [registry.schema.json](registry.schema.json) | `version`, `train_date`, `eval_score`, `closure_count_at_train`, `status` |
| [registry.json](registry.json) | Live registry — **empty**. Phase 4 miss did not promote. |
| Attempt id | Documented bot miss (`attempt-2026-09-06-phase4`). Not a promote. The attempt file is not in this clone. |
| [freezes/](freezes/) | `freeze-2026-09-06-phase4` membership, written before train. |
| [labels/](labels/) | Phase 3 builder land/bounce labels used by the bot Phase 4 attempt. |
| [RUNBOOK.md](RUNBOOK.md) | Data desk steps after explicit approval. Still no auto apply. |
| [fixtures/](fixtures/) | Synthetic counts + eval rows. Not a live attempt. |

```
python -m retrain.trigger --self-test
python -m retrain.eval_gate --self-test
python -m retrain.attempt --self-test
```

**Phase 4 bot attempt:** fail-closed demo **miss**. `keep_incumbent=true`. Empty registry preserved. No `.db`. No auto-apply. No lawyer contact. Not an approver-named live train.

**Still not this landing:** production XGBoost / external data / tokenized-DB feature writes, auto-apply, lawyer contact.
