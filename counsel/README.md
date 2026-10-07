# Counsel CRM (Phase 4)

Draft-only outbound inbox. The clerk (the preparer role, see the [glossary](../README.md#glossary)) researches **public** pages and prepares a draft. Approver is the valve. Nobody sends.

| File | Job |
|---|---|
| [SCHEMA.md](SCHEMA.md) | Firm + draft fields; explicit approval `sent` rule |
| [schema.json](schema.json) | JSON Schema for a firm row (`do_not_contact: true`) |
| [crm.py](crm.py) | Offline firm validator. No SMTP. No `.db`. |
| [states.py](states.py) | explicit approval state machine (`python -m counsel.states --self-test`) |
| [labels.py](labels.py) | `send \| fix \| decline` → training-signal JSONL (`outbound: false`) |
| [DRAFT_EMAIL_TEMPLATE.md](DRAFT_EMAIL_TEMPLATE.md) | approver first-person referral draft |
| [COVER_TEMPLATE.md](COVER_TEMPLATE.md) | approver first-person package cover |
| [research_runbook.md](research_runbook.md) | Public-sources only; how to propose a target |
| [firms.json](firms.json) | Live CRM — **empty**. No implied book of counsel. |
| [inbox/](inbox/) | Draft states. Example referral waits in `human_review/`. `sent/` empty. |
| [fixtures/](fixtures/) | 3 synthetic anonymized firms + labels JSONL. Not a spam list. |

```
python -m counsel.states --self-test
```

**Hard rule:** `transition(..., explicit_approval=True)` is the only path to `sent`. Actor `"approver"` is not a substitute. `AUTO_SEND` is false.

**Not in Phase 4:** lawyer contact, real email, SMTP, counsel portal, `.db` edits, external data, flipping `do_not_contact`, a live counsel book. No send automation.
