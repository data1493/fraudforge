"""Public detection pipeline: load claims, score, featurize, optional ML.

Steps read public HHS/NPPES/LEIE files or the synthetic sample. There are no
warehouse paths, local drill modules, or working-file directories.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

import pandas as pd

from detection.fraud_scanner import load_claims, load_nppes_specialty, score_claims
from detection.hospice_metrics import compute_hospice_metrics
from detection.ml_classifier import predict_fraud_probability
from detection.ml_features import (
    build_features,
    load_synthetic_claims,
    load_synthetic_nppes,
)

PathLike = Union[str, Path]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = {
    "pipeline": {
        "steps": ["load", "score", "features", "hospice_metrics"],
    },
    "scoring": {"min_claims": 1, "min_benes": 0},
    "ml": {"enabled": False, "model_path": None},
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("detection.pipeline")


def load_config(config_path: Optional[PathLike] = None) -> dict:
    """Load optional YAML config. Falls back to public defaults."""
    if config_path is None:
        return dict(DEFAULT_CONFIG)
    path = Path(config_path)
    if not path.exists():
        log.warning("Config not found at %s; using defaults", path)
        return dict(DEFAULT_CONFIG)
    try:
        import yaml
    except ImportError:
        log.warning("pyyaml is not installed; using defaults")
        return dict(DEFAULT_CONFIG)
    with path.open(encoding="utf-8") as handle:
        loaded = yaml.safe_load(handle) or {}
    config = dict(DEFAULT_CONFIG)
    config.update(loaded)
    return config


def _load_inputs(
    claims_path: Optional[PathLike] = None,
    nppes_path: Optional[PathLike] = None,
    synthetic: bool = False,
) -> tuple[pd.DataFrame, Optional[pd.DataFrame]]:
    if synthetic or claims_path is None:
        claims = load_synthetic_claims()
        nppes = load_synthetic_nppes()
        return claims, nppes
    claims = load_claims(claims_path)
    nppes = load_nppes_specialty(nppes_path) if nppes_path else None
    return claims, nppes


def run_pipeline(
    claims_path: Optional[PathLike] = None,
    nppes_path: Optional[PathLike] = None,
    synthetic: bool = False,
    model_path: Optional[PathLike] = None,
    output_dir: Optional[PathLike] = None,
    config: Optional[dict] = None,
    min_claims: int = 1,
    min_benes: int = 0,
) -> dict:
    """Run load → score → features → hospice metrics, and optional ML rescoring."""
    cfg = config or dict(DEFAULT_CONFIG)
    scoring = cfg.get("scoring", {})
    min_claims = int(scoring.get("min_claims", min_claims))
    min_benes = int(scoring.get("min_benes", min_benes))

    claims, nppes = _load_inputs(
        claims_path=claims_path,
        nppes_path=nppes_path,
        synthetic=synthetic or claims_path is None,
    )
    scored = score_claims(claims, nppes=nppes, min_claims=min_claims, min_benes=min_benes)
    features = build_features(scored, claims=claims)
    hospice = compute_hospice_metrics(claims)

    ml_cfg = cfg.get("ml", {})
    resolved_model = model_path or ml_cfg.get("model_path")
    if resolved_model:
        features = predict_fraud_probability(features, resolved_model)

    result = {
        "claims": claims,
        "scored": scored,
        "features": features,
        "hospice_metrics": hospice,
    }

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        scored.to_csv(out / "scored.csv", index=False)
        features.to_csv(out / "features.csv", index=False)
        hospice.to_csv(out / "hospice_metrics.csv", index=False)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        summary = {
            "timestamp": stamp,
            "n_claim_rows": int(len(claims)),
            "n_providers": int(len(scored)),
            "n_hospice": int(len(hospice)),
            "model_path": str(resolved_model) if resolved_model else None,
        }
        (out / "pipeline_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        log.info("Wrote pipeline outputs to %s", out)

    return result


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="FraudForge public detection pipeline")
    parser.add_argument("--claims", type=str, default=None, help="Public HHS Medicaid CSV")
    parser.add_argument("--nppes", type=str, default=None, help="Public NPPES CSV")
    parser.add_argument("--synthetic", action="store_true", help="Use detection.synthetic_sample")
    parser.add_argument("--model", type=str, default=None, help="Native .json or .ubj model")
    parser.add_argument("--config", type=str, default=None, help="Optional YAML config")
    parser.add_argument("--out", type=str, default="data/scan_outputs", help="Output directory")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    run_pipeline(
        claims_path=args.claims,
        nppes_path=args.nppes,
        synthetic=args.synthetic or args.claims is None,
        model_path=args.model,
        output_dir=args.out,
        config=config,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
