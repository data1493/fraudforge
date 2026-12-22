"""Detection pipeline, native models, synthetic train/score, and lead export.

These checks code against the detection contract. They fail in a worktree that
does not yet have the engine modules or the 14 billing-code YAML files.
"""

from __future__ import annotations

import ast
import csv
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / "config" / "fraud_types"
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
SYNTHETIC_NPI = re.compile(r"^0000000\d{3}$")
PLAIN_NPI = re.compile(r"(?<!\d)(\d{10})(?!\d)")
FORBIDDEN_TERMS = (
    "/Volumes",
    "/Users",
    ".pkl",
    ".pickle",
    ".pt",
    ".pth",
    ".db",
    ".duckdb",
    "pickle",
    "sqlite",
)
EXCLUDED_FEATURE = "enforcement_status"
NATIVE_SUFFIXES = (".json", ".ubj")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _first_callable(module: Any, names: Sequence[str]) -> Callable[..., Any] | None:
    for name in names:
        value = getattr(module, name, None)
        if callable(value):
            return value
    return None


def _call_flex(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args, **kwargs)
    params = signature.parameters
    if any(item.kind == inspect.Parameter.VAR_KEYWORD for item in params.values()):
        return fn(*args, **kwargs)
    accepted = {
        key: value
        for key, value in kwargs.items()
        if key in params
        and params[key].kind
        in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    try:
        return fn(*args, **accepted)
    except TypeError:
        try:
            return fn(*args)
        except TypeError:
            return fn(**accepted)


def _as_records(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, Mapping):
        for key in ("leads", "rows", "records", "results", "scores", "data"):
            if key in payload:
                return _as_records(payload[key])
        return [dict(payload)]
    if hasattr(payload, "to_dict") and hasattr(payload, "columns"):
        return [dict(row) for row in payload.to_dict(orient="records")]
    if isinstance(payload, Iterable) and not isinstance(payload, (str, bytes)):
        rows: list[dict[str, Any]] = []
        for item in payload:
            if isinstance(item, Mapping):
                rows.append(dict(item))
            else:
                rows.append({"value": item})
        return rows
    raise AssertionError(f"could not read rows from {type(payload)!r}")


def _npi_of(row: Mapping[str, Any]) -> str:
    for key in ("npi", "NPI", "billing_provider_npi", "provider_npi"):
        value = row.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text.isdigit():
            return text.zfill(10)
        if text:
            return text
    return ""


def _feature_names(kind: str) -> list[str]:
    from detection.ml_features import feature_columns_for
    from detection.ml_classifier import FEATURE_COLS, HOSPICE_FEATURE_COLS

    names = list(feature_columns_for(kind))
    declared = HOSPICE_FEATURE_COLS if kind == "hospice" else FEATURE_COLS
    assert names
    assert list(declared) == names or set(declared) == set(names)
    return names


def _synthetic_rows(kind: str) -> list[dict[str, Any]]:
    from detection import synthetic_sample

    if kind == "hospice":
        rows = synthetic_sample.hospice_rows()
    else:
        rows = synthetic_sample.medicaid_rows()
    records = _as_records(rows)
    assert records, f"synthetic {kind} rows must not be empty"
    return records


def _load_model(path: Path) -> Any:
    from detection.ml_classifier import load_model

    return load_model(path)


def _score(model: Any, rows: Sequence[Mapping[str, Any]], kind: str) -> list[dict[str, Any]]:
    from detection.cli import score_rows

    return score_rows(model, rows, kind=kind)


def _train(kind: str, rows: Sequence[Mapping[str, Any]], dest: Path) -> Path:
    from detection.cli import train_model

    written = train_model(kind, rows=rows, out=dest, synthetic=False)
    assert written.is_file()
    return written


def test_fourteen_scrubbed_yamls_parse_with_zero_forbidden_terms() -> None:
    assert PROFILES.is_dir(), "config/fraud_types/ must exist"
    found = sorted(path.stem for path in PROFILES.glob("*.yaml"))
    assert found == sorted(PROFILE_NAMES)
    for name in PROFILE_NAMES:
        path = PROFILES / f"{name}.yaml"
        text = _read(path)
        parsed = yaml.safe_load(text)
        assert isinstance(parsed, dict), name
        assert parsed.get("name") in {name, None} or parsed.get("name") == name
        lowered = text.lower()
        hits = [term for term in FORBIDDEN_TERMS if term.lower() in lowered]
        assert hits == [], f"{name}.yaml contains forbidden terms: {hits}"
        for match in PLAIN_NPI.finditer(text):
            npi = match.group(1)
            assert SYNTHETIC_NPI.match(npi), f"{name}.yaml has non-synthetic NPI {npi}"
        codes = parsed.get("hcpcs_codes") or parsed.get("billing_codes") or parsed.get("codes")
        assert codes, f"{name}.yaml must list billing codes"


def test_pkl_loading_is_rejected(tmp_path: Path) -> None:
    from detection.ml_classifier import load_model

    pickle_path = tmp_path / "model.pkl"
    pickle_path.write_bytes(b"not-a-native-model")
    with pytest.raises(Exception) as caught:
        load_model(pickle_path)
    message = str(caught.value).lower()
    assert any(token in message for token in (".pkl", "pickle", "json", "ubj", "native", "reject"))

    cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "detection.cli",
            "score",
            "--kind",
            "general",
            "--model",
            str(pickle_path),
            "--synthetic",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert cli.returncode != 0
    combined = (cli.stdout + cli.stderr).lower()
    assert "pkl" in combined or "pickle" in combined or "json" in combined


@pytest.mark.parametrize("kind", ("general", "hospice"))
@pytest.mark.parametrize("suffix", NATIVE_SUFFIXES)
def test_synthetic_train_export_load_score_and_lead_export(
    tmp_path: Path, kind: str, suffix: str
) -> None:
    pytest.importorskip("xgboost")
    rows = _synthetic_rows(kind)
    npis = [_npi_of(row) for row in rows]
    assert npis
    assert all(SYNTHETIC_NPI.match(npi) for npi in npis if npi)

    model_path = tmp_path / f"{kind}{suffix}"
    written = _train(kind, rows, model_path)
    assert written.suffix.lower() in NATIVE_SUFFIXES
    loaded = _load_model(written)
    scored = _score(loaded, rows, kind)
    assert scored

    from detection.cli import export_leads, rank_leads

    ranked = rank_leads(scored, kind=kind, profile="hospice" if kind == "hospice" else "dme")
    assert ranked[0]["rank"] == 1
    assert ranked[0]["label"] == "review lead"
    csv_path = export_leads(ranked, tmp_path / f"{kind}-leads.csv", fmt="csv")
    json_path = export_leads(ranked, tmp_path / f"{kind}-leads.json", fmt="json")
    with csv_path.open(encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert csv_rows
    assert list(csv_rows[0].keys()) == ["rank", "npi", "score", "profile", "kind", "label"]
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["schema"] == "fraudforge.detection.leads.v0"
    assert payload["count"] == len(ranked)
    assert payload["leads"][0]["npi"]


@pytest.mark.parametrize("kind", ("general", "hospice"))
def test_enforcement_status_is_excluded_from_features(kind: str) -> None:
    names = _feature_names(kind)
    assert names, "feature columns must be declared for General and Hospice models"
    assert EXCLUDED_FEATURE not in names
    from detection.ml_features import (
        GENERAL_FEATURE_COLS,
        HOSPICE_FEATURE_COLS,
        assert_training_features_exclude_label_sources,
    )

    declared = HOSPICE_FEATURE_COLS if kind == "hospice" else GENERAL_FEATURE_COLS
    assert EXCLUDED_FEATURE not in declared
    assert_training_features_exclude_label_sources(declared)
    rows = _synthetic_rows(kind)
    assert rows
    from detection.cli import feature_columns

    cli_names = feature_columns(kind)
    assert cli_names
    assert EXCLUDED_FEATURE not in cli_names


def test_cli_lists_billing_code_configs() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "detection.cli", "list", "--json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(PROFILE_NAMES) <= set(payload["profiles"])


def test_cli_module_has_no_pickle_loader() -> None:
    source = _read(ROOT / "detection" / "cli.py")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "pickle" not in imported
    assert ".pkl" in source


def test_ui_detection_hook_falls_back_without_ml_extras(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FRAUDFORGE_WORKSPACE", str(tmp_path / "workspace"))
    from ui.kernel import detection_export, detection_score, detection_status

    status = detection_status()
    scored = detection_score(profile="hospice", kind="hospice", synthetic=True)
    exported = detection_export(fmt="csv")
    assert status["train_enabled"] is False
    assert scored["train_enabled"] is False
    assert scored["promote"] is False
    if not status.get("ml_ready"):
        assert scored["ok"] is False
        assert scored["scored"] is False
        helper = (scored.get("error") or "") + " " + (scored.get("display") or {}).get("helper", "")
        assert "requirements-ml.txt" in helper or "not available" in helper
        assert exported["ok"] is False
    html = _read(ROOT / "ui" / "static" / "index.html")
    js = _read(ROOT / "ui" / "static" / "app.js")
    assert "Export CSV" in html
    assert "Export JSON" in html
    assert "/api/detection/score" in js
    assert "/api/detection/export" in js
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from ui.server import app

    client = TestClient(app, base_url="http://127.0.0.1:8765")
    assert client.post("/api/send", json={"explicit_approval": True}).status_code == 404
    assert client.post("/api/commercial/send", json={}).status_code == 404
    exported_csv = client.post("/api/detection/export", json={"format": "csv"})
    exported_json = client.post("/api/detection/export", json={"format": "json"})
    assert exported_csv.status_code == 200
    assert exported_json.status_code == 200
    if scored.get("ok"):
        assert exported_csv.json()["ok"] is True
        assert exported_csv.json()["format"] == "csv"
        assert exported_json.json()["ok"] is True
        payload = json.loads(exported_json.json()["body"])
        assert payload["schema"] == "fraudforge.detection.leads.v0"
