# Clone-runnable demo

Redacted feedstock JSON plus one review-class rebuild. Not the approver inbox. Not a send.

| Path | Job |
|---|---|
| [`feedstock/demo-0000000881-ready.json`](feedstock/demo-0000000881-ready.json) | Citeable probe. `lawyer_ready=1`. Month×AO. Activity = months + claims + benes. AO from `person_entity_links`. |
| [`feedstock/demo-0000000882-bounce.json`](feedstock/demo-0000000882-bounce.json) | Citeable probe. Months without AO. `lawyer_ready=0`. B11 tip-only. |
| [`pkg-20260906-0000000881-v1.md`](pkg-20260906-0000000881-v1.md) | Review-class rebuild of the ready JSON. Strength ≥ 70. Synthetic NPI. |

Subjects are fake NPIs (`0000000881`, `0000000882`). Dollar and count cells are labeled fixture synthetic. No external data. No PHI. No live `.db`.

Do not copy these files into `packages/inbox/human_review/`. Live inbox stays empty.

Gate: `python -m packages.feedstock_gate --from-json`. Loop: `python -m packages.package_builder` ([`../PACKAGE_BUILDER.md`](../PACKAGE_BUILDER.md)). Job card: [`tickets/SYN-0881.json`](tickets/SYN-0881.json).
