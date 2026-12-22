# GraphSAGE reference

Scrubbed CPU reference for a 2-layer mean-aggregator GraphSAGE encoder. It ships no weights, no claims extract, and no real provider identifiers. Node ids in the demo stay inside `0000000000`–`0000000999`.

| Piece | Role |
| --- | --- |
| [model.py](model.py) | `SAGEConv` encoder, link-prediction loss, temporal overlay gate |
| [report.py](report.py) | Human-signoff draft. The stamp is `SYNTHETIC DATA - NOT AN ACCUSATION` |
| [synthetic.py](synthetic.py) | Synthetic nodes and edges. NPIs stay in `0000000000`–`0000000999` |
| [demo.sh](demo.sh) | Trains the tiny CPU encoder and writes [demo_report.md](demo_report.md) |
| [gpu/](gpu/) | Optional GPU helpers |
| [H200_NOTES.md](H200_NOTES.md) | H200 run notes |

Install the optional stack from the repo root, then run the demo:

```bash
python -m pip install -r requirements-gnn.txt
./gnn/demo.sh
```

The app and CI do not install `requirements-gnn.txt`.

The gate blends a graph-free score with a graph score and keeps a positive weight only when the blend beats the graph-free score on a later time slice. The national run took about 2h50m on one H200. It was tested and cut: overlay weight `0.00`. This reference is not a working detector. The demo uses the same rule on synthetic data and records the weight it selected.

Optional GPU helpers live under [gpu/](gpu/). H200 run notes are in [H200_NOTES.md](H200_NOTES.md). Those files stay optional and are not required for the CPU demo.
