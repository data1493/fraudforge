"""General Medicaid and Hospice XGBoost classifiers.

Models are saved and loaded as native XGBoost ``.json`` or ``.ubj`` files
with a JSON metadata sidecar. Pickle and joblib artifacts are refused.
``enforcement_status`` is excluded from training features (KI-001).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

import numpy as np
import pandas as pd
from sklearn.metrics import (
    classification_report,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold

from detection.ml_features import (
    CORE_FEATURE_COLS,
    GENERAL_FEATURE_COLS,
    HOSPICE_FEATURE_COLS,
    add_claim_span_features,
    add_derived_features,
    assert_training_features_exclude_label_sources,
    buildable_feature_names,
    feature_columns_for,
)

PathLike = Union[str, Path]

FEATURE_COLS = list(GENERAL_FEATURE_COLS)
LABEL_COL = "label_binary"

NATIVE_SUFFIXES = frozenset({".json", ".ubj"})
REFUSED_SUFFIXES = frozenset({".pkl", ".pickle", ".joblib"})

assert_training_features_exclude_label_sources(FEATURE_COLS)
assert_training_features_exclude_label_sources(HOSPICE_FEATURE_COLS)
assert_training_features_exclude_label_sources(CORE_FEATURE_COLS)


class ModelFormatError(ValueError):
    """Raised when a model path is not a native XGBoost artifact."""


class IncompatibleModelError(ValueError):
    """Raised when a booster's feature matrix cannot be built by this tree."""

    def __init__(
        self,
        model_path: PathLike,
        n_features: int,
        feature_names: Optional[list[str]] = None,
    ) -> None:
        names = [str(item) for item in (feature_names or [])]
        first = names[0] if names else ""
        last = names[-1] if names else ""
        listed = f"{first}, ..., {last}" if names else ""
        basename = Path(model_path).name
        message = (
            f"Incompatible model {basename}: booster expects {int(n_features)} "
            f"features [{listed}]; this tree cannot build that matrix. "
            "Use a matching .meta.json sidecar or a model trained by this tree."
        )
        super().__init__(message)
        self.model_path = Path(model_path)
        self.n_features = int(n_features)
        self.feature_names = names


def _get_xgb_classifier(params: Optional[dict] = None):
    from xgboost import XGBClassifier

    defaults = dict(
        n_estimators=200,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.9,
        colsample_bytree=0.85,
        min_child_weight=2,
        gamma=0.1,
        reg_alpha=0.05,
        reg_lambda=1.0,
        eval_metric="logloss",
        random_state=42,
        n_jobs=1,
    )
    if params:
        defaults.update(params)
    return XGBClassifier(**defaults)


def metadata_path_for(model_path: PathLike) -> Path:
    path = Path(model_path)
    return path.with_name(path.stem + ".meta.json")


def assert_native_model_path(path: PathLike) -> Path:
    """Refuse pickle/joblib paths and any suffix other than .json or .ubj."""
    model_path = Path(path)
    suffix = model_path.suffix.lower()
    if suffix in REFUSED_SUFFIXES or suffix not in NATIVE_SUFFIXES:
        raise ModelFormatError(
            f"Refusing model path {model_path.name!r}: only native XGBoost "
            ".json or .ubj files are supported. Pickle and joblib artifacts "
            "are not loaded."
        )
    return model_path


def save_model(
    model,
    path: PathLike,
    features: list[str],
    metadata: Optional[dict] = None,
) -> Path:
    """Save a native XGBoost model and a clean JSON metadata sidecar."""
    model_path = assert_native_model_path(path)
    assert_training_features_exclude_label_sources(features)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        model.get_booster().feature_names = list(features)
    except Exception:
        pass
    model.save_model(str(model_path))
    payload = {
        "format": model_path.suffix.lower().lstrip("."),
        "features": list(features),
        "saved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if metadata:
        payload.update(metadata)
    payload["features"] = list(features)
    meta_path = metadata_path_for(model_path)
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return model_path


def _booster_feature_names(model) -> list[str]:
    booster = model.get_booster()
    names = getattr(booster, "feature_names", None)
    if not names:
        return []
    return [str(item) for item in names]


def _booster_feature_count(model, names: list[str]) -> int:
    if names:
        return len(names)
    booster = model.get_booster()
    for attr in ("num_features", "num_feature"):
        value = getattr(booster, attr, None)
        if callable(value):
            try:
                return int(value())
            except Exception:
                continue
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return 0


def _sidecar_feature_names(metadata: dict) -> Optional[list[str]]:
    for key in ("features", "feature_names"):
        value = metadata.get(key)
        if isinstance(value, (list, tuple)) and value:
            return [str(item) for item in value]
    return None


def _assert_buildable_features(
    model_path: Path,
    features: list[str],
    n_features: int,
) -> None:
    if not features:
        raise IncompatibleModelError(model_path, n_features, features)
    buildable = buildable_feature_names()
    unknown = [name for name in features if name not in buildable]
    if unknown or "enforcement_status" in features:
        raise IncompatibleModelError(model_path, n_features or len(features), features)
    assert_training_features_exclude_label_sources(features)


def load_model(path: PathLike) -> dict:
    """Load a native XGBoost model. Refuses .pkl and never unpickles.

    Sidecar ``features`` or ``feature_names`` must match the booster names.
    A missing sidecar is allowed: scoring then uses ``booster.feature_names``.
    This loader never falls back to the 30-col general ``FEATURE_COLS`` list.
    """
    model_path = assert_native_model_path(path)
    if not model_path.exists():
        raise FileNotFoundError(f"Model file not found: {model_path}")

    from xgboost import XGBClassifier

    model = XGBClassifier()
    model.load_model(str(model_path))
    booster_names = _booster_feature_names(model)
    n_features = _booster_feature_count(model, booster_names)

    meta_path = metadata_path_for(model_path)
    metadata: dict = {}
    sidecar_names: Optional[list[str]] = None
    if meta_path.exists():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        sidecar_names = _sidecar_feature_names(metadata)

    if sidecar_names is not None:
        if booster_names and sidecar_names != booster_names:
            raise IncompatibleModelError(
                model_path,
                n_features or len(sidecar_names),
                booster_names,
            )
        features = list(sidecar_names)
    else:
        if not booster_names:
            raise IncompatibleModelError(model_path, n_features, booster_names)
        features = list(booster_names)

    _assert_buildable_features(model_path, features, n_features or len(features))
    return {"model": model, "features": features, "metadata": metadata, "path": model_path}


def _ensure_feature_columns(df: pd.DataFrame) -> pd.DataFrame:
    work = df.copy()
    if "log_claims_per_bene" not in work.columns and "claims_per_bene" in work.columns:
        work = add_derived_features(work.fillna(0.0))
    elif "log_total_paid" not in work.columns and "total_paid" in work.columns:
        work = add_derived_features(work.fillna(0.0))
    if "n_months" not in work.columns or "paid_cv" not in work.columns:
        work = add_claim_span_features(work, claims=None)
    return work


def _available_xy(df: pd.DataFrame, feature_cols: list[str]):
    assert_training_features_exclude_label_sources(feature_cols)
    work = _ensure_feature_columns(df)
    missing_core = [c for c in CORE_FEATURE_COLS if c not in work.columns]
    if missing_core:
        raise ValueError(f"Training set is missing CORE feature columns: {missing_core}")
    for col in feature_cols:
        if col not in work.columns:
            work[col] = 0.0
    X = work[feature_cols].fillna(0.0).values
    y = work[LABEL_COL].astype(int).values
    return work, X, y


def train_model(
    training: Union[pd.DataFrame, PathLike],
    model_kind: str = "general",
    n_folds: int = 5,
    model_path: Optional[PathLike] = None,
    xgb_params: Optional[dict] = None,
) -> dict:
    """Train a General or Hospice XGBoost model and optionally save it."""
    if isinstance(training, (str, Path)):
        df = pd.read_csv(training, dtype={"npi": str})
    else:
        df = training.copy()

    feature_cols = feature_columns_for(model_kind)
    assert_training_features_exclude_label_sources(feature_cols)
    work, X, y = _available_xy(df, feature_cols)
    npi_values = work["npi"].astype(str).values if "npi" in work.columns else np.arange(len(work))

    sample_weights = None
    if "sample_weight" in work.columns:
        sample_weights = work["sample_weight"].fillna(1.0).values

    n_pos = int(y.sum())
    n_neg = int(len(y) - n_pos)
    if n_pos == 0 or n_neg == 0:
        raise ValueError(
            f"Training needs both classes; got positive={n_pos}, negative={n_neg}"
        )
    scale_pos = n_neg / max(n_pos, 1)

    n_splits = min(n_folds, max(2, min(n_pos, n_neg)))
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    cv_probs = np.zeros(len(y))
    for train_idx, val_idx in skf.split(X, y):
        fold_model = _get_xgb_classifier(xgb_params)
        fold_model.set_params(scale_pos_weight=scale_pos)
        w_tr = sample_weights[train_idx] if sample_weights is not None else None
        fold_model.fit(X[train_idx], y[train_idx], sample_weight=w_tr)
        cv_probs[val_idx] = fold_model.predict_proba(X[val_idx])[:, 1]

    cv_preds = (cv_probs >= 0.5).astype(int)
    auc = float(roc_auc_score(y, cv_probs)) if len(np.unique(y)) > 1 else 0.0
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, cv_preds, average="binary", zero_division=0
    )

    model = _get_xgb_classifier(xgb_params)
    model.set_params(scale_pos_weight=scale_pos)
    model.fit(X, y, sample_weight=sample_weights)

    importance = dict(zip(feature_cols, model.feature_importances_.tolist()))
    saved_path = None
    if model_path is not None:
        saved_path = save_model(
            model,
            model_path,
            feature_cols,
            metadata={
                "model_kind": model_kind,
                "auc": round(auc, 4),
                "n_samples": int(len(work)),
                "n_features": len(feature_cols),
                "n_positive": n_pos,
                "n_negative": n_neg,
            },
        )

    cv_df = pd.DataFrame(
        {
            "npi": npi_values,
            "label": y,
            "ml_probability": np.round(cv_probs, 4),
        }
    )
    return {
        "model": model,
        "features": feature_cols,
        "metrics": {
            "auc": auc,
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
        },
        "feature_importance": importance,
        "cv_predictions": cv_df,
        "model_path": saved_path,
        "auc": auc,
        "report": classification_report(y, cv_preds, zero_division=0),
        "model_kind": model_kind,
    }


def predict_fraud_probability(
    scored_df: pd.DataFrame,
    model_path: PathLike,
) -> pd.DataFrame:
    """Add ml_probability using a native XGBoost artifact."""
    bundle = load_model(model_path)
    model = bundle["model"]
    features = bundle["features"]
    work = _ensure_feature_columns(scored_df)
    missing = [col for col in features if col not in work.columns]
    if missing:
        raise IncompatibleModelError(
            model_path,
            len(features),
            features,
        )
    X = work[features].fillna(0.0).values
    try:
        work["ml_probability"] = np.round(model.predict_proba(X)[:, 1], 4)
    except ValueError as exc:
        if "Feature shape mismatch" in str(exc) or "feature" in str(exc).lower():
            raise IncompatibleModelError(model_path, len(features), features) from exc
        raise
    return work
