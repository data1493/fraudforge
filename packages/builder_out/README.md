# Package builder workspace

Runtime output of `python -m packages.package_builder`. Not the live inbox. Not a send.

| Path | Meaning |
|---|---|
| `human_review/` | Strength ≥ 70 drafts written by the package builder |
| `hunger/` | `package_bounce` tickets written by the package builder |
| `packages/inbox/human_review/` | Live inbox. Starts empty. The builder does not write here. |
| `packages/inbox/sent/` | The builder never writes this directory. |

Generated `*.md` and bounce `*.json` files are gitignored. Re-run the command to recreate them.
