"""Public detection engine: scoring, features, and native XGBoost models.

This package scores provider billing from the public HHS Medicaid Provider
Spending schema (or the synthetic sample), builds leak-safe training features,
and trains General Medicaid or Hospice XGBoost models. Model artifacts are
native XGBoost ``.json`` or ``.ubj`` files plus a JSON metadata sidecar.
"""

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


def __getattr__(name: str):
    if name in {"compute_fraud_scores", "load_claims", "score_claims"}:
        from detection import fraud_scanner
        return getattr(fraud_scanner, name)
    if name in {"compute_hospice_metrics", "load_hospice_metrics"}:
        from detection import hospice_metrics
        return getattr(hospice_metrics, name)
    if name in {
        "FEATURE_COLS",
        "HOSPICE_FEATURE_COLS",
        "load_model",
        "predict_fraud_probability",
        "save_model",
        "train_model",
    }:
        from detection import ml_classifier
        return getattr(ml_classifier, name)
    if name in {
        "assert_training_features_exclude_label_sources",
        "build_features",
        "build_training_set",
    }:
        from detection import ml_features
        return getattr(ml_features, name)
    if name == "run_pipeline":
        from detection.pipeline import run_pipeline
        return run_pipeline
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
