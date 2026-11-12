# Public release checklist

Local check of `release/gnn-replication` on 2026-11-12, before any visibility change. Jordan flips the GitHub repository to public. This checklist does not.

## Gates

| Item | Result | Evidence |
| --- | --- | --- |
| `python scripts/leak_check.py` | Pass | `leak_check: ok`. Private terms were not loaded (`FF_PRIVATE_TERMS_FILE` and `FF_PRIVATE_TERMS` unset), so this is the generic scan only. |
| `python scripts/commit_emails.py` | Pass | `commit_emails: ok (2 commit(s))`. Both local commits use `data1493@users.noreply.github.com`. |
| `pytest tests/test_leak_check.py` | Pass | Included in the 158-test run below. |
| `pytest tests/test_public_prose.py` | Pass | Included in the 158-test run below. |
| `pytest tests/test_commit_emails.py` | Pass | Included in the 158-test run below. |
| `pytest tests/test_markdown_links.py` | Pass | Included in the 158-test run below. |
| `pytest tests/test_spectacle_v6_regressions.py::test_b_readme_media_exist_and_are_small` | Pass | Locks the GraphSAGE wording in the README backstory. |
| `node --check ui/static/app.js` | Pass | The browser script parses. |
| Working-tree scan | Pass | Same generic rules as `leak_check.py`, plus `icloud`, the names Jordan, Balciunas, and batmini, and the phrase `53 minutes`. No hits. |
| `git log -p --all` | Pass | Three commits, 24272 patch lines. No real 10-digit NPIs, no personal names from the list above, no `icloud`, no `/Users` or `/Volumes` paths, no IP addresses, no cloud project ids, no tokens or keys. See the history note below. |
| README GraphSAGE runtime | Pass | Backstory says the national run took about 2h50m on one H200. It does not say 53 minutes. |
| README GraphSAGE role | Pass | Tested and cut at overlay weight 0.00. The sentence says it is not a working detector. |
| Accusation language | Pass | README calls outputs leads for review, not findings. The synthetic draft is stamped `SYNTHETIC DATA - NOT AN ACCUSATION`. |

The bundled leak, prose, commit-email, and link tests plus the README claim test were run together: 158 passed.

## History note

`git log -p --all` shows three commits:

| Commit | Subject |
| --- | --- |
| `5c19de41cbc8` | FraudForge public shell v0 — spectacle README |
| `e9fe85885f64` | Add a scrubbed GraphSAGE reference and replication prompt. |
| `efdcde3feaa3` | Add a synthetic CPU GraphSAGE demo and its stamped draft. |

Authors are `data1493` at `users.noreply.github.com` (the root commit uses the numeric GitHub noreply form). Blobs outside text are only `docs/images/hero-home.png` and `docs/images/demo.gif`, which `leak_check.py` already allowlists and checks.

Sixty patch lines match an email shape only because a leading `+` sits against `@pytest` or `@app`. Stripping that diff marker clears them. They are not addresses, and the same lines in the tree are clean. Nothing from history needs a rewrite for this scan.

## Open decisions for Jordan

| Decision | Why it is still open |
| --- | --- |
| Flip `data1493/fraudforge` to public | Visibility stays as it is until Jordan changes it. This branch was not pushed. |
| Run `leak_check.py` with the private term list | This pass did not have `FF_PRIVATE_TERMS_FILE` or `FF_PRIVATE_TERMS`. The generic scan passed. A named-term pass is still Jordan's call before the flip. |
| Whether to push `release/gnn-replication` | The replication prompt, the GraphSAGE reference, and this checklist are local commits only. |
| Headless browser smoke | `python scripts/ui_smoke.py` was not run. It needs Playwright and is not a leak gate. |
