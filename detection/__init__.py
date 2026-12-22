"""Public detection engine: scoring, features, and native XGBoost models.

This package scores provider billing from the public HHS Medicaid Provider
Spending schema (or the synthetic sample), builds leak-safe training features,
and trains General Medicaid or Hospice XGBoost models. Model artifacts are
native XGBoost ``.json`` or ``.ubj`` files plus a JSON metadata sidecar.
"""

from detection.fraud_scanner import compute_fraud_scores, load_claims, score_claims
from detection.hospice_metrics import compute_hospice_metrics, load_hospice_metrics
from detection.ml_classifier import (
    FEATURE_COLS,
    HOSPICE_FEATURE_COLS,
    load_model,
    predict_fraud_probability,
    save_model,
    train_model,
)
from detection.ml_features import (
    assert_training_features_exclude_label_sources,
    build_features,
    build_training_set,
)
from detection.pipeline import run_pipeline

__all__ = [
    "FEATURE_COLS",
    "HOSPICE_FEATURE_COLS",
    "assert_training_features_exclude_label_sources",
    "build_features",
    "build_training_set",
    "compute_fraud_scores",
    "compute_hospice_metrics",
    "load_claims",
    "load_hospice_metrics",
    "load_model",
    "predict_fraud_probability",
    "run_pipeline",
    "save_model",
    "score_claims",
    "train_model",
]
