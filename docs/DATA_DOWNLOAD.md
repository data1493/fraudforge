# Public data downloads

The detection engine trains and scores from **official public files**. Download them yourself from the publishers below. This repository does not ship claims, exclusions, NPI registries, trained weights in git, or any shared database.

Keep downloads in a local folder that git ignores (for example `data/raw/`). Do not commit the files.

`detection.fraud_scanner.load_claims`, `python -m detection.train --claims`, and `python -m detection.cli ... --input` read CSV (the CLI also reads JSON). They do not open ZIP, Parquet, DuckDB, or Vortex files. Unzip archives first, then point the commands at the CSV.

## Medicaid provider spending (HHS / CMS T-MSIS)

HHS publishes monthly Medicaid provider spending by billing NPI, servicing NPI, HCPCS code, and month.

- Dataset page: [Medicaid Provider Spending by HCPCS](https://opendata.hhs.gov/datasets/medicaid-provider-spending/)
- Publisher: U.S. Department of Health and Human Services, HHS Open Data
- Underlying source: CMS T-MSIS (fee-for-service, managed care, and CHIP)

Download one of these two files from that page. The live CSV is about 11.6 GB (`medicaid-provider-spending.csv`, 11,550,141,995 bytes). The ZIP of that same CSV is about 3.8 GB (`medicaid-provider-spending.csv.zip`, 3,761,921,469 bytes). Prefer the ZIP if you want the smaller download, then unzip it. Place the CSV at `data/raw/medicaid-provider-spending.csv`. That is the path the public-file train example uses.

```bash
mkdir -p data/raw
# After you download medicaid-provider-spending.csv.zip into data/raw/:
unzip data/raw/medicaid-provider-spending.csv.zip -d data/raw
# The archive contains medicaid-provider-spending.csv.
# If you downloaded the CSV instead, save or move it to:
# data/raw/medicaid-provider-spending.csv
```

The same page also lists Parquet, DuckDB, and Vortex artifacts. This tree does not read those formats.

Expected columns on the live HHS file:

| Column | Meaning |
| --- | --- |
| `BILLING_PROVIDER_NPI_NUM` | Billing provider NPI |
| `SERVICING_PROVIDER_NPI_NUM` | Servicing provider NPI |
| `HCPCS_CODE` | Procedure or revenue code |
| `CLAIM_FROM_MONTH` | Month (`YYYY-MM`) |
| `TOTAL_PATIENTS` | Unique beneficiaries (live header) |
| `TOTAL_CLAIM_LINES` | Claim-line count (live header) |
| `TOTAL_PAID` | Dollars paid |

Older extracts used these legacy count headers instead:

| Column | Meaning |
| --- | --- |
| `TOTAL_UNIQUE_BENEFICIARIES` | Unique beneficiaries (legacy header) |
| `TOTAL_CLAIMS` | Claim count (legacy header) |

If both live and legacy count columns are present, the loader prefers the live names `TOTAL_PATIENTS` and `TOTAL_CLAIM_LINES`.

CMS suppresses rows with fewer than 12 beneficiaries or 12 claims. Hospice General Inpatient and Routine Home Care appear as revenue codes `0659` and `0650` when the state reports them on professional or outpatient lines.

`detection.fraud_scanner.load_claims` reads the live headers, the legacy headers, and the already-normalized names `npi`, `hcpcs_code`, `claim_month`, `benes`, `claims`, and `paid`.

## Medicare provider utilization (CMS)

CMS publishes Medicare fee-for-service utilization and payment summaries. Use these files for national context. They are provider-year aggregates, not the monthly HCPCS grain of the Medicaid file.

- [Medicare Physician and Other Practitioners by Provider](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider)
- [Medicare Physician and Other Practitioners by Provider and Service](https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-provider-and-service)
- [Medicare Post-Acute Care Utilization, Hospice by Geography and Provider](https://data.cms.gov/provider-summary-by-type-of-service/medicare-post-acute-care-hospice/medicare-post-acute-care-utilization-hospice-by-geography-and-provider)
- [Hospice quality measures (Provider Data Catalog)](https://data.cms.gov/provider-data/dataset/252m-zfp9)

The hospice utilization file is keyed by CMS Certification Number. Join to NPI with the public CMS hospice enrollment or NPPES files after you download them.

## LEIE exclusions (HHS-OIG)

OIG publishes the List of Excluded Individuals/Entities.

- Download page: [LEIE Database and Supplement Downloads](https://oig.hhs.gov/exclusions/exclusions_list.asp)
- Current full CSV: [UPDATED.csv](https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv)

The detection trainer uses the `NPI` column as a public gold-label source when you pass `--leie`. Rows with a blank or non-10-digit NPI are skipped. Download a fresh file each month; reinstated providers drop off the full database file.

## NPPES (CMS)

CMS publishes the full NPI registry as a monthly downloadable file.

- [NPI Files](https://download.cms.gov/nppes/NPI_Files.html)
- Use the Monthly NPPES Downloadable File Version 2. The current ZIP is about 1.08 GB (the December 2026 file is listed as 1,084.84 MB).
- Read `NPI` and `Healthcare Provider Taxonomy Code_1` (or the primary taxonomy switch columns) to attach specialty

The trainer does not hardcode an NPPES filename. `python -m detection.train --nppes` and `detection.fraud_scanner.load_nppes_specialty` open the CSV path you pass. The public-file example below uses `data/raw/npidata_pfile.csv`. The Monthly V.2 ZIP does not ship a file with that exact name. It ships a dated main table such as `npidata_pfile_20050523-20261213.csv`, plus a matching `*_fileheader.csv`. Unzip the archive, then copy the main `npidata_pfile_*.csv` (not the fileheader) to `data/raw/npidata_pfile.csv`.

```bash
mkdir -p data/raw
# After you download the Monthly V.2 ZIP into data/raw/, unzip it.
# The ZIP name includes the month, for example:
unzip data/raw/NPPES_Data_Dissemination_December_2026_V2.zip -d data/raw/nppes
# Copy the main dissemination CSV. The dated name changes each month.
cp data/raw/nppes/npidata_pfile_20050523-20261213.csv data/raw/npidata_pfile.csv
```

Hospice organizations typically carry taxonomy `251G00000X`. The trainer uses that code, plus billing of `0650` / `0659`, to select the Hospice model universe.

## What this repository does not distribute

- No claims warehouse and no tokenized database
- No private extract, mount, or shared drive
- No LEIE, NPPES, Medicaid, or Medicare dump in git
- No trained `.json` / `.ubj` weights in git

Do not commit model weights. Optional pretrained native XGBoost files are GitHub Release assets, not files in this tree:

- [`medicaid_v29.ubj`](https://github.com/data1493/fraudforge/releases) — General / Medicaid model
- [`hospice_v29_clean.ubj`](https://github.com/data1493/fraudforge/releases) — Hospice model

Download those assets from the [GitHub Releases](https://github.com/data1493/fraudforge/releases) page, keep them in a git-ignored folder such as `data/models/`, and score with:

```bash
python -m detection.cli score --kind general --model data/models/medicaid_v29.ubj --synthetic
python -m detection.cli score --kind hospice --model data/models/hospice_v29_clean.ubj --synthetic
```

`detection.ml_classifier.load_model` looks for an optional sidecar at `{stem}.meta.json` beside the model file. For the release models that means `data/models/medicaid_v29.meta.json` and `data/models/hospice_v29_clean.meta.json`. Local `python -m detection.cli train --out data/models/general.json` writes `data/models/general.meta.json`. `python -m detection.train` writes the same `{stem}.meta.json` pattern next to the timestamped model. Scoring works with no sidecar: the loader then uses the booster feature names. A sidecar named with an underscore, such as `medicaid_v29_meta.json`, is not the path this loader opens.

You can also train locally with `python -m detection.train`.

Train locally after you download the public files, or train on the synthetic sample:

```bash
pip install -r requirements.txt -r requirements-ml.txt
python -m detection.train --model general --synthetic --out data/models
python -m detection.train --model hospice --synthetic --out data/models
```

Public-file example, after you place the downloads under `data/raw/`:

```bash
python -m detection.train --model general \
  --claims data/raw/medicaid-provider-spending.csv \
  --nppes data/raw/npidata_pfile.csv \
  --leie data/raw/UPDATED.csv \
  --out data/models
```

Score and export a public HHS CSV with `--input`. The live file headers include `TOTAL_PATIENTS` and `TOTAL_CLAIM_LINES`. `--input` also accepts the legacy names `TOTAL_UNIQUE_BENEFICIARIES` and `TOTAL_CLAIMS`, and the normalized names `npi`, `hcpcs_code`, `claim_month`, `benes`, `claims`, and `paid`. Point `--input` at the unzipped CSV, not the ZIP.

```bash
python -m detection.cli score --kind general --model data/models/medicaid_v29.ubj \
  --input data/raw/medicaid-provider-spending.csv \
  --out data/leads.json --format json
python -m detection.cli export --format csv --input data/leads.json --out data/leads.csv
```

`score --input` reads the public claim rows. `export --input` expects the scored lead JSON or CSV from that score step, not the raw HHS file. You can also write the spreadsheet in the score command with `--out data/leads.csv --format csv`. Hospice scoring uses `--kind hospice --model data/models/hospice_v29_clean.ubj` with the same `--input` path. A smaller CSV extract with the same live headers works with these commands. The national file is large; keep it under git-ignored `data/raw/`.

See [requirements.txt](../requirements.txt) for the core install (PyYAML) and [requirements-ml.txt](../requirements-ml.txt) for the detection extras. The review UI keeps its own requirements in [ui/requirements.txt](../ui/requirements.txt).

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.
