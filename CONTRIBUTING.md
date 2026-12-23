# Contributing

FraudForge is a detection, scoring, and lead-export toolkit. Results are leads for review, not findings of fraud. Never report anyone based only on this tool.

## Add a billing-code profile

A new profile is not complete until all three of these land together:

1. **YAML** under [`config/fraud_types/`](config/fraud_types/). Copy an existing file such as [`config/fraud_types/dme.yaml`](config/fraud_types/dme.yaml). The file stem is the profile name (`dme.yaml` → `dme`). Keep `name`, `hcpcs_codes`, and the other keys the current profiles already use. Use only synthetic NPIs in `0000000000`–`0000000999` if a fixture needs an identifier.
2. **`PROFILE_NAMES`** in [`detection/cli.py`](detection/cli.py). `scan --profile` accepts only names in that tuple. Dropping a YAML into `config/fraud_types/` is not enough: add the same stem to `PROFILE_NAMES`.
3. **Tests.** Update the profile lists and YAML checks in the detection tests (including `PROFILE_NAMES` in [`tests/test_detection_pipeline.py`](tests/test_detection_pipeline.py)) so `list` and `scan` still agree with the files on disk.

Then run:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-ml.txt -r ui/requirements.txt -r requirements-dev.txt
python -m detection.cli list
python -m detection.cli scan --profile YOUR_PROFILE --synthetic
pytest
```

`list` should print the new name with the other profiles. Keep real claims, registries, and model weights outside git.

Results are leads for review, not findings of fraud. Never report anyone based only on this tool.
