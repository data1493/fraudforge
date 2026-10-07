# One-command package builder loop

**Command:** `python -m packages.package_builder`  
One command: pull a ranked hunger ticket or demo JSON, probe feedstock, score Strength, then bounce or land in `packages/builder_out/human_review/`. That directory is not the live inbox `packages/inbox/human_review/`.

Still no send. Still no external data. Still no `.db`. Floor ≥ 70. The loop imports the modules in this repository.

## One command

```bash
python -m packages.package_builder
```

Expected: exit 0. Outcome landed. A copy of the review-class rebuild appears under `packages/builder_out/human_review/`. Live `packages/inbox/human_review/` stays empty. `packages/inbox/sent/` stays empty.

Bounce path:

```bash
python -m packages.package_builder --from-json packages/demo/feedstock/demo-0000000882-bounce.json
```

Expected: exit 2. Outcome bounced. Bounce B11. A `package_bounce` ticket under `packages/builder_out/hunger/`. The package builder does not write `hunger/tickets/`.

Hunger-ticket pull (demo job card):

```bash
python -m packages.package_builder --pull packages/demo/tickets
```

## What it will not do

- Write `packages/inbox/sent/`.
- Open external data, pass `--db`, or invent an authorized official from `nppes_active`.
- Auto-write the live hunger queue.
- Contact lawyers.

Landed copies keep human dates and spell List of Excluded Individuals/Entities (LEIE) once.
