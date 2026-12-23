"""Cold-start scoring, HHS headers, incompatible models, and pickle refusal."""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path("/cursor/stores/self/artifacts")
MEDICAID_MODEL = Path(
    os.environ.get("FRAUDFORGE_MEDICAID_V29", ARTIFACTS / "medicaid_v29.ubj")
)
HOSPICE_MODEL = Path(
    os.environ.get("FRAUDFORGE_HOSPICE_V29", ARTIFACTS / "hospice_v29_clean.ubj")
)
MEDICAID_SIDECAR = Path(
    os.environ.get("FRAUDFORGE_MEDICAID_V29_META", ARTIFACTS / "medicaid_v29_meta.json")
)
HOSPICE_SIDECAR = Path(
    os.environ.get(
        "FRAUDFORGE_HOSPICE_V29_META", ARTIFACTS / "hospice_v29_clean_meta.json"
    )
)
INCOMPATIBLE_LINE = (
    "Incompatible model {name}: booster expects {n} features [{first}, ..., {last}]; "
    "this tree cannot build that matrix. Use a matching .meta.json sidecar or a "
    "model trained by this tree."
)
PROFILE_NAMES = (
    "aba",
    "ambulance_fraud",
    "behavioral",
    "behavioral_mill",
    "day_hab",
    "dialysis",
    "dme",
    "fqhc",
    "genetic",
    "home_health",
    "hospice",
    "nemt_transport",
    "specialty_drug",
    "telehealth",
)


def _cli(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "detection.cli", *args],
        cwd=cwd or ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _require_release_models() -> None:
    missing = [
        str(path)
        for path in (MEDICAID_MODEL, HOSPICE_MODEL)
        if not path.is_file()
    ]
    if missing:
        pytest.skip("release boosters are not available: " + ", ".join(missing))


def _copy_model(src: Path, dest_dir: Path, sidecar: Path | None = None) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    if sidecar is not None:
        shutil.copy2(sidecar, dest.with_name(dest.stem + ".meta.json"))
    return dest


def _assert_populated_leads(payload: dict, *, min_count: int = 1) -> None:
    leads = payload["leads"]
    assert payload["count"] == len(leads)
    assert payload["count"] >= min_count
    for row in leads:
        assert str(row.get("npi") or "").strip(), row
        assert str(row.get("profile") or "").strip(), row
        assert str(row.get("kind") or "").strip(), row


def _write_hhs_csv(path: Path, *, live: bool) -> Path:
    if live:
        fieldnames = [
            "BILLING_PROVIDER_NPI_NUM",
            "SERVICING_PROVIDER_NPI_NUM",
            "HCPCS_CODE",
            "CLAIM_FROM_MONTH",
            "TOTAL_PATIENTS",
            "TOTAL_CLAIM_LINES",
            "TOTAL_PAID",
        ]
        benes_key, claims_key = "TOTAL_PATIENTS", "TOTAL_CLAIM_LINES"
    else:
        fieldnames = [
            "BILLING_PROVIDER_NPI_NUM",
            "SERVICING_PROVIDER_NPI_NUM",
            "HCPCS_CODE",
            "CLAIM_FROM_MONTH",
            "TOTAL_UNIQUE_BENEFICIARIES",
            "TOTAL_CLAIMS",
            "TOTAL_PAID",
        ]
        benes_key, claims_key = "TOTAL_UNIQUE_BENEFICIARIES", "TOTAL_CLAIMS"
    rows = []
    for index, npi in enumerate(("0000000101", "0000000102", "0000000103")):
        for month in ("2024-01", "2024-02", "2024-03", "2024-04"):
            rows.append(
                {
                    "BILLING_PROVIDER_NPI_NUM": npi,
                    "SERVICING_PROVIDER_NPI_NUM": npi,
                    "HCPCS_CODE": "E1390" if index < 2 else "99213",
                    "CLAIM_FROM_MONTH": month,
                    benes_key: 12 + index,
                    claims_key: 20 + index * 3,
                    "TOTAL_PAID": 1500 + index * 250 + int(month[-2:]) * 10,
                }
            )
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_live_and_legacy_normalize_prefers_live_counts() -> None:
    pytest.importorskip("pandas")
    import pandas as pd

    from detection.fraud_scanner import normalize_claims
    from detection.hospice_metrics import _claims_view

    live = pd.DataFrame(
        [
            {
                "BILLING_PROVIDER_NPI_NUM": "0000000101",
                "HCPCS_CODE": "0659",
                "CLAIM_FROM_MONTH": "2024-01",
                "TOTAL_PATIENTS": 18,
                "TOTAL_CLAIM_LINES": 22,
                "TOTAL_UNIQUE_BENEFICIARIES": 1,
                "TOTAL_CLAIMS": 1,
                "TOTAL_PAID": 900.0,
            }
        ]
    )
    scanned = normalize_claims(live)
    assert int(scanned.loc[0, "benes"]) == 18
    assert int(scanned.loc[0, "claims"]) == 22
    hospice = _claims_view(live)
    assert float(hospice.loc[0, "benes"]) == 18
    assert float(hospice.loc[0, "claims"]) == 22

    legacy = pd.DataFrame(
        [
            {
                "BILLING_PROVIDER_NPI_NUM": "0000000101",
                "HCPCS_CODE": "0650",
                "CLAIM_FROM_MONTH": "2024-02",
                "TOTAL_UNIQUE_BENEFICIARIES": 14,
                "TOTAL_CLAIMS": 16,
                "TOTAL_PAID": 400.0,
            }
        ]
    )
    scanned_legacy = normalize_claims(legacy)
    assert int(scanned_legacy.loc[0, "benes"]) == 14
    assert int(scanned_legacy.loc[0, "claims"]) == 16


@pytest.mark.parametrize("live", (True, False))
def test_scan_and_score_hhs_headers_populate_lead_fields(tmp_path: Path, live: bool) -> None:
    pytest.importorskip("xgboost")
    csv_path = _write_hhs_csv(tmp_path / ("live.csv" if live else "legacy.csv"), live=live)
    scan = _cli(["scan", "--profile", "dme", "--input", str(csv_path), "--json"])
    assert scan.returncode == 0, scan.stderr
    scan_payload = json.loads(scan.stdout)
    _assert_populated_leads(scan_payload)
    assert all(row["kind"] for row in scan_payload["leads"])
    assert all(row["profile"] == "dme" for row in scan_payload["leads"])

    model_path = tmp_path / "general.json"
    trained = _cli(
        [
            "train",
            "--kind",
            "general",
            "--synthetic",
            "--out",
            str(model_path),
        ]
    )
    assert trained.returncode == 0, trained.stderr
    scored = _cli(
        [
            "score",
            "--kind",
            "general",
            "--model",
            str(model_path),
            "--input",
            str(csv_path),
            "--json",
        ]
    )
    assert scored.returncode == 0, scored.stderr
    score_payload = json.loads(scored.stdout)
    _assert_populated_leads(score_payload)
    csv_out = tmp_path / "leads.csv"
    json_out = tmp_path / "leads.json"
    exported_csv = _cli(
        [
            "score",
            "--kind",
            "general",
            "--model",
            str(model_path),
            "--input",
            str(csv_path),
            "--out",
            str(csv_out),
            "--format",
            "csv",
        ]
    )
    exported_json = _cli(
        [
            "score",
            "--kind",
            "general",
            "--model",
            str(model_path),
            "--input",
            str(csv_path),
            "--out",
            str(json_out),
            "--format",
            "json",
        ]
    )
    assert exported_csv.returncode == 0, exported_csv.stderr
    assert exported_json.returncode == 0, exported_json.stderr
    with csv_out.open(encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert csv_rows
    for row in csv_rows:
        assert row["npi"]
        assert row["profile"]
        assert row["kind"]
    exported = json.loads(json_out.read_text(encoding="utf-8"))
    _assert_populated_leads(exported)


def test_missing_sidecar_uses_booster_names_not_thirty_col_list(tmp_path: Path) -> None:
    pytest.importorskip("xgboost")
    _require_release_models()
    from detection.ml_classifier import FEATURE_COLS, load_model

    model = _copy_model(MEDICAID_MODEL, tmp_path / "nosidecar")
    assert not model.with_name(model.stem + ".meta.json").exists()
    bundle = load_model(model)
    assert bundle["features"] != list(FEATURE_COLS)
    assert len(bundle["features"]) == 21
    assert bundle["features"][0] == "total_paid"
    assert bundle["features"][-1] == "gip_duration_fraud_signal"


@pytest.mark.parametrize(
    ("kind", "model_src", "sidecar_src", "n_features"),
    (
        ("general", MEDICAID_MODEL, MEDICAID_SIDECAR, 21),
        ("hospice", HOSPICE_MODEL, HOSPICE_SIDECAR, 40),
    ),
)
def test_release_models_score_with_and_without_sidecar(
    tmp_path: Path,
    kind: str,
    model_src: Path,
    sidecar_src: Path,
    n_features: int,
) -> None:
    pytest.importorskip("xgboost")
    _require_release_models()
    if not sidecar_src.is_file():
        pytest.skip(f"sidecar missing: {sidecar_src}")

    bare = _copy_model(model_src, tmp_path / f"{kind}-bare")
    with_meta = _copy_model(model_src, tmp_path / f"{kind}-meta", sidecar=sidecar_src)
    from detection.ml_classifier import load_model

    for path in (bare, with_meta):
        bundle = load_model(path)
        assert len(bundle["features"]) == n_features
        scored = _cli(
            ["score", "--kind", kind, "--model", str(path), "--synthetic", "--json"]
        )
        assert scored.returncode == 0, scored.stderr
        assert "Traceback" not in scored.stderr
        assert "Feature shape mismatch" not in (scored.stdout + scored.stderr)
        payload = json.loads(scored.stdout)
        _assert_populated_leads(payload)


def test_sidecar_feature_names_key_is_accepted(tmp_path: Path) -> None:
    pytest.importorskip("xgboost")
    _require_release_models()
    if not MEDICAID_SIDECAR.is_file():
        pytest.skip("medicaid sidecar missing")
    model = _copy_model(MEDICAID_MODEL, tmp_path / "feature-names", sidecar=MEDICAID_SIDECAR)
    meta_path = model.with_name(model.stem + ".meta.json")
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    assert "feature_names" in payload
    from detection.ml_classifier import load_model

    bundle = load_model(model)
    assert bundle["features"] == payload["feature_names"]


def test_incompatible_model_exits_2_with_clean_stderr(tmp_path: Path) -> None:
    pytest.importorskip("xgboost")
    import numpy as np
    from xgboost import XGBClassifier

    model = XGBClassifier(n_estimators=2, max_depth=1, n_jobs=1, random_state=0)
    features = np.array([[0.0, 1.0], [1.0, 0.0], [0.2, 0.8], [0.9, 0.1]])
    labels = np.array([0, 1, 0, 1])
    model.fit(features, labels)
    model.get_booster().feature_names = ["not_a_feature", "also_unknown"]
    path = tmp_path / "alien.ubj"
    model.save_model(str(path))

    result = _cli(["score", "--kind", "general", "--model", str(path), "--synthetic"])
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    expected = INCOMPATIBLE_LINE.format(
        name="alien.ubj",
        n=2,
        first="not_a_feature",
        last="also_unknown",
    )
    assert result.stderr.strip() == expected


def test_sidecar_booster_mismatch_exits_2(tmp_path: Path) -> None:
    pytest.importorskip("xgboost")
    model_path = tmp_path / "general.json"
    trained = _cli(
        ["train", "--kind", "general", "--synthetic", "--out", str(model_path)]
    )
    assert trained.returncode == 0, trained.stderr
    meta_path = model_path.with_name(model_path.stem + ".meta.json")
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    payload["features"] = list(payload["features"]) + ["not_a_feature"]
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    result = _cli(
        ["score", "--kind", "general", "--model", str(model_path), "--synthetic"]
    )
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert result.stderr.startswith("Incompatible model general.json:")
    assert "this tree cannot build that matrix" in result.stderr


def test_pkl_loading_is_rejected_with_exit_2(tmp_path: Path) -> None:
    from detection.ml_classifier import load_model

    pickle_path = tmp_path / "model.pkl"
    pickle_path.write_bytes(b"not-a-native-model")
    with pytest.raises(Exception) as caught:
        load_model(pickle_path)
    message = str(caught.value).lower()
    assert any(token in message for token in (".pkl", "pickle", "json", "ubj", "native", "reject"))

    scored = _cli(
        ["score", "--kind", "general", "--model", str(pickle_path), "--synthetic"]
    )
    assert scored.returncode == 2
    combined = (scored.stdout + scored.stderr).lower()
    assert "pkl" in combined or "pickle" in combined

    trained = _cli(
        ["train", "--kind", "general", "--synthetic", "--out", str(pickle_path)]
    )
    assert trained.returncode == 2
    trained_text = (trained.stdout + trained.stderr).lower()
    assert "pkl" in trained_text or "pickle" in trained_text


def test_enforcement_status_stays_out_of_feature_lists() -> None:
    from detection.ml_features import (
        GENERAL_FEATURE_COLS,
        HOSPICE_FEATURE_COLS,
        buildable_feature_names,
        feature_columns_for,
    )

    for kind in ("general", "hospice"):
        names = feature_columns_for(kind)
        assert "enforcement_status" not in names
    assert "enforcement_status" not in GENERAL_FEATURE_COLS
    assert "enforcement_status" not in HOSPICE_FEATURE_COLS
    assert "enforcement_status" not in buildable_feature_names()


@pytest.mark.parametrize("live", (True, False))
def test_tiny_public_extract_train_exits_without_traceback(
    tmp_path: Path, live: bool
) -> None:
    pytest.importorskip("xgboost")
    csv_path = _write_hhs_csv(
        tmp_path / ("tiny-live.csv" if live else "tiny-legacy.csv"),
        live=live,
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "detection.train",
            "--model",
            "general",
            "--claims",
            str(csv_path),
            "--out",
            str(tmp_path / "models"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "Traceback" not in result.stdout
    assert result.stderr.strip() == (
        "Training needs both classes; got positive=0, negative=2"
    )


def test_cli_lists_fourteen_profiles() -> None:
    result = _cli(["list", "--json"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(PROFILE_NAMES) <= set(payload["profiles"])
    assert payload["count"] == 14
