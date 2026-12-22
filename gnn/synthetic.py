"""Synthetic provider graph. NPIs stay in 0000000000-0000000999.

Billing features and labels are drawn here. They are not a claims extract.
Graph edges are random and are not tied to the label.
"""

from __future__ import annotations

from typing import Any

import numpy as np

NPI_MIN = 0
NPI_MAX = 999


def format_npi(index: int) -> str:
    """10-digit id. `index` must sit in 0..999."""
    if index < NPI_MIN or index > NPI_MAX:
        raise ValueError("NPI index outside 0000000000-0000000999")
    return f"{index:010d}"


def generate(n_nodes: int = 64, seed: int = 7) -> dict[str, Any]:
    """Return early and late matrices plus an undirected random graph.

    Labels follow the sign of `z_paid` in that period. The graph features are
    a separate random draw, so structure does not encode the label.
    """
    if n_nodes < 8 or n_nodes > NPI_MAX:
        raise ValueError("node count must stay inside the synthetic NPI range")
    rng = np.random.default_rng(seed)
    npis = [format_npi(index) for index in range(1, n_nodes + 1)]

    def period(draw: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
        z_paid = draw.normal(0.0, 1.0, n_nodes)
        z_claims = draw.normal(0.0, 1.0, n_nodes)
        labels = (z_paid > 0.25).astype(np.int64)
        features = np.column_stack([z_paid, z_claims]).astype(np.float32)
        return features, labels

    early_x, early_y = period(rng)
    late_x, late_y = period(rng)
    if early_y.min() == early_y.max() or late_y.min() == late_y.max():
        raise RuntimeError("synthetic draw collapsed to one class; change seed")

    # About two undirected edges per node. No self-loops.
    src_list: list[int] = []
    dst_list: list[int] = []
    seen: set[tuple[int, int]] = set()
    target = n_nodes * 2
    while len(seen) < target:
        left = int(rng.integers(0, n_nodes))
        right = int(rng.integers(0, n_nodes))
        if left == right:
            continue
        pair = (min(left, right), max(left, right))
        if pair in seen:
            continue
        seen.add(pair)
        src_list.extend([pair[0], pair[1]])
        dst_list.extend([pair[1], pair[0]])

    graph_x = rng.normal(0.0, 1.0, size=(n_nodes, 3)).astype(np.float32)
    edge_index = np.stack(
        [np.asarray(src_list, dtype=np.int64), np.asarray(dst_list, dtype=np.int64)]
    )
    return {
        "npis": npis,
        "early_x": early_x,
        "early_y": early_y,
        "late_x": late_x,
        "late_y": late_y,
        "graph_x": graph_x,
        "edge_index": edge_index,
    }
