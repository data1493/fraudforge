# Rebuild this pipeline with your own agent

Paste the prompt below to an agent that can read this repository and the public files you download yourself. Government claims files are not in this repo. The reference code under [gnn/](../gnn/README.md) is a scrubbed CPU sketch of the graph stage. [gnn/demo.sh](../gnn/demo.sh) runs that sketch on synthetic nodes only.

The reference temporal retune cut the graph overlay to weight `0.00`. A replication implements that gate. It does not force a non-zero graph weight.

```text
Rebuild a hospice-billing lead pipeline from public data only. Work in this
repository. Read gnn/README.md, gnn/model.py, and gnn/report.py before writing
code. Do not copy identifiers, names, addresses, account ids, or file paths
from any other machine or from a private tree.

Data you fetch yourself:
- CMS Medicare hospice public use files: provider-level days, beneficiaries,
  and payments by year.
- NPPES dissemination files: the 10-digit billing id, specialty, and the
  public organization fields you are allowed to use as graph edges.
- OIG LEIE updated exclusion file: public exclusion rows used only as labels.
- A state Medicaid claims extract you already have the right to use, limited
  to hospice revenue and procedure codes such as 0650 and 0659. If you do not
  have that extract, skip it and say so. Do not invent rows.

Features, fit on the training years only:
- Robust z-scores for paid amount, claim count, claims per beneficiary, and
  paid per claim.
- Year-over-year spike and ramp summaries from the public yearly totals.
- A specialty indicator.
- Do not build any feature from the same files that supply the labels. An
  exclusion file, a case file, or a working list that marks positives is a
  label source. It must not also become a column the model trains on.

Graph-free model:
- XGBoost binary classifier on those billing features.
- Temporal holdout: train on earlier years, score a later year that was not
  used to choose thresholds or weights.

Graph stage:
- Nodes are providers. Edges come from public relationships you computed
  (shared organization in NPPES, or another public link you can cite).
- Train a 2-layer SAGEConv GraphSAGE encoder:
  SAGEConv mean aggregation, ReLU, dropout 0.3, second SAGEConv with
  mean aggregation and L2-normalized output.
- Loss is link prediction: dot product of the two endpoint embeddings,
  binary cross-entropy against observed edges and sampled non-edges.
- The embeddings are an optional overlay, not a label.

Temporal-holdout gate:
- Blend = (1 - weight) * graph-free probability + weight * graph score.
- Search weights 0.00, 0.02, 0.05, 0.08, 0.10, 0.12, 0.15, 0.20 on the
  later-year holdout only.
- Keep a positive weight only when its blend beats the graph-free score.
- If none beats it, cut the overlay and set the weight to 0.00.
- That cut is what the reference temporal retune did. Report the weight you
  selected. Do not override a 0.00 result.

Inference and the note:
- Score the later year with the graph-free model when the weight is 0.00,
  and with the winning blend otherwise.
- Write a draft note in the shape of gnn/report.py. A person signs it before
  any use. The model does not send mail and does not file the note.
- If the rows are synthetic, the first line of the note is exactly:
  SYNTHETIC DATA - NOT AN ACCUSATION
- Synthetic billing ids, if you need them, stay in 0000000000-0000000999.
  Run ./gnn/demo.sh to see that path train a tiny CPU encoder and write the
  stamped draft.
```
