# Retrain fixtures (not a live attempt)

Synthetic counts and scores for `trigger.py` / `eval_gate.py` tests. Subjects and versions use `fixture-*` ids. Reasons say `FIXTURE ONLY`.

| File | What it shows |
|---|---|
| `registry.json` | One incumbent row (`fixture-v0`, eval 0.81, closure_count 15) |
| `counts_below_n.json` | Delta 5, 10 days — `should_retrain` false |
| `counts_at_n.json` | Delta 10, freeze present — closed trigger, `can_start` true |
| `counts_calendar.json` | Delta 2, 28 days — calendar floor, `can_start` true |
| `counts_no_freeze.json` | Delta 10, empty freeze — `should_retrain` true, `can_start` false |
| `eval_miss.json` | 0.80 vs 0.81 — **fail**, keep incumbent (documented fixture attempt) |
| `eval_beat.json` | 0.83 vs 0.81 — **hold**, still no apply |
| `eval_tie.json` | 0.81 vs 0.81 — **fail** (beat is strict) |
| `eval_below_floor.json` | 0.79 vs 0.70 — beats old but `< 0.80` — **fail** |

Do not copy these into live `retrain/registry.json` as a claimed promote.
