# FraudForge

**Open-source Medicaid billing detection: query public claims, run XGBoost models, rank review leads, and export CSV or JSON.**

FraudForge scores provider billing using the public HHS Medicaid Provider Spending schema (or the bundled synthetic sample), trains General Medicaid or Hospice XGBoost models, and exports ranked leads for human review. Detection, scoring, and retraining live here; lawyer-ready reports live in a separate private repository (`data1493/fraudfinder`).

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## What's here, and what's not

> [!IMPORTANT]
> This repository is a **detection, scoring, and lead-export** toolkit. It runs on **synthetic data** out of the box.
>
> **Here:** the detection engine in [`detection/`](detection/); 14 scrubbed billing-code YAML profiles under [`config/fraud_types/`](config/fraud_types/); leak-safe feature builders; the training script [`python -m detection.train`](detection/train.py) plus optional GitHub Release downloads [`medicaid_v29.ubj`](https://github.com/data1493/fraudforge/releases) and [`hospice_v29_clean.ubj`](https://github.com/data1493/fraudforge/releases); native XGBoost `.ubj` and `.json` models only (`.pkl` is refused); public-file notes in [`docs/DATA_DOWNLOAD.md`](docs/DATA_DOWNLOAD.md); CSV and JSON lead export; the GraphSAGE reference and H200 kit under [`gnn/`](gnn/README.md); synthetic fixtures (NPIs `0000000000`–`0000000999`); a pytest suite that runs in CI.
>
> **Not here:** any claims warehouse or real claims, provider, or people data; any trained model or weights in git; any real names, NPIs, or predictions about anyone; lawyer-ready reports (those live in private repo `data1493/fraudfinder`). Synthetic NPIs stay inside `0000000000`–`0000000999`.

## The story

FraudForge started in February 2026 with public HHS/CMS data: **129,311,270** Medicaid claims rows and **9,016,784** NPPES provider registry records. At that scale, the first real engineering job was plumbing—scanning in chunks so the pipeline could work through the whole extract without choking memory.

From there came the models. XGBoost ran through **v28** of iteration before General Medicaid **v29** (`medicaid_v29.ubj`) hit **0.9363** frozen-eval AUC (21 features, 400 trees). When we audited the Hospice model for target leakage in an earlier target-leakage audit, we stripped `enforcement_status` out of the feature list and retrained cleanly: `hospice_v29_clean.ubj` reached **0.7868** 5-fold CV AUC (40 features, 1,200 trees).

Because billing anomalies often travel in clusters, we also built a GraphSAGE graph neural network across **617,520** providers and **15,555,092** links on rented RunPod H200 GPUs. The national run took about 2h50m on a single H200.

Then came the test that actually settled it: the April 7 future-like evaluation. On that split, the graph signal earned an overlay weight of **0.00**—it didn't improve the score over the simpler model. So we cut it out of detection and kept GraphSAGE strictly as a ring explorer, not a detector.

This repo ships the working detection code, the synthetic sample, and the GraphSAGE CPU demo so anyone can run the full loop—query, score, surface leads, and retrain. The claims warehouse, trained weights, and H200 run logs stay outside git, with optional pretrained native `.ubj` models posted as GitHub Release assets.

## About

FraudForge turns synthetic or user-supplied public billing rows into scored, ranked leads. Pick one of the 14 billing-code profiles, train or score a native XGBoost model, and export the ranked list as CSV or JSON (`fraudforge.detection.leads.v0`).

A high score only means "worth a person's time"—never proof of wrongdoing.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## Prerequisites

- **Python 3.11.** CI tests on 3.11. Check yours with `python3.11 --version` (Windows: `py -3.11 --version`). To install it:
  - macOS: `brew install python@3.11`, or the installer from [python.org](https://www.python.org/downloads/).
  - Ubuntu 24.04: the default apt archive has no `python3.11`. Add the [deadsnakes PPA](https://launchpad.net/~deadsnakes/+archive/ubuntu/ppa), or use the installer from [python.org](https://www.python.org/downloads/):
    ```bash
    sudo apt update
    sudo apt install -y software-properties-common
    sudo add-apt-repository ppa:deadsnakes/ppa
    sudo apt update
    sudo apt install -y python3.11 python3.11-venv
    ```
  - Other Ubuntu/Debian releases that still package 3.11: `sudo apt install python3.11 python3.11-venv`.
  - Windows: `winget install Python.Python.3.11`, or the python.org installer.
- **git**, to clone the repository.
- Optional, for contributors: **Node.js** (any current LTS) for `node --check ui/static/app.js`.

## How to use it

Clone the repository and step into `fraudforge`:

```bash
git clone https://github.com/data1493/fraudforge.git
cd fraudforge
python3.11 -m venv .venv
source .venv/bin/activate        # macOS / Linux
pip install -r requirements.txt -r requirements-ml.txt -r ui/requirements.txt -r requirements-dev.txt
pytest
python -m detection.cli list
python -m detection.cli scan --profile dme --kind general --synthetic
python -m detection.cli export --format csv --synthetic --profile dme --out data/leads.csv
```

On Windows, create and activate the virtual environment like this, then run the same `pip`, `pytest`, and `python -m detection.cli` commands:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate           # PowerShell: .venv\Scripts\Activate.ps1
```

`pytest` should pass across the board. Without Node.js installed, you'll see `1 skipped`—that's just the `node --check ui/static/app.js` check that CI runs with Node, and it's safe to ignore locally.

`python -m detection.cli list` prints the 14 billing-code profiles under [`config/fraud_types/`](config/fraud_types/). A synthetic scan prints ranked leads with fake NPIs in `0000000000`–`0000000999`. Export writes CSV columns `rank,npi,score,profile,kind,label`, or JSON using schema `fraudforge.detection.leads.v0`.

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

Only native XGBoost formats (`.ubj` or `.json`) are supported—the loader refuses `.pkl` files and never unpickles anything. Listing, scanning, and CSV/JSON export need [requirements.txt](requirements.txt) (PyYAML) and work without the ML extras; training and scoring require [requirements-ml.txt](requirements-ml.txt). `pytest` also needs [ui/requirements.txt](ui/requirements.txt) and [requirements-dev.txt](requirements-dev.txt). The standalone training entrypoint is `python -m detection.train`.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## Open the Web UI

The local review app lives in [`ui/`](ui/README.md). From the repository root, with Python 3.11:

```bash
python3.11 -m venv .venv
source .venv/bin/activate        # macOS / Linux
pip install -r ui/requirements.txt -r requirements-ml.txt
uvicorn ui.server:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765. If port 8765 is already in use, start uvicorn on another free port and open that address. Browser-safety notes and the same launch commands are in [ui/README.md](ui/README.md). Score billing leads, then export ranked review leads as CSV or JSON.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

If you'd rather start with pretrained models, download [`medicaid_v29.ubj`](https://github.com/data1493/fraudforge/releases) (General Medicaid) and [`hospice_v29_clean.ubj`](https://github.com/data1493/fraudforge/releases) (Hospice) from the [GitHub Releases](https://github.com/data1493/fraudforge/releases) page, place them in a git-ignored folder like `data/models/`, and run:

```bash
python -m detection.cli score --kind general --model data/models/medicaid_v29.ubj --synthetic
python -m detection.cli score --kind hospice --model data/models/hospice_v29_clean.ubj --synthetic
```

The loader looks for an optional sidecar named `{stem}.meta.json` beside the model, for example `data/models/medicaid_v29.meta.json` next to `medicaid_v29.ubj`. Scoring also works with no sidecar. A file named `medicaid_v29_meta.json` is not the sidecar path this tree reads.

To train or score against real public downloads instead of the synthetic sample, follow the download, unzip, `--input` score, and export recipe in [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md). Keep claims, registries, and weights outside git.

The GraphSAGE reference and H200 kit live under [`gnn/`](gnn/README.md). Start with the CPU demo:

```bash
python -m pip install -r requirements-gnn.txt
./gnn/demo.sh
```

GPU helpers and CUDA 12.4 pins live in [`gnn/gpu/`](gnn/gpu/README.md), and H200 run notes are in [`gnn/H200_NOTES.md`](gnn/H200_NOTES.md). Both are optional and outside pytest/CI.

## Detection CLI

Run from the repository root:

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

Pass `--synthetic` to use `detection.synthetic_sample`, or `--input` to point at your own CSV/JSON of claim or scored rows. Live HHS files use `TOTAL_PATIENTS` and `TOTAL_CLAIM_LINES`; `--input` also accepts the legacy count headers and the normalized names. Both `scan` and `score` accept `--out` with `--format csv` or `--format json`. `export --input` expects scored lead rows, such as the JSON written by `score --out`. Public-file commands are in [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md).

The modules under [`detection/`](detection/) handle loading claims, computing robust z-score signals, building leak-safe training features (`enforcement_status` stays out of the feature list), training, and scoring. Outputs are scored CSV tables and a JSON summary.

## Glossary

- **NPI** — National Provider Identifier: the 10-digit number every US health care provider bills under. This repository only uses fake ones from `0000000000` to `0000000999`.
- **LEIE** — the List of Excluded Individuals/Entities, published by the HHS Office of Inspector General (OIG): people and companies barred from billing Medicare and Medicaid. The trainer can use the public `NPI` column as a gold-label source when you pass `--leie`.
- **NPPES** — the National Plan and Provider Enumeration System: the federal registry that issues NPIs and lists each provider's name, address, and specialty.
- **CMS** — the Centers for Medicare & Medicaid Services: the federal agency that runs Medicare and publishes public claims and payment data.
- **profile** — one of the 14 billing-code YAML files under `config/fraud_types/`. A scan keeps rows whose HCPCS or revenue codes match that profile.
- **lead** — a ranked pattern worth a person's attention. A lead is not an accusation and not a finding. Export labels each row `review lead`.
- **fixture / synthetic sample** — made-up billing rows generated in memory so scan, train, score, and export run without real data.
- **native model** — an XGBoost `.ubj` or `.json` file. The loader reads an optional sidecar named `{stem}.meta.json` in the same folder, such as `general.meta.json` next to `general.json`. A missing sidecar is allowed. `.pkl` files are refused.
- **external data** — anything outside this git tree, such as claim databases, government extracts, and model weights. The docs and tests use the stand-in path `/path/to/external-data` to mean "a location outside this clone." Keep real data outside the repository and never commit it.

## Where to read next

| Path | What it covers |
|---|---|
| [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md) | Official public HHS, CMS, LEIE, and NPPES downloads, unzip steps, `--input` score and export commands, sidecar names, and GitHub Release model files |
| [ui/README.md](ui/README.md) | Local Web UI: install, launch, and browser-safety notes |
| [requirements.txt](requirements.txt) | Core install, including PyYAML for `list`, `scan`, and `export` |
| [requirements-ml.txt](requirements-ml.txt) | XGBoost, pandas, and related detection extras |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to add a billing-code profile |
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

In a fresh clone, `python scripts/commit_emails.py` prints `commit_emails: ok (0 commit(s))`. That's expected—it only checks local commits that aren't on `origin/main` yet.

`requirements-dev.txt` pulls in `httpx2`. It isn't a typo for `httpx`: it's the Pydantic-maintained continuation of HTTPX, and Starlette's test client (used by the app tests) imports `httpx2` and treats plain `httpx` as deprecated.

## Data

Government data (OIG LEIE, NPPES, CMS) isn't included in this repository and isn't covered by the MIT license. Bring your own public files if you want to test against a real dataset—this tree ships only the synthetic sample and fixtures. See [docs/DATA_DOWNLOAD.md](docs/DATA_DOWNLOAD.md).

## Optional GPU Graph Explorer — GraphSAGE on H200

This repository includes an optional GraphSAGE graph explorer and H200 kit. It is not part of pytest or CI.

Start with the CPU demo in [gnn/README.md](gnn/README.md), which trains on a synthetic graph. Its dependencies live in `requirements-gnn.txt`, kept separate from the core installs (`requirements.txt`, `requirements-ml.txt`, `ui/requirements.txt`, and `requirements-dev.txt`).

GPU requirements belong in `gnn/gpu/cuda124.txt`, decoupled from core SQL and XGBoost installs. Launch notes are in [gnn/gpu/README.md](gnn/gpu/README.md), and H200 run notes are in [gnn/H200_NOTES.md](gnn/H200_NOTES.md).

To rerun the CPU check with a coding agent, follow [docs/REPLICATE_WITH_YOUR_AGENT.md](docs/REPLICATE_WITH_YOUR_AGENT.md).

Results are a software check on generated data. They are not findings about any provider.

## Use it, fork it, build on it

FraudForge is open source under the MIT license, and it's yours to poke at. Clone it, run the synthetic demo, train your own `.ubj` models, add new billing-code profiles (see [CONTRIBUTING.md](CONTRIBUTING.md)), or fork the detection engine and take it further. Just keep one rule intact: results are leads for review, not findings of fraud. Never report anyone based only on this tool.
