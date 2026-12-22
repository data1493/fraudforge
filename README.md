# FraudForge

**Public Medicaid billing detection: score providers, rank review leads, and export CSV or JSON.**

FraudForge scores provider billing from the public HHS Medicaid Provider Spending schema (or the bundled synthetic sample), trains General Medicaid or Hospice XGBoost models, and writes ranked leads. Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## What's here, and what's not

> [!IMPORTANT]
> This repository is a **detection, scoring, and lead-export** toolkit. It runs on **synthetic data** out of the box.
>
> **Here:** the detection engine in [`detection/`](detection/); 14 billing-code profiles under [`config/fraud_types/`](config/fraud_types/); leak-safe feature builders; the training script [`python -m detection.train`](detection/train.py) plus optional GitHub Release downloads [`medicaid_v29.ubj`](https://github.com/data1493/fraudforge/releases) and [`hospice_v29_clean.ubj`](https://github.com/data1493/fraudforge/releases); native XGBoost `.ubj` and `.json` models only (`.pkl` is refused); public-file notes in [`docs/DATA_DOWNLOAD.md`](docs/DATA_DOWNLOAD.md); CSV and JSON lead export; the GraphSAGE reference and H200 kit under [`gnn/`](gnn/README.md); synthetic fixtures (NPIs `0000000000`–`0000000999`); a pytest suite that runs in CI.
>
> **Not here:** any claims warehouse or real claims, provider, or people data; any trained model or weights in git; any real names, NPIs, or predictions about anyone. Synthetic NPIs stay inside `0000000000`–`0000000999`.

## Backstory

It started with the data. In February 2026 the warehouse held **129,311,270** claims rows and **9,016,784** provider registry records. Scanning ran in chunks so those files could be read without loading the whole extract at once.

Then came the models. XGBoost training ran through **v28**. General Medicaid **v29** reached **0.9363** frozen-eval AUC. The leak-free hospice retrain in [PR #52](https://github.com/data1493/fraudforge/pull/52) reached **0.7868** 5-fold CV AUC after `enforcement_status` was removed from the feature list.

Fraud happens in networks. GraphSAGE trained over **617,520** providers and **15,555,092** links on RunPod H200 GPUs. The national run took about 2h50m on one H200.

The test that mattered was the April 7 future-like evaluation. That split gave the graph signal **0.00** overlay weight. GraphSAGE stayed a ring explorer. It is not a working detector.

This public tree ships the detection code, the synthetic sample, and the GraphSAGE CPU demo. The warehouse, the trained weights, and the H200 logs stay outside git. Optional pretrained native files are GitHub Release assets, not files in this clone.

## About

FraudForge turns synthetic or user-supplied public billing rows into scored, ranked leads. Scan a billing-code profile, train or score a native XGBoost model, then export the ranked list as CSV or JSON (`fraudforge.detection.leads.v0`).

A high score means "worth a person's time", not proof of anything.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## Prerequisites

- **Python 3.11.** CI tests on 3.11. Check with `python3.11 --version` (Windows: `py -3.11 --version`). To install it:
  - macOS: `brew install python@3.11`, or the installer from [python.org](https://www.python.org/downloads/).
  - Ubuntu/Debian: `sudo apt install python3.11 python3.11-venv` (older releases need the deadsnakes PPA).
  - Windows: `winget install Python.Python.3.11`, or the python.org installer.
- **git**, to clone the repository.
- Optional, for contributors: **Node.js** (any current LTS) for `node --check ui/static/app.js`.

## How to use it

Clone this repository and enter the `fraudforge` directory:

```bash
git clone https://github.com/data1493/fraudforge.git
cd fraudforge
python3.11 -m venv .venv
source .venv/bin/activate        # macOS / Linux
pip install -r requirements-ml.txt -r requirements-dev.txt
pytest
python -m detection.cli list
python -m detection.cli scan --profile dme --kind general --synthetic
python -m detection.cli export --format csv --synthetic --profile dme --out data/leads.csv
```

On Windows, create and activate the virtual environment like this, then run the same `pip`, `pytest`, and `python -m detection.cli` lines:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate           # PowerShell: .venv\Scripts\Activate.ps1
```

`pytest` should end with every test passed. Without Node.js installed you will see `1 skipped`: that is the `node --check ui/static/app.js` test, which CI runs with Node. It is safe to ignore locally.

`python -m detection.cli list` prints the 14 billing-code profiles under [`config/fraud_types/`](config/fraud_types/). A synthetic scan prints ranked leads whose NPIs stay in `0000000000`–`0000000999`. Export writes CSV columns `rank,npi,score,profile,kind,label`, or JSON with schema `fraudforge.detection.leads.v0`.

Train and score on the synthetic sample:

```bash
python -m detection.cli train --kind general --synthetic --out data/models/general.json
python -m detection.cli score --kind general --model data/models/general.json --synthetic
python -m detection.cli train --kind hospice --synthetic --out data/models/hospice.ubj
python -m detection.cli score --kind hospice --model data/models/hospice.ubj --synthetic
python -m detection.cli export --format json --synthetic --profile hospice --out data/leads.json
python -m detection.train --model general --synthetic --out data/models
python -m detection.train --model hospice --synthetic --out data/models --format ubj
```

Native XGBoost files only (`.ubj` or `.json`). The loader refuses `.pkl` and never unpickles. Listing, scanning, and CSV/JSON export still run without the ML extras; train and score need [requirements-ml.txt](requirements-ml.txt). The training script is `python -m detection.train`.

Optional pretrained native files are GitHub Release assets. Download [`medicaid_v29.ubj`](https://github.com/data1493/fraudforge/releases) (General / Medicaid) and [`hospice_v29_clean.ubj`](https://github.com/data1493/fraudforge/releases) (Hospice) from the [GitHub Releases](https://github.com/data1493/fraudforge/releases) page, keep them in a git-ignored folder such as `data/models/`, and score with:

```bash
python -m detection.cli score --kind general --model data/models/medicaid_v29.ubj --synthetic
python -m detection.cli score --kind hospice --model data/models/hospice_v29_clean.ubj --synthetic
```

To train or score from public downloads instead of the synthetic sample, follow [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md). Keep claims, registries, and weights outside git.

The GraphSAGE reference and H200 kit live under [`gnn/`](gnn/README.md). Start with the CPU demo:

```bash
python -m pip install -r requirements-gnn.txt
./gnn/demo.sh
```

GPU helpers and CUDA 12.4 pins are in [`gnn/gpu/`](gnn/gpu/README.md). H200 run notes are in [`gnn/H200_NOTES.md`](gnn/H200_NOTES.md). Those files stay optional and are not part of pytest or CI.

## Detection CLI

Run from the repo root:

```bash
python -m detection.cli list
python -m detection.cli scan --profile hospice --synthetic
python -m detection.cli train --kind general --synthetic --out data/models/general.json
python -m detection.cli score --kind hospice --model data/models/hospice.ubj --synthetic
python -m detection.cli export --format csv --synthetic --out data/leads.csv
```

| Command | What it does |
|---|---|
| `list` | Print the 14 billing-code profile names |
| `scan` | Match claim rows to a profile and rank leads |
| `train` | Fit a General or Hospice XGBoost model and write a native `.json` or `.ubj` file |
| `score` | Score rows with a native model and rank leads |
| `export` | Write ranked leads as CSV or JSON |

Pass `--synthetic` to use `detection.synthetic_sample`, or `--input` with a user CSV/JSON of claim or scored rows. Scan and score accept `--out` plus `--format csv` or `--format json`.

The engine modules under [`detection/`](detection/) load claims, compute robust z-score signals, build leak-safe training features (`enforcement_status` stays out of the feature list), train, and score. Pipeline outputs are scored CSV tables and a JSON summary.

## Glossary

- **NPI** — National Provider Identifier: the 10-digit number every US health care provider bills under. This repository only uses fake ones from `0000000000` to `0000000999`.
- **LEIE** — the List of Excluded Individuals/Entities, published by the HHS Office of Inspector General (OIG): people and companies barred from billing Medicare and Medicaid. The trainer can use the public `NPI` column as a gold-label source when you pass `--leie`.
- **NPPES** — the National Plan and Provider Enumeration System: the federal registry that issues NPIs and lists each provider's name, address, and specialty.
- **CMS** — the Centers for Medicare & Medicaid Services: the federal agency that runs Medicare and publishes public claims and payment data.
- **profile** — one of the 14 billing-code YAML files under `config/fraud_types/`. A scan keeps rows whose HCPCS or revenue codes match that profile.
- **lead** — a ranked pattern worth a person's attention. A lead is not an accusation and not a finding. Export labels each row `review lead`.
- **fixture / synthetic sample** — made-up billing rows generated in memory so scan, train, score, and export run without real data.
- **native model** — an XGBoost `.ubj` or `.json` file plus a JSON metadata sidecar. `.pkl` files are refused.
- **external data** — anything that is not in this git tree, such as claim databases, government extracts, and model weights. The docs and tests use the stand-in path `/path/to/external-data` for "a location outside this clone". Keep real data outside the repository and never commit it.

## Where to read next

| Path | What it covers |
|---|---|
| [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md) | Official public HHS, CMS, LEIE, and NPPES downloads, plus train commands and GitHub Release model files |
| [requirements-ml.txt](requirements-ml.txt) | XGBoost, pandas, and related detection extras |
| [config/fraud_types/](config/fraud_types/) | The 14 billing-code profiles used by `list` and `scan` |
| [detection/](detection/) | Scoring, features, native models, synthetic sample, training script, and the CLI |
| [gnn/](gnn/README.md) | Scrubbed 2-layer GraphSAGE reference and the synthetic CPU demo |
| [gnn/gpu/](gnn/gpu/README.md) | Optional H200 GPU kit and CUDA 12.4 pins |
| [gnn/H200_NOTES.md](gnn/H200_NOTES.md) | H200 run notes for the national GraphSAGE graph |
| [docs/REPLICATE_WITH_YOUR_AGENT.md](docs/REPLICATE_WITH_YOUR_AGENT.md) | Copy-paste instructions to rebuild the GraphSAGE CPU check from public files |

## Checks

CI runs these on every push and pull request:

```bash
python scripts/commit_emails.py   # commit identities use the noreply address
python scripts/leak_check.py      # no secrets, real NPIs, personal paths, or binaries
node --check ui/static/app.js     # the browser script parses
pytest
```

In a fresh clone, `python scripts/commit_emails.py` prints `commit_emails: ok (0 commit(s))`. That is normal: it only checks commits you made that are not yet on `origin/main`.

`requirements-dev.txt` pulls in `httpx2`. It is not a typo of `httpx`: it is the Pydantic-maintained continuation of HTTPX, and Starlette's test client (used by the app tests) imports `httpx2` and treats plain `httpx` as deprecated.

## Data

Government data (OIG LEIE, NPPES, CMS) is not included in this repository and is not covered by the MIT license. Bring your own public files if you want to probe a real dataset. This tree ships the synthetic sample and fixtures only. See [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md).

## Optional GPU Graph Explorer — GraphSAGE on H200

This repository includes an optional GraphSAGE graph explorer and H200 kit. It is not part of pytest or CI.

Start with the CPU demo in [gnn/README.md](gnn/README.md). That demo trains on a synthetic graph. CPU demo requirements live in `requirements-gnn.txt`, which is optional and separate from core installs (`requirements-ml.txt` and `requirements-dev.txt`).

GPU requirements belong in `gnn/gpu/cuda124.txt`. They stay optional and decoupled from core SQL + XGBoost installs. Launch notes are in [gnn/gpu/README.md](gnn/gpu/README.md).

H200 run notes: [gnn/H200_NOTES.md](gnn/H200_NOTES.md).

To rerun the CPU check with a coding agent, follow [docs/REPLICATE_WITH_YOUR_AGENT.md](docs/REPLICATE_WITH_YOUR_AGENT.md).

Results are a software check on generated data. They are not findings about any provider.
