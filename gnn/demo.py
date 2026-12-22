"""Train a tiny CPU GraphSAGE on synthetic nodes and write the draft note.

Usage from the repo root:

    python -m gnn.demo
    python -m gnn.demo --out gnn/demo_report.md
"""

from __future__ import annotations

import os

# Torch and XGBoost each ship an OpenMP runtime. Pin the thread count before
# either library loads so the CPU drill does not abort on startup.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import argparse
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier

from gnn.model import embed, select_overlay_weight, train_link_prediction
from gnn.report import STAMP, write_oig_draft
from gnn.synthetic import generate

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = Path("gnn/demo_report.md")


def _graph_scores(
    early_embeddings: np.ndarray,
    early_y: np.ndarray,
    late_embeddings: np.ndarray,
) -> np.ndarray:
    """Probability from embeddings alone. Billing features stay out of this fit."""
    clf = LogisticRegression(max_iter=400, random_state=7)
    clf.fit(early_embeddings, early_y)
    return clf.predict_proba(late_embeddings)[:, 1]


def run(out: Path) -> Path:
    data = generate()
    graph_free = XGBClassifier(
        n_estimators=30,
        max_depth=2,
        learning_rate=0.2,
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=7,
        n_jobs=1,
        verbosity=0,
        device="cpu",
    )
    graph_free.fit(data["early_x"], data["early_y"])
    late_prob = graph_free.predict_proba(data["late_x"])[:, 1]

    features = torch.from_numpy(data["graph_x"])
    edge_index = torch.from_numpy(data["edge_index"])
    model = train_link_prediction(
        features,
        edge_index,
        hidden_channels=8,
        out_channels=4,
        epochs=15,
        seed=7,
        device="cpu",
    )
    embeddings = embed(model, features, edge_index, device="cpu").numpy()
    # One node set. The graph head sees early labels only. Late labels are
    # the temporal holdout and are not in this fit.
    graph_prob = _graph_scores(embeddings, data["early_y"], embeddings)
    weight = select_overlay_weight(data["late_y"], late_prob, graph_prob)
    graph_free_auc = float(roc_auc_score(data["late_y"], late_prob))
    rows = []
    order = np.argsort(data["npis"])
    for index in order:
        rows.append(
            {
                "npi": data["npis"][index],
                "period": "late",
                "graph_free_score": f"{float(late_prob[index]):.4f}",
            }
        )
    path = out if out.is_absolute() else ROOT / out
    # Reject absolute paths in the written note. The path itself is not copied in.
    written = write_oig_draft(
        path,
        overlay_weight=weight,
        graph_free_auc=graph_free_auc,
        rows=rows,
        note=(
            "The synthetic label is a threshold on one billing feature, "
            "so the graph-free score can separate this holdout. "
            "The graph channel still had to beat that score to keep a positive weight."
        ),
    )
    text = written.read_text(encoding="utf-8")
    if not text.startswith(STAMP):
        raise RuntimeError("draft is missing the synthetic stamp")
    print(f"gnn demo: overlay weight {weight:.2f}; wrote {out.as_posix()}")
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synthetic CPU GraphSAGE drill")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    run(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
