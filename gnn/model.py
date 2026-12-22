"""2-layer SAGEConv encoder, link-prediction loss, and temporal overlay gate.

Architecture: SAGEConv(mean) -> ReLU -> Dropout(0.3) -> SAGEConv(mean, normalize=True).
The second layer L2-normalizes its output. Link scores are the dot product of
the two endpoint embeddings. Training uses binary cross-entropy on observed
edges and randomly sampled non-edges.

The temporal gate blends a graph-free score with a graph score:

    blended = (1 - weight) * graph_free + weight * graph

A positive weight is kept only when that blend beats the graph-free score on
the temporal holdout. Otherwise the overlay is cut and the weight stays 0.00.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score
from torch import nn
from torch_geometric.nn import SAGEConv

# Weights searched by the reference temporal retune. 0.00 is graph-free.
OVERLAY_WEIGHTS: tuple[float, ...] = (0.00, 0.02, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20)


class SAGEEncoder(nn.Module):
    """Two mean-aggregator SAGEConv layers with a dropout between them."""

    def __init__(
        self,
        in_channels: int,
        hidden_channels: int,
        out_channels: int,
        dropout: float = 0.3,
    ) -> None:
        super().__init__()
        self.conv1 = SAGEConv(in_channels, hidden_channels, aggr="mean")
        self.conv2 = SAGEConv(hidden_channels, out_channels, aggr="mean", normalize=True)
        self.dropout = nn.Dropout(p=dropout)

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        x = self.conv1(x, edge_index)
        x = torch.relu(x)
        x = self.dropout(x)
        x = self.conv2(x, edge_index)
        return x


def link_prediction_loss(
    embeddings: torch.Tensor,
    edge_index: torch.Tensor,
    *,
    generator: torch.Generator,
) -> torch.Tensor:
    """BCE-with-logits on positive edges and one negative sample per endpoint."""
    if edge_index.numel() == 0:
        return embeddings.new_zeros(())
    src = edge_index[0]
    dst = edge_index[1]
    positive = (embeddings[src] * embeddings[dst]).sum(dim=-1)
    n_nodes = embeddings.shape[0]
    negative_dst = torch.randint(
        n_nodes, dst.shape, generator=generator, device=embeddings.device
    )
    negative = (embeddings[src] * embeddings[negative_dst]).sum(dim=-1)
    scores = torch.cat([positive, negative], dim=0)
    labels = torch.cat(
        [
            torch.ones_like(positive),
            torch.zeros_like(negative),
        ],
        dim=0,
    )
    return F.binary_cross_entropy_with_logits(scores, labels)


def train_link_prediction(
    features: torch.Tensor,
    edge_index: torch.Tensor,
    *,
    hidden_channels: int = 8,
    out_channels: int = 4,
    epochs: int = 20,
    lr: float = 1e-2,
    seed: int = 7,
    device: str = "cpu",
) -> SAGEEncoder:
    """Train a tiny encoder on one graph. Defaults to CPU."""
    dev = torch.device(device)
    torch.manual_seed(seed)
    model = SAGEEncoder(features.shape[1], hidden_channels, out_channels).to(dev)
    features = features.to(dev)
    edge_index = edge_index.to(dev)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    generator = torch.Generator(device="cpu")
    generator.manual_seed(seed)
    model.train()
    for _ in range(epochs):
        optimizer.zero_grad(set_to_none=True)
        embeddings = model(features, edge_index)
        loss = link_prediction_loss(embeddings, edge_index, generator=generator)
        loss.backward()
        optimizer.step()
    model.eval()
    return model


def embed(
    model: SAGEEncoder,
    features: torch.Tensor,
    edge_index: torch.Tensor,
    *,
    device: str = "cpu",
) -> torch.Tensor:
    """Return detached embeddings on CPU."""
    dev = torch.device(device)
    model = model.to(dev)
    model.eval()
    with torch.no_grad():
        out = model(features.to(dev), edge_index.to(dev))
    return out.detach().cpu()


def select_overlay_weight(
    labels,
    graph_free,
    graph,
    weights: tuple[float, ...] = OVERLAY_WEIGHTS,
) -> float:
    """Keep a graph weight only when the blend beats graph-free on this holdout.

    Returns 0.00 when no positive weight is strictly better. That is the cut.
    """
    baseline = float(roc_auc_score(labels, graph_free))
    chosen = 0.0
    best = baseline
    graph_free_arr = torch.as_tensor(graph_free, dtype=torch.float64)
    graph_arr = torch.as_tensor(graph, dtype=torch.float64)
    for weight in weights:
        if weight <= 0.0:
            continue
        blended = (1.0 - weight) * graph_free_arr + weight * graph_arr
        score = float(roc_auc_score(labels, blended.numpy()))
        if score > best:
            best = score
            chosen = float(weight)
    return chosen
