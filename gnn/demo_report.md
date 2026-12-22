SYNTHETIC DATA - NOT AN ACCUSATION

# Draft note for a human reviewer

This draft describes a synthetic drill. It is not a referral, not a finding, and not an accusation. A person reads it and signs it before any use. This file is not sent anywhere.

## Gate

| Field | Value |
| --- | --- |
| Data | Synthetic nodes in the reserved NPI range |
| Graph-free holdout AUC | 1.0000 |
| Overlay weight | 0.00 |
| Signoff | unsigned |

The temporal holdout kept the graph-free score. No positive overlay weight beat it, so the graph channel was cut.

The synthetic label is a threshold on one billing feature, so the graph-free score can separate this holdout. The graph channel still had to beat that score to keep a positive weight.

## Late-period scores

Scores are graph-free probabilities from the synthetic holdout. They are drill output.

| NPI | Period | Graph-free score |
| --- | --- | --- |
| 0000000001 | late | 0.0209 |
| 0000000002 | late | 0.9369 |
| 0000000003 | late | 0.0209 |
| 0000000004 | late | 0.9369 |
| 0000000005 | late | 0.0209 |
| 0000000006 | late | 0.0209 |
| 0000000007 | late | 0.9369 |
| 0000000008 | late | 0.9369 |
| 0000000009 | late | 0.0209 |
| 0000000010 | late | 0.0209 |
| 0000000011 | late | 0.0209 |
| 0000000012 | late | 0.0209 |
| 0000000013 | late | 0.9369 |
| 0000000014 | late | 0.0209 |
| 0000000015 | late | 0.0209 |
| 0000000016 | late | 0.0209 |
| 0000000017 | late | 0.0209 |
| 0000000018 | late | 0.0209 |
| 0000000019 | late | 0.9369 |
| 0000000020 | late | 0.0209 |
| 0000000021 | late | 0.9369 |
| 0000000022 | late | 0.0209 |
| 0000000023 | late | 0.0209 |
| 0000000024 | late | 0.0209 |
| 0000000025 | late | 0.0209 |
| 0000000026 | late | 0.0209 |
| 0000000027 | late | 0.0209 |
| 0000000028 | late | 0.0209 |
| 0000000029 | late | 0.0209 |
| 0000000030 | late | 0.0209 |
| 0000000031 | late | 0.9369 |
| 0000000032 | late | 0.0209 |
| 0000000033 | late | 0.0209 |
| 0000000034 | late | 0.9369 |
| 0000000035 | late | 0.9369 |
| 0000000036 | late | 0.0209 |
| 0000000037 | late | 0.0209 |
| 0000000038 | late | 0.0209 |
| 0000000039 | late | 0.0209 |
| 0000000040 | late | 0.9369 |
| 0000000041 | late | 0.0209 |
| 0000000042 | late | 0.0209 |
| 0000000043 | late | 0.0209 |
| 0000000044 | late | 0.9369 |
| 0000000045 | late | 0.0209 |
| 0000000046 | late | 0.0209 |
| 0000000047 | late | 0.0209 |
| 0000000048 | late | 0.0209 |
| 0000000049 | late | 0.9369 |
| 0000000050 | late | 0.0209 |
| 0000000051 | late | 0.9369 |
| 0000000052 | late | 0.0209 |
| 0000000053 | late | 0.0209 |
| 0000000054 | late | 0.0209 |
| 0000000055 | late | 0.9369 |
| 0000000056 | late | 0.0209 |
| 0000000057 | late | 0.0209 |
| 0000000058 | late | 0.0209 |
| 0000000059 | late | 0.9369 |
| 0000000060 | late | 0.9369 |
| 0000000061 | late | 0.9369 |
| 0000000062 | late | 0.0209 |
| 0000000063 | late | 0.0209 |
| 0000000064 | late | 0.9369 |

## What the reviewer does

1. Confirm every row is synthetic and that the stamp above is intact.
2. Read the gate. A weight of 0.00 means the graph overlay was cut.
3. Sign the draft, or discard it. Nothing in this folder files or transmits it.
