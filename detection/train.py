"""Train General or Hospice XGBoost models from public files or the synthetic sample.

Exports a native ``.json`` or ``.ubj`` model plus a JSON metadata sidecar.
Pickle artifacts are never written.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from detection.fraud_scanner import load_claims, load_nppes_specialty, score_claims
from detection.ml_classifier import train_model
from detection.ml_features import (
    build_training_set,
    load_synthetic_claims,
    load_synthetic_labels,
    load_synthetic_nppes,
)


def _resolve_inputs(args: argparse.Namespace):
    if args.synthetic or args.claims is None:
        claims = load_synthetic_claims()
        nppes = load_synthetic_nppes()
        labels = load_synthetic_labels()
        return claims, nppes, labels
    claims = load_claims(args.claims)
    nppes = load_nppes_specialty(args.nppes) if args.nppes else None
    labels = None
    if args.labels:
        import pandas as pd

        labels = pd.read_csv(args.labels, dtype={"npi": str})
    return claims, nppes, labels


def train_from_args(args: argparse.Namespace) -> dict:
    claims, nppes, labels = _resolve_inputs(args)
    scored = score_claims(claims, nppes=nppes, min_claims=args.min_claims, min_benes=args.min_benes)
    training = build_training_set(
        scored_df=scored,
        claims=claims,
        leie_path=args.leie,
        labels_df=labels,
        model_kind=args.model,
        n_clean_negatives=args.clean_negatives,
    )
    if training.empty:
        raise SystemExit("Training set is empty. Provide LEIE labels, a labels CSV, or the synthetic sample.")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".ubj" if args.format == "ubj" else ".json"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    model_path = out_dir / f"{args.model}_xgboost_{stamp}{suffix}"
    training_csv = out_dir / f"{args.model}_training_set.csv"
    training.to_csv(training_csv, index=False)

    result = train_model(
        training,
        model_kind=args.model,
        n_folds=args.folds,
        model_path=model_path,
    )
    summary = {
        "model_kind": args.model,
        "model_path": str(result["model_path"]),
        "metadata_path": str(Path(str(result["model_path"])).with_name(Path(str(result["model_path"])).stem + ".meta.json")),
        "training_csv": str(training_csv),
        "auc": round(float(result["auc"]), 4),
        "n_samples": int(len(training)),
        "n_features": len(result["features"]),
        "features": result["features"],
        "metrics": result["metrics"],
    }
    summary_path = out_dir / f"{args.model}_train_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("model_kind", "model_path", "auc", "n_samples", "n_features")}, indent=2))
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Train a General Medicaid or Hospice XGBoost model"
    )
    parser.add_argument("--model", choices=("general", "hospice"), default="general")
    parser.add_argument("--claims", type=str, default=None, help="Public HHS Medicaid CSV")
    parser.add_argument("--nppes", type=str, default=None, help="Public NPPES CSV")
    parser.add_argument("--leie", type=str, default=None, help="Public LEIE CSV")
    parser.add_argument("--labels", type=str, default=None, help="Optional labels CSV with npi,label")
    parser.add_argument("--synthetic", action="store_true", help="Train from detection.synthetic_sample")
    parser.add_argument("--out", type=str, default="data/models")
    parser.add_argument("--format", choices=("json", "ubj"), default="json")
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--min-claims", dest="min_claims", type=int, default=1)
    parser.add_argument("--min-benes", dest="min_benes", type=int, default=0)
    parser.add_argument("--clean-negatives", dest="clean_negatives", type=int, default=200)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.synthetic and args.claims is None:
        args.synthetic = True
    try:
        train_from_args(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
