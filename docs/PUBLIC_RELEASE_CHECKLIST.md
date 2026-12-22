# Public release checklist

Local check of the GraphSAGE public tree before any visibility change. Repository visibility stays unchanged until the owner changes it. This checklist does not flip it.

This tree keeps the optional GPU kit in `gnn/gpu/` and the H200 notes in `gnn/H200_NOTES.md`. Those files are present. They are not part of the CPU demo, pytest, or CI.

## Gates

| Item | Result | Evidence |
| --- | --- | --- |
| `python scripts/leak_check.py` | Pass | `leak_check: ok`. Private terms were not loaded (`FF_PRIVATE_TERMS_FILE` and `FF_PRIVATE_TERMS` unset), so this is the generic scan only. |
| `python scripts/commit_emails.py` | Pass | Local commits on this branch use the owner noreply identity. |
| `pytest tests/test_leak_check.py` | Pass | Included in the full pytest run. |
| `pytest tests/test_public_prose.py` | Pass | Included in the full pytest run. |
| `pytest tests/test_commit_emails.py` | Pass | Included in the full pytest run. |
| `pytest tests/test_markdown_links.py` | Pass | Included in the full pytest run. |
| `pytest tests/test_spectacle_v6_regressions.py::test_b_readme_media_exist_and_are_small` | Pass | Locks the GraphSAGE wording in the README backstory. |
| `node --check ui/static/app.js` | Pass | The browser script parses. |
| Working-tree scan | Pass | Same generic rules as `leak_check.py`, plus `icloud`, personal names, personal home-directory and mounted-volume paths, and the phrase `53 minutes`. No hits. |
| History scan | Pass | No real 10-digit NPIs, no personal names, no `icloud`, no personal home-directory or mounted-volume paths, no unexpected IP addresses, no cloud project ids, no tokens or keys. |
| README GraphSAGE runtime | Pass | Backstory says the national run took about 2h50m on one H200. It does not say 53 minutes. |
| README GraphSAGE role | Pass | Tested and cut at overlay weight 0.00. The sentence says it is not a working detector. |
| Accusation language | Pass | README calls outputs leads for review, not findings. The synthetic draft is stamped `SYNTHETIC DATA - NOT AN ACCUSATION`. |
| Optional GPU files | Pass | `gnn/gpu/` and `gnn/H200_NOTES.md` are present and indexed from the READMEs. |

The bundled leak, prose, commit-email, link, and spectacle tests are run with the full pytest suite.

## History note

`main` is the public shell commit `5c19de41cbc8` (`FraudForge public shell v0 — spectacle README`). This integration branch adds the scrubbed GraphSAGE reference, the synthetic CPU demo and stamped draft, the optional GPU kit, and the H200 notes. Authors on the integration commits use the owner noreply identity. Blobs outside text are only `docs/images/hero-home.png` and `docs/images/demo.gif`, which `leak_check.py` already allowlists and checks.

## Open decisions

| Decision | Why it is still open |
| --- | --- |
| Flip `data1493/fraudforge` to public | Visibility stays as it is until the owner changes it. This branch was not pushed. |
| Run `leak_check.py` with the private term list | This pass did not have `FF_PRIVATE_TERMS_FILE` or `FF_PRIVATE_TERMS`. The generic scan passed. A named-term pass is still the owner's call before the flip. |
| Whether to push this integration branch | The replication prompt, the GraphSAGE reference, the GPU kit, the H200 notes, and this checklist stay local until a push is authorized. |
| Headless browser smoke | `python scripts/ui_smoke.py` was not run. It needs Playwright and is not a leak gate. |
