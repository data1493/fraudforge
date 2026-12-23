"""Detection CLI: list billing-code profiles, scan, train, score, export.

Run from the repo root::

    python -m detection.cli list
    python -m detection.cli scan --profile hospice --synthetic
    python -m detection.cli train --kind general --synthetic --out /tmp/general.json
    python -m detection.cli score --kind hospice --model /tmp/hospice.ubj --synthetic
    python -m detection.cli export --format csv --out /tmp/leads.csv
    python -m detection.cli score --kind general --model data/models/medicaid_v29.ubj --synthetic
    python -m detection.cli score --kind hospice --model data/models/hospice_v29_clean.ubj --synthetic

Native XGBoost files only (``.json`` / ``.ubj``). Pickle models are rejected.
Do not commit model weights. Optional GitHub Release assets are
``medicaid_v29.ubj`` and ``hospice_v29_clean.ubj``; train locally with
``python -m detection.train``. Lead export is CSV or JSON only.
Synthetic NPIs stay in ``0000000000``–``0000000999``. Ranked leads are review
aids, not findings.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import importlib.util
import inspect
import io
import json
import sys
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

PROFILE_NAMES: tuple[str, ...] = (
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

NATIVE_SUFFIXES = frozenset({".json", ".ubj"})
REJECTED_SUFFIXES = frozenset({".pkl", ".pickle", ".pt", ".pth", ".db", ".duckdb"})
KIND_ALIASES = {
    "general": "general",
    "medicaid": "general",
    "hospice": "hospice",
}
ML_MISSING = (
    "Install requirements-ml.txt to train or score XGBoost models. "
    "Core listing, scanning, and export still run without those extras."
)
ENGINE_MISSING = (
    "Detection engine modules are not available yet. "
    "Expected detection.pipeline, detection.fraud_scanner, "
    "detection.ml_classifier, detection.train, and detection.synthetic_sample."
)
LEAD_FIELDS = ("rank", "npi", "score", "profile", "kind", "label")
EXCLUDED_FEATURE = "enforcement_status"

_LIST_NAMES = (
    "list_profiles",
    "list_billing_profiles",
    "list_configs",
    "available_profiles",
    "profile_names",
)
_LOAD_NAMES = (
    "load_profile",
    "load_billing_profile",
    "load_config",
    "read_profile",
    "get_profile",
)
_SCAN_NAMES = (
    "scan",
    "scan_profile",
    "scan_billing_profile",
    "scan_rows",
    "run_scan",
)
_SAMPLE_GENERAL = (
    "medicaid_rows",
    "general_rows",
    "synthetic_medicaid",
    "synthetic_general",
    "medicaid_sample",
    "general_sample",
)
_SAMPLE_HOSPICE = (
    "hospice_rows",
    "synthetic_hospice",
    "hospice_sample",
)
_SAMPLE_KIND = ("rows", "sample", "synthetic_rows", "load_sample")
_TRAIN_NAMES = ("train", "train_model", "fit", "train_kind")
_TRAIN_GENERAL = ("train_general", "train_medicaid")
_TRAIN_HOSPICE = ("train_hospice",)
_LOAD_MODEL_NAMES = ("load_model", "load", "load_native_model", "load_classifier")
_SCORE_NAMES = (
    "score",
    "score_rows",
    "predict",
    "predict_rows",
    "predict_fraud_probability",
)
_FEATURE_ATTRS = (
    "FEATURE_COLS",
    "FEATURE_COLUMNS",
    "feature_columns",
    "GENERAL_FEATURES",
    "HOSPICE_FEATURES",
    "MODEL_FEATURES",
)


class CliError(Exception):
    """User-facing CLI failure."""


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def profiles_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / "config" / "fraud_types"


def ml_requirements_ready() -> bool:
    """True when the XGBoost extras import. Does not load a model."""
    try:
        importlib.import_module("xgboost")
        importlib.import_module("sklearn")
        importlib.import_module("pandas")
        importlib.import_module("numpy")
    except ImportError:
        return False
    return True


def engine_ready() -> bool:
    needed = (
        "detection.pipeline",
        "detection.fraud_scanner",
        "detection.ml_classifier",
        "detection.train",
        "detection.synthetic_sample",
    )
    try:
        for name in needed:
            importlib.import_module(name)
    except ImportError:
        return False
    return True


def _import_optional(name: str) -> Any | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        pass
    if not name.startswith("detection."):
        return None
    module_file = repo_root() / "detection" / (name.split(".", 1)[1] + ".py")
    if not module_file.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location(name, module_file)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        return None


def _first_callable(module: Any, names: Sequence[str]) -> Callable[..., Any] | None:
    if module is None:
        return None
    for name in names:
        value = getattr(module, name, None)
        if callable(value):
            return value
    return None


def _call_flex(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call ``fn`` with kwargs it accepts; drop extras the signature rejects."""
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
    positional = [
        item
        for item in params.values()
        if item.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    if args and len(positional) >= len(args):
        try:
            return fn(*args, **accepted)
        except TypeError:
            pass
    try:
        return fn(*args, **accepted)
    except TypeError:
        try:
            return fn(*args)
        except TypeError:
            if kwargs:
                return fn(**accepted)
            raise


def _as_records(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, Mapping):
        for key in ("leads", "rows", "records", "results", "scores", "data"):
            if key in payload:
                return _as_records(payload[key])
        return [dict(payload)]
    if hasattr(payload, "to_dict") and hasattr(payload, "columns"):
        records = payload.to_dict(orient="records")
        return [dict(row) for row in records]
    if isinstance(payload, (str, bytes)):
        raise CliError("Expected tabular rows, not text.")
    if isinstance(payload, Iterable):
        rows: list[dict[str, Any]] = []
        for item in payload:
            if isinstance(item, Mapping):
                rows.append(dict(item))
            else:
                rows.append({"value": item})
        return rows
    raise CliError("Could not read rows from the detection engine.")


def _npi_of(row: Mapping[str, Any]) -> str:
    for key in (
        "npi",
        "NPI",
        "BILLING_PROVIDER_NPI_NUM",
        "billing_provider_npi",
        "provider_npi",
    ):
        value = row.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text.zfill(10) if text.isdigit() else text
    return ""


_INPUT_FIELD_SOURCES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("npi", ("npi", "NPI", "BILLING_PROVIDER_NPI_NUM")),
    ("servicing_npi", ("servicing_npi", "SERVICING_PROVIDER_NPI_NUM")),
    ("hcpcs_code", ("hcpcs_code", "HCPCS_CODE", "HCPCS_Code")),
    ("claim_month", ("claim_month", "CLAIM_FROM_MONTH", "year_month")),
    ("benes", ("benes", "TOTAL_PATIENTS", "TOTAL_UNIQUE_BENEFICIARIES")),
    ("claims", ("claims", "TOTAL_CLAIM_LINES", "TOTAL_CLAIMS")),
    ("paid", ("paid", "TOTAL_PAID", "Total_Paid")),
)


def _normalize_input_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Map live and legacy HHS headers onto scanner names before scan/score."""
    normalized: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        for dest, sources in _INPUT_FIELD_SOURCES:
            current = item.get(dest)
            if current is not None and str(current).strip() != "":
                continue
            for source in sources:
                value = item.get(source)
                if value is None or str(value).strip() == "":
                    continue
                item[dest] = value
                break
        normalized.append(item)
    return normalized


def _kind_for_profile(profile: str | None, kind: str | None = None) -> str:
    if kind:
        resolved = KIND_ALIASES.get(str(kind).strip().lower())
        if resolved:
            return resolved
    if (profile or "").strip() == "hospice":
        return "hospice"
    return "general"


def _profile_for_kind(kind: str | None, profile: str | None = None) -> str:
    if profile:
        return str(profile)
    if (kind or "").strip().lower() == "hospice":
        return "hospice"
    return "general"


def _score_of(row: Mapping[str, Any]) -> float:
    for key in (
        "score",
        "ml_probability",
        "fraud_score",
        "probability",
        "risk",
        "rank_score",
        "combined_score",
        "pipeline_score",
        "pipeline_raw",
    ):
        value = row.get(key)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return 0.0


def rank_leads(
    rows: Sequence[Mapping[str, Any]],
    *,
    profile: str | None = None,
    kind: str | None = None,
) -> list[dict[str, Any]]:
    """Return neutral ranked lead rows. Highest score first."""
    ranked: list[dict[str, Any]] = []
    for row in rows:
        ranked.append(
            {
                "npi": _npi_of(row),
                "score": _score_of(row),
                "profile": str(row.get("profile") or profile or ""),
                "kind": str(row.get("kind") or kind or ""),
                "label": "review lead",
            }
        )
    ranked.sort(key=lambda item: (-float(item["score"]), item["npi"]))
    out: list[dict[str, Any]] = []
    for index, item in enumerate(ranked, start=1):
        out.append({"rank": index, **item})
    return out


def export_leads(
    leads: Sequence[Mapping[str, Any]],
    dest: Path | str,
    *,
    fmt: str = "csv",
) -> Path:
    """Write ranked leads as CSV or JSON. Neutral column names only."""
    path = Path(dest)
    kind = (fmt or path.suffix.lstrip(".") or "csv").strip().lower()
    if kind in {"json"}:
        kind = "json"
    elif kind in {"csv"}:
        kind = "csv"
    else:
        raise CliError("Export format must be csv or json.")
    path.parent.mkdir(parents=True, exist_ok=True)
    ranked = rank_leads(leads) if leads and "rank" not in leads[0] else [dict(row) for row in leads]
    if kind == "json":
        payload = {
            "schema": "fraudforge.detection.leads.v0",
            "count": len(ranked),
            "leads": ranked,
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LEAD_FIELDS), extrasaction="ignore")
        writer.writeheader()
        for row in ranked:
            writer.writerow({field: row.get(field, "") for field in LEAD_FIELDS})
    return path


def leads_as_csv(leads: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    ranked = rank_leads(leads) if leads and "rank" not in leads[0] else [dict(row) for row in leads]
    writer = csv.DictWriter(buffer, fieldnames=list(LEAD_FIELDS), extrasaction="ignore")
    writer.writeheader()
    for row in ranked:
        writer.writerow({field: row.get(field, "") for field in LEAD_FIELDS})
    return buffer.getvalue()


def leads_as_json(leads: Sequence[Mapping[str, Any]]) -> str:
    ranked = rank_leads(leads) if leads and "rank" not in leads[0] else [dict(row) for row in leads]
    payload = {
        "schema": "fraudforge.detection.leads.v0",
        "count": len(ranked),
        "leads": ranked,
    }
    return json.dumps(payload, indent=2) + "\n"


def _yaml_load(path: Path) -> dict[str, Any]:
    try:
        import yaml
    except ImportError as exc:
        raise CliError("PyYAML is required to read billing-code configs.") from exc
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise CliError(f"Billing-code config {path.name} did not parse as a mapping.")
    return data


def list_profiles(*, root: Path | None = None) -> list[str]:
    """List billing-code profile names from the engine or YAML files."""
    sample = _import_optional("detection.synthetic_sample")
    fn = _first_callable(sample, ("list_fraud_types",) + _LIST_NAMES)
    if fn is not None:
        listed = _call_flex(fn, config_dir=profiles_dir(root) if root else None)
        names = [str(item) for item in listed]
        if names:
            return names
    pipeline = _import_optional("detection.pipeline")
    scanner = _import_optional("detection.fraud_scanner")
    for module in (pipeline, scanner):
        fn = _first_callable(module, _LIST_NAMES)
        if fn is None:
            continue
        listed = _call_flex(fn)
        names = [str(item) for item in listed]
        if names:
            return names
    directory = profiles_dir(root)
    if directory.is_dir():
        names = sorted(path.stem for path in directory.glob("*.yaml"))
        if names:
            return names
    return list(PROFILE_NAMES)


def load_profile(name: str, *, root: Path | None = None) -> dict[str, Any]:
    stem = (name or "").strip()
    if not stem:
        raise CliError("A billing-code profile name is required.")
    sample = _import_optional("detection.synthetic_sample")
    loader = _first_callable(sample, ("load_fraud_type_configs",) + _LOAD_NAMES)
    if loader is not None:
        loaded = _call_flex(loader, config_dir=profiles_dir(root) if root else None)
        if isinstance(loaded, Mapping) and stem in loaded and isinstance(loaded[stem], Mapping):
            return dict(loaded[stem])
        if isinstance(loaded, Mapping) and loaded.get("name") == stem:
            return dict(loaded)
    pipeline = _import_optional("detection.pipeline")
    scanner = _import_optional("detection.fraud_scanner")
    for module in (pipeline, scanner):
        fn = _first_callable(module, _LOAD_NAMES)
        if fn is None:
            continue
        loaded = _call_flex(fn, stem, name=stem, profile=stem)
        if isinstance(loaded, Mapping):
            return dict(loaded)
    path = profiles_dir(root) / f"{stem}.yaml"
    if not path.is_file():
        raise CliError(f"Unknown billing-code profile: {stem}")
    return _yaml_load(path)


def _read_table(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in REJECTED_SUFFIXES:
        raise CliError(f"Refusing to read {suffix} input. Use CSV or JSON rows.")
    if suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        return _as_records(payload)
    if suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    raise CliError("User data must be a .csv or .json file.")


def synthetic_rows(kind: str) -> list[dict[str, Any]]:
    sample = _import_optional("detection.synthetic_sample")
    if sample is None:
        raise CliError(ENGINE_MISSING)
    resolved = KIND_ALIASES.get((kind or "general").strip().lower())
    if resolved is None:
        raise CliError("Kind must be general or hospice.")
    names = _SAMPLE_HOSPICE if resolved == "hospice" else _SAMPLE_GENERAL
    fn = _first_callable(sample, names)
    if fn is not None:
        return _as_records(_call_flex(fn))
    kind_fn = _first_callable(sample, _SAMPLE_KIND)
    if kind_fn is not None:
        return _as_records(_call_flex(kind_fn, resolved, kind=resolved))
    raise CliError("detection.synthetic_sample does not expose synthetic rows.")


def _profile_codes(profile: str, *, root: Path | None = None) -> set[str]:
    loaded = load_profile(profile, root=root)
    codes = loaded.get("hcpcs_codes") or loaded.get("billing_codes") or loaded.get("codes") or []
    return {str(code).strip().upper() for code in codes}


def _filter_profile_rows(
    profile: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    codes = _profile_codes(profile, root=root)
    filtered: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        code = str(item.get("hcpcs_code") or item.get("billing_code") or "").strip().upper()
        fraud_type = str(item.get("fraud_type") or item.get("profile") or "").strip()
        if code and codes and code in codes:
            filtered.append(item)
        elif fraud_type == profile:
            filtered.append(item)
        elif not code and not fraud_type:
            filtered.append(item)
    return filtered


def scan_rows(
    profile: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    load_profile(profile, root=root)
    kind = _kind_for_profile(profile)
    filtered = _filter_profile_rows(profile, _normalize_input_rows(rows), root=root)
    sample = _import_optional("detection.synthetic_sample")
    scan_fn = _first_callable(sample, ("scan_billing_codes",))
    if scan_fn is not None:
        _call_flex(scan_fn, filtered, claims=filtered, config_dir=profiles_dir(root) if root else None)
    scanner = _import_optional("detection.fraud_scanner")
    score_fn = _first_callable(scanner, ("score_claims", "compute_fraud_scores"))
    if score_fn is not None and ml_requirements_ready():
        pd = importlib.import_module("pandas")
        frame = pd.DataFrame(filtered)
        scored = _call_flex(score_fn, frame, claims=frame, df=frame)
        records = _as_records(scored)
        for record in records:
            record.setdefault("score", record.get("fraud_score", 0.0))
            record.setdefault("profile", profile)
            record.setdefault("kind", kind)
        return rank_leads(records, profile=profile, kind=kind)
    # Rank claim or provider rows without ML extras.
    by_npi: dict[str, dict[str, Any]] = {}
    for row in filtered:
        npi = _npi_of(row)
        current = by_npi.setdefault(
            npi,
            {"npi": npi, "score": 0.0, "profile": profile, "kind": kind, "paid": 0.0},
        )
        paid = row.get("paid", row.get("total_paid", row.get("score", 0.0)))
        try:
            current["paid"] = float(current["paid"]) + float(paid or 0.0)
        except (TypeError, ValueError):
            pass
        current["score"] = current["paid"]
    if by_npi:
        return rank_leads(list(by_npi.values()), profile=profile, kind=kind)
    pipeline = _import_optional("detection.pipeline")
    if pipeline is None and scanner is None and sample is None:
        raise CliError(ENGINE_MISSING)
    return rank_leads(filtered, profile=profile, kind=kind)


def _assert_native_model(path: Path) -> None:
    suffix = path.suffix.lower()
    if suffix in REJECTED_SUFFIXES or suffix == ".pkl":
        raise CliError(
            f"Pickle and database model files are rejected ({suffix}). "
            "Load a native .json or .ubj XGBoost model."
        )
    if suffix not in NATIVE_SUFFIXES:
        raise CliError("Model path must end with .json or .ubj.")


def _as_frame(rows: Sequence[Mapping[str, Any]] | Any) -> Any:
    pd = importlib.import_module("pandas")
    if hasattr(rows, "columns"):
        return rows
    return pd.DataFrame(list(rows))


def _training_frame(
    kind: str,
    rows: Sequence[Mapping[str, Any]] | None,
    *,
    synthetic: bool,
) -> Any:
    pd = importlib.import_module("pandas")
    features_mod = _import_optional("detection.ml_features")
    scanner = _import_optional("detection.fraud_scanner")
    sample = _import_optional("detection.synthetic_sample")
    if synthetic or rows is None:
        if features_mod is not None and scanner is not None and sample is not None:
            claims = features_mod.load_synthetic_claims()
            nppes = features_mod.load_synthetic_nppes()
            labels = features_mod.load_synthetic_labels()
            scored = scanner.score_claims(claims, nppes=nppes, min_claims=1, min_benes=0)
            training = features_mod.build_training_set(
                scored_df=scored,
                claims=claims,
                labels_df=labels,
                model_kind=kind,
            )
            if EXCLUDED_FEATURE in training.columns:
                training = training.drop(columns=[EXCLUDED_FEATURE])
            return training
        matrix_fn = _first_callable(sample, ("training_matrix",))
        if matrix_fn is not None:
            return pd.DataFrame(_call_flex(matrix_fn, kind, cohort=kind))
    if rows is None:
        raise CliError("Train needs --synthetic or --input rows.")
    if hasattr(rows, "columns"):
        frame = _as_frame(rows)
        if "hcpcs_code" not in getattr(frame, "columns", []):
            frame = _as_frame(_normalize_input_rows(_as_records(frame)))
    else:
        frame = _as_frame(_normalize_input_rows(rows))
    if features_mod is not None and scanner is not None and "hcpcs_code" in frame.columns:
        scored = scanner.score_claims(frame, min_claims=1, min_benes=0)
        labels = None
        if sample is not None:
            labels_fn = _first_callable(sample, ("load_labels",))
            if labels_fn is not None:
                labels = pd.DataFrame(_as_records(_call_flex(labels_fn)))
        training = features_mod.build_training_set(
            scored_df=scored,
            claims=frame,
            labels_df=labels,
            model_kind=kind,
        )
        if EXCLUDED_FEATURE in getattr(training, "columns", []):
            training = training.drop(columns=[EXCLUDED_FEATURE])
        return training
    if EXCLUDED_FEATURE in frame.columns:
        frame = frame.drop(columns=[EXCLUDED_FEATURE])
    return frame


def train_model(
    kind: str,
    *,
    rows: Sequence[Mapping[str, Any]] | None = None,
    out: Path | str,
    synthetic: bool = False,
) -> Path:
    if not ml_requirements_ready():
        raise CliError(ML_MISSING)
    resolved = KIND_ALIASES.get((kind or "").strip().lower())
    if resolved is None:
        raise CliError("Kind must be general or hospice.")
    dest = Path(out)
    _assert_native_model(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    classifier = _import_optional("detection.ml_classifier")
    train_fn = _first_callable(classifier, ("train_model",))
    if train_fn is not None:
        training = _training_frame(resolved, rows, synthetic=synthetic or rows is None)
        result = train_fn(
            training,
            model_kind=resolved,
            model_path=dest,
        )
        if dest.is_file():
            return dest
        if isinstance(result, Mapping) and result.get("model_path"):
            written = Path(result["model_path"])
            if written.is_file():
                return written
        raise CliError(f"Training finished but no model was written to {dest}.")
    train_mod = _import_optional("detection.train")
    if train_mod is None:
        raise CliError(ENGINE_MISSING)
    payload = list(rows) if rows is not None else (synthetic_rows(resolved) if synthetic else None)
    if payload is None:
        raise CliError("Train needs --synthetic or --input rows.")
    specific = _TRAIN_HOSPICE if resolved == "hospice" else _TRAIN_GENERAL
    fn = _first_callable(train_mod, specific) or _first_callable(train_mod, _TRAIN_NAMES)
    if fn is None:
        raise CliError("detection.train has no train entry point.")
    result = _call_flex(
        fn,
        resolved,
        payload,
        dest,
        kind=resolved,
        model=resolved,
        rows=payload,
        data=payload,
        out=dest,
        path=dest,
        output=dest,
        dest=dest,
    )
    if isinstance(result, (str, Path)) and Path(result).is_file():
        return Path(result)
    if dest.is_file():
        return dest
    if isinstance(result, Mapping):
        for key in ("path", "out", "model_path", "file"):
            value = result.get(key)
            if value and Path(value).is_file():
                return Path(value)
    raise CliError(f"Training finished but no model was written to {dest}.")


def load_model(path: Path | str) -> Any:
    model_path = Path(path)
    _assert_native_model(model_path)
    if not ml_requirements_ready():
        raise CliError(ML_MISSING)
    classifier = _import_optional("detection.ml_classifier")
    if classifier is None:
        raise CliError(ENGINE_MISSING)
    fn = _first_callable(classifier, _LOAD_MODEL_NAMES)
    if fn is None:
        raise CliError("detection.ml_classifier has no load_model entry point.")
    try:
        return fn(model_path)
    except Exception as exc:
        _reraise_incompatible(exc, model_path)
        raise


def _incompatible_error_types() -> tuple[type[BaseException], ...]:
    classifier = _import_optional("detection.ml_classifier")
    types: list[type[BaseException]] = []
    if classifier is not None:
        for name in ("IncompatibleModelError", "ModelFormatError"):
            value = getattr(classifier, name, None)
            if isinstance(value, type) and issubclass(value, BaseException):
                types.append(value)
    return tuple(types)


def _reraise_incompatible(exc: BaseException, model_path: Path | str | None = None) -> None:
    incompatible = _incompatible_error_types()
    if incompatible and isinstance(exc, incompatible):
        raise CliError(str(exc)) from exc
    text = str(exc)
    if "Incompatible model " in text or "Feature shape mismatch" in text:
        if "Incompatible model " in text:
            raise CliError(text) from exc
        basename = Path(model_path).name if model_path else "model"
        raise CliError(
            f"Incompatible model {basename}: booster expects unknown features "
            f"[, ..., ]; this tree cannot build that matrix. Use a matching "
            ".meta.json sidecar or a model trained by this tree."
        ) from exc


def _feature_frame_for_score(
    rows: Sequence[Mapping[str, Any]],
    *,
    kind: str | None,
) -> Any:
    normalized = _normalize_input_rows(rows) if not hasattr(rows, "columns") else rows
    frame = _as_frame(normalized)
    if "hcpcs_code" not in getattr(frame, "columns", []):
        frame = _as_frame(_normalize_input_rows(_as_records(frame)))
    scanner = _import_optional("detection.fraud_scanner")
    features_mod = _import_optional("detection.ml_features")
    if (
        scanner is not None
        and features_mod is not None
        and "hcpcs_code" in getattr(frame, "columns", [])
    ):
        scored = scanner.score_claims(frame, min_claims=1, min_benes=0)
        built = features_mod.build_features(scored, claims=frame)
        if kind == "hospice" and "fraud_type" in built.columns:
            hospice = built[built["fraud_type"] == "hospice"]
            if not hospice.empty:
                built = hospice
        return built
    if EXCLUDED_FEATURE in getattr(frame, "columns", []):
        frame = frame.drop(columns=[EXCLUDED_FEATURE])
    return frame


def score_rows(
    model: Any,
    rows: Sequence[Mapping[str, Any]],
    *,
    kind: str | None = None,
    profile: str | None = None,
) -> list[dict[str, Any]]:
    if not ml_requirements_ready():
        raise CliError(ML_MISSING)
    classifier = _import_optional("detection.ml_classifier")
    if classifier is None:
        raise CliError(ENGINE_MISSING)
    resolved_kind = _kind_for_profile(profile, kind)
    resolved_profile = _profile_for_kind(resolved_kind, profile)
    frame = _feature_frame_for_score(rows, kind=resolved_kind)
    predict = _first_callable(classifier, ("predict_fraud_probability",))
    model_path = None
    if isinstance(model, Mapping):
        model_path = model.get("path")
    elif isinstance(model, (str, Path)):
        model_path = model
    if predict is not None and model_path is not None:
        try:
            result = predict(frame, model_path)
        except Exception as exc:
            _reraise_incompatible(exc, model_path)
            raise
        records = _as_records(result)
        for record in records:
            record.setdefault("score", record.get("ml_probability", 0.0))
            record.setdefault("profile", resolved_profile)
            record.setdefault("kind", resolved_kind)
        return rank_leads(records, profile=resolved_profile, kind=resolved_kind)
    fn = _first_callable(classifier, _SCORE_NAMES)
    if fn is None:
        raise CliError("detection.ml_classifier has no score entry point.")
    result = _call_flex(
        fn,
        model,
        frame,
        model=model,
        rows=frame,
        data=frame,
        kind=resolved_kind,
    )
    return rank_leads(_as_records(result), profile=resolved_profile, kind=resolved_kind)


def feature_columns(kind: str | None = None) -> list[str]:
    """Feature names used for training/scoring. ``enforcement_status`` stays out."""
    features_mod = _import_optional("detection.ml_features")
    resolved = KIND_ALIASES.get((kind or "general").strip().lower(), "general")
    fn = _first_callable(features_mod, ("feature_columns_for",))
    if fn is not None:
        return [str(item) for item in fn(resolved) if str(item) != EXCLUDED_FEATURE]
    classifier = _import_optional("detection.ml_classifier")
    train_mod = _import_optional("detection.train")
    names: list[str] = []
    attr = "HOSPICE_FEATURE_COLS" if resolved == "hospice" else "FEATURE_COLS"
    for module in (classifier, features_mod, train_mod):
        if module is None:
            continue
        value = getattr(module, attr, None) or getattr(module, "FEATURE_COLS", None)
        if isinstance(value, (list, tuple)):
            names = [str(item) for item in value]
            break
        for fallback in _FEATURE_ATTRS:
            value = getattr(module, fallback, None)
            if callable(value):
                value = _call_flex(value, resolved, kind=resolved)
            if isinstance(value, Mapping) and resolved:
                value = value.get(resolved) or value.get(
                    KIND_ALIASES.get(resolved or "", ""), value
                )
            if isinstance(value, (list, tuple)):
                names = [str(item) for item in value]
                break
        if names:
            break
    return [name for name in names if name != EXCLUDED_FEATURE]


def score_with_model_path(
    model_path: Path | str,
    rows: Sequence[Mapping[str, Any]],
    *,
    kind: str | None = None,
    profile: str | None = None,
) -> list[dict[str, Any]]:
    loaded = load_model(model_path)
    return score_rows(loaded, rows, kind=kind, profile=profile)


def _print_json(payload: Any) -> None:
    sys.stdout.write(json.dumps(payload, indent=2, default=str) + "\n")


def _cmd_list(args: argparse.Namespace) -> int:
    names = list_profiles()
    payload = {
        "profiles": names,
        "count": len(names),
        "expected": list(PROFILE_NAMES),
    }
    if args.json:
        _print_json(payload)
    else:
        for name in names:
            print(name)
    return 0


def _rows_from_args(args: argparse.Namespace, *, default_kind: str) -> list[dict[str, Any]]:
    if getattr(args, "input", None):
        return _normalize_input_rows(_read_table(Path(args.input)))
    if getattr(args, "synthetic", False):
        kind = getattr(args, "kind", None) or default_kind
        if (getattr(args, "profile", None) or "") == "hospice":
            kind = "hospice"
        return synthetic_rows(kind)
    raise CliError("Provide --synthetic or --input CSV/JSON rows.")


def _cmd_scan(args: argparse.Namespace) -> int:
    profile = args.profile
    default_kind = "hospice" if profile == "hospice" else "general"
    rows = _rows_from_args(args, default_kind=default_kind)
    leads = scan_rows(profile, rows)
    if args.out:
        export_leads(leads, args.out, fmt=args.format)
    if args.json or not args.out:
        _print_json({"profile": profile, "count": len(leads), "leads": leads})
    return 0


def _cmd_train(args: argparse.Namespace) -> int:
    rows = None
    if args.input:
        rows = _normalize_input_rows(_read_table(Path(args.input)))
    path = train_model(args.kind, rows=rows, out=args.out, synthetic=args.synthetic)
    _print_json({"ok": True, "kind": KIND_ALIASES[args.kind], "model": str(path)})
    return 0


def _cmd_score(args: argparse.Namespace) -> int:
    default_kind = args.kind or "general"
    resolved_kind = KIND_ALIASES.get(default_kind, default_kind)
    rows = _rows_from_args(args, default_kind=default_kind)
    leads = score_with_model_path(
        args.model,
        rows,
        kind=resolved_kind,
        profile=_profile_for_kind(resolved_kind, args.profile),
    )
    if args.out:
        export_leads(leads, args.out, fmt=args.format)
    if args.json or not args.out:
        _print_json({"kind": default_kind, "count": len(leads), "leads": leads})
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    if args.input:
        leads = _read_table(Path(args.input))
    elif args.synthetic:
        profile = args.profile or "hospice"
        kind = "hospice" if profile == "hospice" else "general"
        leads = scan_rows(profile, synthetic_rows(kind))
    else:
        raise CliError("Export needs --input scored rows or --synthetic scan output.")
    path = export_leads(leads, args.out, fmt=args.format)
    _print_json({"ok": True, "format": args.format, "path": str(path), "count": len(leads)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m detection.cli",
        description=(
            "List billing-code configs, scan synthetic or user rows, "
            "train or score General/Hospice XGBoost models, and export ranked leads "
            "as CSV or JSON. Do not commit model weights. Optional GitHub Release "
            "assets: medicaid_v29.ubj and hospice_v29_clean.ubj. Train locally with "
            "python -m detection.train."
        ),
        epilog=(
            "GitHub Release assets: medicaid_v29.ubj (General/Medicaid) and "
            "hospice_v29_clean.ubj (Hospice). Download from "
            "https://github.com/data1493/fraudforge/releases and keep them out of git. "
            "Train with python -m detection.train. Lead export is CSV or JSON only."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    listed = sub.add_parser("list", help="List billing-code profile configs")
    listed.add_argument("--json", action="store_true", help="Print JSON")
    listed.set_defaults(func=_cmd_list)

    scan = sub.add_parser("scan", help="Scan rows with a billing-code profile")
    scan.add_argument("--profile", required=True, choices=PROFILE_NAMES)
    scan.add_argument("--synthetic", action="store_true")
    scan.add_argument("--input", help="User CSV or JSON rows")
    scan.add_argument("--out", help="Optional CSV or JSON export path")
    scan.add_argument("--format", choices=("csv", "json"), default="json")
    scan.add_argument("--json", action="store_true")
    scan.add_argument("--kind", choices=("general", "hospice", "medicaid"))
    scan.set_defaults(func=_cmd_scan)

    train = sub.add_parser("train", help="Train a General or Hospice XGBoost model")
    train.add_argument("--kind", required=True, choices=("general", "hospice", "medicaid"))
    train.add_argument("--synthetic", action="store_true")
    train.add_argument("--input", help="User CSV or JSON rows")
    train.add_argument("--out", required=True, help="Native .json or .ubj output path")
    train.set_defaults(func=_cmd_train)

    score = sub.add_parser("score", help="Score rows with a native .json or .ubj model")
    score.add_argument("--kind", choices=("general", "hospice", "medicaid"), default="general")
    score.add_argument(
        "--model",
        required=True,
        help=(
            "Native .json or .ubj model. Optional GitHub Release assets: "
            "medicaid_v29.ubj or hospice_v29_clean.ubj"
        ),
    )
    score.add_argument("--synthetic", action="store_true")
    score.add_argument("--input", help="User CSV or JSON rows")
    score.add_argument("--profile", choices=PROFILE_NAMES)
    score.add_argument("--out", help="Optional CSV or JSON export path")
    score.add_argument("--format", choices=("csv", "json"), default="json")
    score.add_argument("--json", action="store_true")
    score.set_defaults(func=_cmd_score)

    export = sub.add_parser("export", help="Export ranked leads to CSV or JSON")
    export.add_argument("--format", choices=("csv", "json"), default="csv")
    export.add_argument("--out", required=True)
    export.add_argument("--input", help="Scored CSV or JSON rows")
    export.add_argument("--synthetic", action="store_true")
    export.add_argument("--profile", choices=PROFILE_NAMES, default="hospice")
    export.set_defaults(func=_cmd_export)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except CliError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        incompatible = _incompatible_error_types()
        if incompatible and isinstance(exc, incompatible):
            print(str(exc), file=sys.stderr)
            return 2
        if "Incompatible model " in str(exc):
            print(str(exc), file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    raise SystemExit(main())
