# FraudForge

**A review desk for healthcare-billing leads: every package gets a score, every send needs a human, and this app can't send at all.**

![FraudForge home screen after a demo run: one-click strip, progress, and artifacts](docs/images/hero-home.png)

## Try it in one command

```bash
git clone https://github.com/data1493/fraudforge.git && cd fraudforge
./scripts/demo.sh
```

`demo.sh` creates `.venv`, installs the app requirements, starts the app on http://127.0.0.1:8765 and opens your browser. It needs Python 3.11 or newer; **Ctrl+C** stops it. `./scripts/demo.sh --check` runs the same click path over HTTP without a browser, prints each step, and exits. On Windows, follow [Quick start](#quick-start) below.

### The 15-second tour

![Click path: Home, Demo, Build package, Review, then the locked send](docs/images/demo.gif)

Home → **Demo** (the feedstock gate passes a citeable case and refuses a weak one) → **Build package** (a scored draft lands in Drafts) → **Review** (Strength 100 / 100 against a floor of 70; a person decides) → **send stays locked** (the button is off, and `POST /api/send` answers 403). Everything on screen is synthetic fixture data. Captions are added during recording; regenerate with `python scripts/make_media.py`.

## What's here, and what's not

> [!IMPORTANT]
> This repository is the **review and UI shell**, running on **synthetic data**. It is not the detection system.
>
> **Here:** the local review app (FastAPI and a one-page UI); the Strength scorer, feedstock gate, package builder, and bounce rules; the hunger-ticket ranker; a draft-only counsel CRM; a fail-closed retrain stub; synthetic fixtures (NPIs `0000000000`–`0000000999`); a pytest suite and a headless-browser smoke test that run in CI.
>
> **Not here:** any claims warehouse or real claims, provider, or people data; any trained model or weights; any real names, NPIs, or predictions about anyone; any way to send. Every send route answers 403. Home tiles that would need private data say UNKNOWN instead of guessing.

## Backstory

FraudForge started as the review end of the author's private build. That build is not in this repository, and nothing here can verify it. In it, the author:

- assembled a 129M-claim warehouse;
- trained 28 XGBoost versions;
- trained a GraphSAGE model over 617K providers and 15.5M links. The national run took about 2h50m on one H200. It was tested as an overlay on a later time slice and cut (overlay weight 0.00). It is not a working detector.

What carried over is the discipline, not the data: a human signs off on every package, and send is locked.

## About

FraudForge is a local tool that turns synthetic or user-supplied billing records into packages for human review. It scores a draft, can bounce a weak draft, and will not send anything unless a person gives explicit approval. The review screens in this repository refuse to send even when that flag is set.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## Prerequisites

- **Python 3.11.** CI tests on 3.11. Check with `python3.11 --version` (Windows: `py -3.11 --version`). To install it:
  - macOS: `brew install python@3.11`, or the installer from [python.org](https://www.python.org/downloads/).
  - Ubuntu/Debian: `sudo apt install python3.11 python3.11-venv` (older releases need the deadsnakes PPA).
  - Windows: `winget install Python.Python.3.11`, or the python.org installer.
- **git**, to clone the repository.
- Optional, for contributors: **Node.js** (any current LTS) for `node --check ui/static/app.js`, and Playwright for the browser smoke test (see [Checks](#checks)).

## Quick start

Clone this repository and enter the `fraudforge` directory:

```bash
git clone https://github.com/data1493/fraudforge.git
cd fraudforge
python3.11 -m venv .venv
source .venv/bin/activate        # macOS / Linux
pip install -r ui/requirements.txt -r requirements-dev.txt
pytest
uvicorn ui.server:app --port 8765
```

On Windows, create and activate the virtual environment like this, then run the same `pip`, `pytest`, and `uvicorn` lines:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate           # PowerShell: .venv\Scripts\Activate.ps1
```

`pytest` should end with every test passed. Without Node.js installed you will see `1 skipped`: that is the `node --check ui/static/app.js` test, which CI runs with Node. It is safe to ignore locally. Then open http://127.0.0.1:8765.

**What to click, and what success looks like:**

1. The pill at the top left changes from **Checking…** to **Online**. If it stays on Checking…, the page script did not load; reload, and check the terminal running `uvicorn` for errors.
2. In the **One-click** strip, click **Demo ready**. Its chip turns **Done**. **Demo blocked** turns **Blocked** on purpose: it shows a weak input being refused.
3. Click **Build package**. The chip turns **Done**, and the **Build package** tab shows "Package built — saved to Drafts." with a Strength of 70 or more.
4. Open the **Review** tab. It shows the newest draft with its score bars (out of 100) and the package text. The **Your approval to send** button stays greyed out, and the send endpoints answer 403.
5. Click through the other tabs (People map, ML desk, Case search, and so on). Every tab uses fixture data only.

App output lands in `packages/builder_out/`, and git ignores the generated files. Set `FRAUDFORGE_WORKSPACE=/some/temp/dir` to put it somewhere else. Press **Ctrl+C** in the terminal to stop the server.

**Reset to a clean state.** Stop the server, then delete only the generated (git-ignored) files under the app workspace. `git status` stays clean before and after:

```bash
git clean -ndX packages/builder_out   # preview what would be removed
git clean -fdX packages/builder_out   # remove drafts, tickets, progress, saved views, watch pins
```

Do not run `git clean -X` at the repository root: that would also delete your `.venv`. If you set `FRAUDFORGE_WORKSPACE`, delete that folder instead. Saved views are also mirrored in the browser's local storage; clear site data for `127.0.0.1:8765` to drop those.

The command above listens on IPv4 loopback only, so open `http://127.0.0.1:8765` or `http://localhost:8765`. For IPv6 loopback, start it with `uvicorn ui.server:app --host ::1 --port 8765` and open `http://[::1]:8765`. Either way the app refuses any other host name or port, and state-changing requests from other web pages. See [ui/README.md](ui/README.md#browser-safety).

The demo packages use synthetic NPIs in the `0000000xxx` range.

## Glossary

- **approver** — the human decider. The only role that can mark a package sent, and only when `explicit_approval=true`. The code token is `approver`.
- **clerk** — the preparer. A clerk can move a draft into human review and cannot mark it sent. The code token is `clerk`.
- **`DRAFT — APPROVER REVIEW`** — the banner on a draft waiting for the approver. The scorer matches this text exactly.
- **Scout** — the person who claims the next hunger ticket and pulls the evidence it asks for. Scout does not send. See [hunger/SCOUT_RUNBOOK.md](hunger/SCOUT_RUNBOOK.md).
- **Data desk** — the person who may run a real model retrain or promote after the approver agrees. This clone ships no such data, so the retrain code here only runs a fail-closed demo. See [retrain/RUNBOOK.md](retrain/RUNBOOK.md).
- **NPI** — National Provider Identifier: the 10-digit number every US health care provider bills under. This repository only uses fake ones from `0000000000` to `0000000999`.
- **LEIE** — the List of Excluded Individuals/Entities, published by the HHS Office of Inspector General (OIG): people and companies barred from billing Medicare and Medicaid.
- **NPPES** — the National Plan and Provider Enumeration System: the federal registry that issues NPIs and lists each provider's name, address, and specialty.
- **CMS** — the Centers for Medicare & Medicaid Services: the federal agency that runs Medicare and publishes public claims and payment data.
- **fixture** — a small made-up sample file checked into the repository so the tests and demo run without real data.
- **feedstock** — the input record a package is built from: one row describing a provider and the evidence behind it. The feedstock gate checks that it is citeable before any build ([packages/FEEDSTOCK_GATE.md](packages/FEEDSTOCK_GATE.md)).
- **bounce** — a refusal. When a draft scores under 70 or breaks one of the rules B1–B11, it is sent back with the reasons, usually as a hunger ticket, instead of moving on ([packages/BOUNCE.md](packages/BOUNCE.md)).
- **Strength** — the 0–100 score that `packages/strength.py` gives a draft package. 70 is the floor for human review. A high Strength means "worth a person's time", not proof of anything.
- **hunger ticket** — a to-do card for a missing piece of evidence, such as a bounced package that still needs dates. Tickets are ranked by [hunger/ranker.py](hunger/ranker.py) ([hunger/README.md](hunger/README.md)).
- **lead** — a pattern worth a person's attention. A lead is not an accusation and not a finding.
- **external data** — anything that is not in this git tree, such as claim databases, government extracts, and model weights. The docs and tests use the stand-in path `/path/to/external-data` for "a location outside this clone". The scorer, ranker, retrain, and counsel code refuse any input that points there (bounce rule B6), so keep real data outside the repository and never commit it.

### Labels in the app

- **Drafts** — packages the package builder saved under `packages/builder_out/human_review/`. A draft is not in the review inbox and is not sent.
- **Ready for review** — the live review inbox, `packages/inbox/human_review/`. It starts empty in this clone; the app never writes to it.
- **Package score** — the Strength score (0–100) shown in the app. 70 or more means "ready for a person to review", never "send".
- **send | fix | decline** — the three choices only the approver makes on a package in review (the triad). The app shows it as a reminder; it cannot pick one. Silence is not a send.
- **Your approval to send** — the always-greyed button. The send endpoints answer 403 in this app no matter what.
- **Case data** — the feedstock record a demo or build starts from (see *feedstock*).
- **Blocked — missing affiliation** — bounce rule B11: the case data has no citeable authorized-official link, so the build stops and writes a hunger ticket instead.
- **Priority list** — the ranked hunger tickets. In this clone it ranks demo tickets only.
- **Sample only** / **Fixture** — the item comes from a bundled made-up file, not from your own run.
- **Watch list · not send** — providers or cases you pinned to keep an eye on. Watching is local interest only and never a send.
- **On call** — providers the people-map fixture marks for watching by default.
- **People map** — links between providers (NPIs) and people (for example an authorized official) from the bundled snapshot `ui/people_map.v0.json`.
- **Enforcement timeline** — dated public actions from that snapshot. Rows without a date are not shown.
- **ML desk** — scores packages with the same Strength scorer. **Score batch** scores the cases you tick. **Promote** stays locked: there is no model to promote in this clone.
- **Closed / enforced** — count of cases closed with an enforcement outcome. Not in this clone, so it shows UNKNOWN.
- **UNKNOWN** / **Not in this clone** — the number needs the private database or real sales data, which this public clone does not ship. The app shows UNKNOWN instead of inventing a value.
- **Diligence** — the honest commercial facts tiles (sales, users, ARR, valuation). Most are UNKNOWN here on purpose.
- **Extra packs off** — paid add-on packs are not enabled in this clone.
- **Lawyer send only · locked here · 403** — only the approver, outside this app, can send a package to a lawyer. In this app every send route is locked and answers HTTP 403.
- **No sales yet** — no package has been sold. The count is a fixed 0 in this clone, not a live figure.
- **Similar NPIs · not wired yet** — the tab is a placeholder. No similarity model ships in this clone, so it lists nothing instead of guessing.
- **Model not updated — kept current** / **not a promote** — scoring on the ML desk never retrains or replaces a model. The current scorer stays in place, and promote is locked.
- **Why this score** — breaks a package's Strength score into its six pillars (evidence, dates, graph, no scaffold, provenance, asks), straight from `packages/strength.py`. It explains the score; it does not change it.
- **Saved views** — named shortcuts to a tab (Workspaces tab). Names: 1–64 letters, digits, spaces, dots, dashes, or underscores.

## Where to read next

| Folder | What it covers |
|---|---|
| [ui/README.md](ui/README.md) | The local app: screens, API endpoints, and the send lock |
| [packages/README.md](packages/README.md) | Building, scoring, and bouncing packages ([one-command builder](packages/PACKAGE_BUILDER.md), [clerk runbook](packages/CLERK_RUNBOOK.md), [template](packages/TEMPLATE.md)) |
| [hunger/README.md](hunger/README.md) | Hunger tickets, the ranker, and the Scout runbook |
| [counsel/README.md](counsel/README.md) | Draft-only counsel CRM. Nothing is ever contacted |
| [retrain/README.md](retrain/README.md) | The fail-closed retrain trigger and eval gate ([policy](retrain/POLICY.md)) |
| [commercial/README.md](commercial/README.md) | What the MIT license covers and the commercial wrapper |
| [Replication prompt](docs/REPLICATE_WITH_YOUR_AGENT.md) | Copy-paste instructions to rebuild the pipeline from public CMS and Medicaid files |
| [gnn/](gnn/README.md) | Scrubbed 2-layer GraphSAGE reference and the synthetic CPU demo |

## Checks

CI runs these on every push and pull request:

```bash
python scripts/commit_emails.py   # commit identities use the noreply address
python scripts/leak_check.py      # no secrets, real NPIs, personal paths, or binaries (README images: size + metadata checked)
node --check ui/static/app.js     # the browser script parses
pytest
pip install -r requirements-smoke.txt && python -m playwright install chromium
python scripts/ui_smoke.py        # headless browser: pill resolves, tabs switch, buttons respond, send is 403
```

The README images in `docs/images/` come from `python scripts/make_media.py` (needs Playwright and ffmpeg). It runs the app from a throwaway copy on the synthetic fixtures. Look at every frame before committing new images: `leak_check` checks their size and metadata, not what they show.

In a fresh clone, `python scripts/commit_emails.py` prints `commit_emails: ok (0 commit(s))`. That is normal: it only checks commits you made that are not yet on `origin/main`.

`requirements-dev.txt` pulls in `httpx2`. It is not a typo of `httpx`: it is the Pydantic-maintained continuation of HTTPX, and Starlette's test client (used by the app tests) imports `httpx2` and treats plain `httpx` as deprecated.

## Data

Government data (OIG LEIE, NPPES, CMS) is not included in this repository and is not covered by the MIT license. Bring your own public files if you want to probe a real dataset. This tree ships fixtures only.

## Optional GPU Graph Explorer — GraphSAGE on H200

This repository includes an optional GraphSAGE graph explorer. It is not part of the review app, pytest, or CI, and it does not change the send lock.

Start with the CPU demo in [gnn/README.md](gnn/README.md). That demo trains on a synthetic graph. CPU demo requirements live in `requirements-gnn.txt`, which is optional and separate from core installs (`ui/requirements.txt` and `requirements-dev.txt`).

GPU requirements belong in `gnn/gpu/cuda124.txt`. They stay optional and decoupled from core SQL + XGBoost installs.

H200 run notes: [gnn/H200_NOTES.md](gnn/H200_NOTES.md).

To rerun the CPU check with a coding agent, follow [docs/REPLICATE_WITH_YOUR_AGENT.md](docs/REPLICATE_WITH_YOUR_AGENT.md).

Results are a software check on generated data. They are not findings about any provider.
