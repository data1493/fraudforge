# GraphSAGE reference

Scrubbed CPU reference for a 2-layer mean-aggregator GraphSAGE encoder. It ships no weights, no claims extract, and no real provider identifiers. Node ids in the demo stay inside `0000000000`–`0000000999`.

| Piece | Role |
| --- | --- |
| [model.py](model.py) | `SAGEConv` encoder, link-prediction loss, temporal overlay gate |
| [report.py](report.py) | Human-signoff draft writer. The stamp is `SYNTHETIC DATA - NOT AN ACCUSATION` |

Install the optional stack from the repo root when you want to import the encoder:

```bash
python -m pip install -r requirements-gnn.txt
```

The app and CI do not install `requirements-gnn.txt`.

The gate blends a graph-free score with a graph score and keeps a positive weight only when the blend beats the graph-free score on a later time slice. In the reference temporal retune that weight was cut to `0.00`.
