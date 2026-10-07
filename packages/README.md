# Package builder

Counsel-oriented packages scored with Strength v1. The clerk builds with the package builder tool. The approver is the valve. Nobody sends.

| File | Job |
|---|---|
| [TEMPLATE.md](TEMPLATE.md) | Ten required sections, in order. Not a package. |
| [strength.py](strength.py) | Offline checklist scorer (`python -m packages.strength`). Floor **≥ 70**. |
| [CLERK_RUNBOOK.md](CLERK_RUNBOOK.md) | How the clerk builds with the package builder, and how a bounce opens a `package_bounce` ticket |
| [BOUNCE.md](BOUNCE.md) | B1–B11 bounce rules |
| [FEEDSTOCK_GATE.md](FEEDSTOCK_GATE.md) | Probe before referral; tip-only if `!lawyer_ready` |
| [feedstock_gate.py](feedstock_gate.py) | `python -m packages.feedstock_gate --require-referral` |
| [inbox/](inbox/) | State dirs. Live `human_review/` starts empty. |
| [fixtures/](fixtures/) | One pass (≥ 70) and one scaffold fail. Not the inbox. |
| [package_builder.py](package_builder.py) | One-command loop (`python -m packages.package_builder`) |
| [PACKAGE_BUILDER.md](PACKAGE_BUILDER.md) | Loop runbook |
| [builder_out/](builder_out/) | Runtime workspace. Not the live inbox. |
| [demo/](demo/) | Redacted JSON and one review-class rebuild |

Retrain lives in [`retrain/`](../retrain/README.md). Counsel lives in [`counsel/`](../counsel/README.md). The app in [`ui/`](../ui/README.md) imports this package builder. It does not reimplement the loop.

Lawyer contact, live-engine scores, and a theme render are out of scope. A pretty render adds 0 points. No counsel send.
