# Feedstock probe gate

**Code:** `packages/feedstock_gate.py`

The package builder calls this before a referral package:

```bash
python -m packages.feedstock_gate --from-json packages/demo/feedstock/demo-0000000881-ready.json --require-referral
python -m packages.feedstock_gate --from-json packages/demo/feedstock/demo-0000000882-bounce.json --require-referral
python -m packages.feedstock_gate --from-package packages/demo/pkg-20260906-0000000881-v1.md --require-referral
```

`require_referral_ready(probe)` raises `FeedstockGateError` (B11) on tip-only.

Approver override is flag plus name: `--approver-override --named-by approver`.

No default external data path. Read-only. Not a send.

Before any referral-grade package, run an `npi_feedstock` probe for every subject NPI. `lawyer_ready = 0` or a missing row is tip-only unless that override is present. Authorized official names come from `person_entity_links` only.
