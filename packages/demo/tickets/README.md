# Demo package builder tickets (Phase 3)

Hunger-shaped **package builder job cards** for the one-command loop. They are **not** the live Scout queue (`hunger/tickets/`).

| Ticket | Subject | What the loop does |
|---|---|---|
| [SYN-0881.json](SYN-0881.json) | synthetic NPI `0000000881` | Probe the ready JSON → score the review-class rebuild → land a copy in the package builder workspace `human_review/` if Strength ≥ 70 |

Pull:

```
python -m packages.package_builder --pull packages/demo/tickets
```

The bounce path is the other demo JSON, not a pre-seeded ticket:

```
python -m packages.package_builder --from-json packages/demo/feedstock/demo-0000000882-bounce.json
```

That writes a `package_bounce` ticket (B11) under `packages/builder_out/hunger/`. It does **not** write `hunger/tickets/`.

