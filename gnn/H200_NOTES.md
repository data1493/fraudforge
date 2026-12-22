# H200 GraphSAGE notes

Engineering and ablation notes for GraphSAGE on NVIDIA H200 SXM. Figures below
are taken from the private FraudForge reference tree. This public checkout has
no H200 run logs of its own. Where sources disagree, both figures are listed.

## Hardware

Preferred setup docs record **NVIDIA H200 SXM, 143.77 GB HBM3e**, confirmed
2026-03-31 (`GRAPHSAGE_PLAN.md`, `docs/graphsage-setup.md`, `runpod_setup.md`).
`WORKFLOW.md` later records **2× H200 SXM, 143.77 GB VRAM each**.

The 2026-03-30 gephi benches disagree: `PERFORMANCE_EVAL.md` lists **141 GB
HBM3e (150.1 GB reported VRAM)**; `reports/graph_sage_bench_*.txt` list
**150.1 GB**. Treat 143.77 GB as the later `nvidia-smi` figure, not as a
number that every log repeats.

**CUDA 12.4** is supported by PyTorch tags, not by a driver dump in the
preferred docs. `PERFORMANCE_EVAL.md` and the 2026-03-30 bench use
`2.4.1+cu124`; the 2026-04-29 benches use `2.4.0+cu124`.
`requirements/cuda124.txt` pins the CUDA 12.4 stack. `docs/graphsage-setup.md`
still documents CUDA 12.1 wheels and “CUDA ≥ 12.1”. No preferred file quotes
an `nvidia-smi` CUDA Version line of 12.4.

## 1× and 2× scaling

**1× H200.** Small-graph benches ran on one H200:

| Date | Graph | Train | Notes |
| --- | --- | --- | --- |
| 2026-03-30 | 36,059 nodes, 107,975 edges | 12.643 s / 50 epochs | full-batch, bfloat16; `graph_sage_bench_20260330_222544.txt` |
| 2026-04-29 | 9,696 nodes, 142,554 edges | 2.414 s / 150 epochs | `graph_sage_bench_20260429_102919.txt` |
| 2026-04-29 | 9,701 nodes, 142,640 edges | 2.213 s / 150 epochs | `graph_sage_bench_20260429_104320.txt` |

National 1× work is documented separately: 617,520 nodes / 15,555,092 edges,
150 epochs, ~24 s/epoch mini-batch, ~10,200 s end-to-end (`GRAPHSAGE_PLAN.md`,
`docs/changelog.md`, `runpod_setup.md`).

**2× H200.** `GRAPHSAGE_PLAN.md` (2026-04-13) says mini-batch training and
batched embedding extraction use local DDP across `graph_sage.gpu_devices`,
with `batch_size` treated as a global total. Graph build stayed CPU-bound.
**No 1× vs 2× wall-clock pair, speedup, or dual-GPU national timing was found.**
`WORKFLOW.md` still listed a 2-GPU sweep as pending on 2026-04-14.

## Graph scale, OOM, mini-batch

National production graph: **617,520 nodes, 15,555,092 edges** (~617K / 15.5M)
in `GRAPHSAGE_PLAN.md` and `docs/changelog.md`. A later 12-feature retrain is
logged as **547K nodes / 14.5M edges** (`docs/graphsage-setup.md`); that is a
different graph, not a rounding of 617K.

Full-batch on the 15.5M-edge graph OOM’d. Changelog: only a node-count
threshold existed, so training stayed full-batch and tried a **29.67 GiB**
allocation on a GPU already at **93 GiB**. After the fix, peak VRAM was
**44 GB**. `GRAPHSAGE_PLAN.md` records the same 29.67 GiB `neg_scores` attempt.

The code then switches to mini-batch **NeighborLoader** when
`n_edges > 5_000_000` (`_MINI_BATCH_EDGE_THRESHOLD` in reference
`src/core/graph_sage.py`; also `runpod_setup.md`). `docs/graphsage-setup.md`
does not describe this edge-count OOM; it only notes CUDA OOM on a 547K-node
graph and slow neighbor sampling on 14.5M edges.

## NUMA pinning

Preferred docs do not mention NUMA. Reference `src/core/graph_sage.py`
`_ddp_worker_setup` pins each DDP rank to the NUMA node of its GPU via
`/sys/bus/pci/devices/.../numa_node` and `sched_setaffinity`. The comment
gives an example map (GPU0 → CPUs 0–47, GPU1 → CPUs 48–95). **No NUMA
timing or bandwidth measurement was found.**

## Holdout ablation

The 0.9875 / 0.9846 pair is **not** in the preferred files. It is in
`docs/gnn_ablation_results.md` and `reports/gnn_ablation/20260407_082900/`
(`summary.md`, `nested_temporal.json` AUC 0.987513… and 0.984605…).

Nested temporal holdout (later exclusions, outer n=98):

| Arm | Meaning | AUC |
| --- | --- | ---: |
| A | graph-free XGBoost (`graph_ring_score` zeroed) | 0.9875 |
| B | graph-baked `graph_ring_score` feature | 0.9846 |

On that future-like split, Arm A also beat Arm B on selected-threshold
recall/F1 and mean positive rank. Nested **random** holdout still slightly
favored Arm B on recall/F1, so the temporal result is the stricter one.

`docs/genesis_methodology.md` and later `PERFORMANCE_EVAL.md` text treat the
ring score as an analyst overlay, not an XGBoost input. GraphSAGE is best
kept as a standalone ring explorer. This public tree does not ship those
holdout artifacts.

## Verification

Verified from the reference tree: 143.77 GB (setup docs; benches disagree),
cu124 / CUDA 12.4 wheels, 617,520 / 15,555,092, full-batch OOM at 15.5M
edges, mini-batch above 5M edges, 1× small-graph timings, 2× DDP support
without a measured speedup, NUMA pin in source only, temporal AUC 0.9875 vs
0.9846.

Not verified: a 1× vs 2× scaling ratio; `nvidia-smi` CUDA 12.4; 143.77 GB
in the bench logs; NUMA speedup; the ablation AUCs inside the preferred
file list.
