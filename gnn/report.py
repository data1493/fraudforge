"""Draft an OIG-style note. A person signs it. The model does not send it."""

from __future__ import annotations

from pathlib import Path

STAMP = "SYNTHETIC DATA - NOT AN ACCUSATION"
SYNTHETIC_NPI_MIN = 0
SYNTHETIC_NPI_MAX = 999


def assert_synthetic_npi(npi: str) -> str:
    """Accept only the public synthetic range 0000000000-0000000999."""
    text = str(npi).strip()
    if len(text) != 10 or not text.isdigit():
        raise ValueError("NPI must be a 10-digit synthetic id")
    value = int(text)
    if value < SYNTHETIC_NPI_MIN or value > SYNTHETIC_NPI_MAX:
        raise ValueError("NPI is outside the synthetic range")
    return text


def write_oig_draft(
    path: Path,
    *,
    overlay_weight: float,
    graph_free_auc: float,
    rows: list[dict[str, str]],
    note: str = "",
) -> Path:
    """Write a human-signoff draft. Every row NPI is checked first."""
    checked = []
    for row in rows:
        checked.append(
            {
                "npi": assert_synthetic_npi(row["npi"]),
                "period": row["period"],
                "graph_free_score": row["graph_free_score"],
            }
        )
    weight_text = f"{overlay_weight:.2f}"
    auc_text = f"{graph_free_auc:.4f}"
    if overlay_weight == 0.0:
        decision = (
            "The temporal holdout kept the graph-free score. "
            "No positive overlay weight beat it, so the graph channel was cut."
        )
    else:
        decision = (
            f"The temporal holdout kept overlay weight {weight_text} "
            "because that blend beat the graph-free score."
        )
    lines = [
        STAMP,
        "",
        "# Draft note for a human reviewer",
        "",
        "This draft describes a synthetic drill. It is not a referral, not a finding, and not an accusation. A person reads it and signs it before any use. This file is not sent anywhere.",
        "",
        "## Gate",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Data | Synthetic nodes in the reserved NPI range |",
        f"| Graph-free holdout AUC | {auc_text} |",
        f"| Overlay weight | {weight_text} |",
        "| Signoff | unsigned |",
        "",
        decision,
        "",
    ]
    if note:
        lines.extend([note, ""])
    lines.extend(
        [
            "## Late-period scores",
            "",
            "Scores are graph-free probabilities from the synthetic holdout. They are drill output.",
            "",
            "| NPI | Period | Graph-free score |",
            "| --- | --- | --- |",
        ]
    )
    for row in checked:
        lines.append(
            f"| {row['npi']} | {row['period']} | {row['graph_free_score']} |"
        )
    lines.extend(
        [
            "",
            "## What the reviewer does",
            "",
            "1. Confirm every row is synthetic and that the stamp above is intact.",
            "2. Read the gate. A weight of 0.00 means the graph overlay was cut.",
            "3. Sign the draft, or discard it. Nothing in this folder files or transmits it.",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
