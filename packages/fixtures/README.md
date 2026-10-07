# Package builder fixtures (not the approver inbox)

These two markdown files are **synthetic / redacted**. Subjects are fake NPIs (`0000000991`, `0000000992`). Dollar and count cells are labeled **FIXTURE SYNTHETIC**. They are not Medi-Cal extracts, not Medicare ranks, and not CMS quality rows.

| File | Role |
|---|---|
| [`pkg-20260904-0000000991-v1.md`](pkg-20260904-0000000991-v1.md) | Completes sections 1–10. Must score **≥ 70**. Inbox-eligible shape only. |
| [`pkg-20260904-0000000992-v1.md`](pkg-20260904-0000000992-v1.md) | Same stencil with **scaffold leakage** (`XX.X%`, brace-brace stubs). Must fail No scaffold and bounce **B3**. |

Scout and the clerk do **not** move these into `packages/inbox/human_review/`. Live inbox starts empty.

Unit tests: `tests/test_package_strength.py` and `python -m packages.strength --self-test`.
