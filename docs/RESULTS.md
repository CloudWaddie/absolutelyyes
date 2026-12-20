# Maybenot simulation results

## Withdrawn comparison

The original 99-class comparison selected files by matching four digits anywhere
in the filename. The same digits can describe the class, subpage or visit. The
[reconstructed audit](../results/replay-audit.json) found **4,997 unique captures
in 5,940 rows**, including 3,560 rows with the wrong subpage index. All 5,940
reconstructed entries matched the discarded local copies byte for byte.

| Old split | Held-out indices | Test rows | Also in training pool | Sourced outside held-out indices |
|---|---|---:|---:|---:|
| Project model | 2, 4, 8 | 1,782 | 483 | 861 |
| Reference fold 0 | 8, 9 | 1,188 | 14 | 1,163 |

These are source-capture overlaps, not necessarily identical randomized simulator
outputs. The project model also reserved part of its training pool for validation.
The scores of 87.3% on raw inputs and 83.0%, 72.3% and 74.1% on simulated no-op
and FRONT variants are **withdrawn**, as is the ranking against DF, RF and TikTok.
No completed size ablation establishes why the scores differed.

## Corrected replay

The archive contains 9,082 monitored logs across 104 labels. For each of the 99
labels with at least six visits for every one of ten requested paths, the replay
uses the first six actual visit IDs within each parsed subpage. That gives 5,940
unique SHA-256 digests, zero index mismatches and zero train/test digest overlap
under either partition. This checks recorded identities, not the contents returned
by websites. The background list changed during collection, so the archive's 234
background logs cannot establish an open-world operating point.

### What Ripple changes

Each endpoint waits for its first normal send or receive, chooses one of three
lognormal spacing distributions, and draws a uniform action limit from 4 to 92.
Padding repeats until that limit, then the machine terminates. The limit is local
to the machine and does not rely on the simulator's budget. There is no blocking
action. The definition needs cooperation at both endpoints.

The five earlier prototypes run on the client only. Their trigger is `TunnelSent`,
which can include padding. `tail-l` starts on a send, not at page completion. The
simulator dealer overrides nonzero machine allowances and applies framework
fractions; an allowance is **not** a hard ceiling. The simulation requests a stop
after normal traffic. It cannot measure arbitrary post-session cover traffic.

The [upstream simulator](https://github.com/maybenot-io/maybenot/blob/539f6457830b8d720af2a0c5b68010fe350e4012/crates/maybenot-cli/src/tweak/sim.rs#L399-L418)
writes 514 for every logged packet size. The no-op comparison therefore goes
through the same simulator. Added packets are a ratio of totals, not measured
network bytes. Trace end is the last logged timestamp, not browser latency.
The model window and simulator cap are different: 2,000 and 60,000 packets.

### Matched replay costs

The [three simulator seeds](../results/replay-costs.json) yielded 213,840 outputs
(5,940 × 12 × 3). Each row below averages three per-seed statistics. The last
column is the 95th percentile of paired end-time differences from the same seed's
no-op. It is not a percentile of application delays.

| Configuration | Extra packets | Median end (s) | P95 end change (s) |
|---|---:|---:|---:|
| No-op | 0.00% | 1.305 | 0.000 |
| FRONT light | 19.68% | 1.305 | 0.000 |
| Ripple | 18.59% | 1.310 | 0.107 |
| FRONT heavy | 35.74% | 1.305 | 0.000 |
| Generated pool | 131.10% | 1.365 | 0.241 |
| RegulaTor low | 13.42% | 183.350 | 1102.997 |
| Interspace (truncated) | 346.10% | 1.305 | <0.001 |
| pad-l | 4.74% | 1.308 | 0.030 |
| pad-h | 7.40% | 1.316 | 0.059 |
| burst-l | 5.06% | 1.312 | 0.040 |
| padd-l | 19.59% | 1.335 | 0.120 |
| tail-l | 65.74% | 2.500 | 20.933 |

No-op retained all 2,896,652 original packet records in each seed, with the same
counts per direction for each input. Interspace hit the cap and lost normal
packets on one trace per seed; all other configurations retained the normal
counts. These checks do not establish identical packet timing or contents.
Ripple used fewer packets in aggregate than FRONT light in all three replays,
but had a higher observed worst-case padding count (184 vs 148 across both ends)
and a longer tail. Its two endpoints never exceeded 92 padding packets each.

For one coarse diagnostic, empirical mutual information between the label and
`floor(log2(total packets))` averaged 1.506 bits for no-op, 1.081 for FRONT light
and 1.021 for Ripple. This is a biased, in-sample histogram estimate using one
attribute. It does not measure all leakage or substitute for an accuracy test.

### Matched privacy check

| Simulation | Correct out of 1,782 | Accuracy | Extra packets, seed 0 |
|---|---:|---:|---:|
| No-op | 1,142 | 64.09% | — |
| FRONT light | 946 | 53.09% | 19.72% |
| Ripple | 766 | 42.99% | 18.61% |

[Ripple reduced identification by 10.10 percentage points relative to FRONT
light](../results/replay-privacy.json) (paired site bootstrap 95% interval:
6.62–13.69 points). It reduced identification by 21.10 points relative to no-op.
The narrower conclusion is that it performed better here against this model at
slightly lower aggregate packet cost, not that it dominates FRONT on every cost
or defeats all detectors. See the [standalone report](replay.html).

The offline comparison fixes the existing project network and trains separate
instances for no-op, FRONT light and Ripple. It uses simulation seed 0 and model
seed 0 only. **Three simulator seeds for cost do not mean three model runs per
condition.** The same 3,639 fit, 519 validation and 1,782 test IDs occur in the
same order under all three conditions. The held-out subpage indices are 2, 4 and
8. Validation is a random subset of the training pool, not a separate set of
unseen paths. The test split was used in exploratory work, so this comparison
is not a prospective replication.

The model is the network alone, not the feature ensemble. It sees at most 2,000
packets, with direction but no explicit padding indicator. This cuts off the
ends of 225 no-op, 248 FRONT and 247 Ripple traces across all partitions. Costs
use the full simulator outputs. The fit uses 12 epochs, batch size 64 and the
existing validation-based checkpoint rule, with Python 3.12.3, NumPy 2.5.5 and
PyTorch 2.16.0+cpu. The runtime used four PyTorch threads per job and logged
epoch progress. An earlier attempt with an external thread cap stalled in the
backward pass and contributed no results.

`tools/paired_summary.py` checks each aggregate against the 99 equally weighted
site scores. It takes 10,000 paired resamples of the 99 labels (seed 0), keeping
all 18 test visits per sampled site together. The percentile interval describes
variation across these labels, not new training seeds, dates, captures, network
conditions or a representative population of sites.

## Historical 104-label study

These numbers are from saved JSON, not a new run. This separate study used
9,076 traces (6,349 in the training pool, 2,727 in test), approximately 70:30.
An exact row manifest for this older collection was not saved. The raw
[35-epoch result](../results/sota-9k.json) was 74.77% for the network and
73.30% for the ensemble. It is not the baseline for the simulated rows.

| Simulation | Added packets | Median trace end | Retrained network | No-op-trained network |
|---|---:|---:|---:|---:|
| No-op | — | 1.35 s | 70.88% | 71.80% |
| FRONT light | 18.9% | 1.35 s | 61.97% | 21.45% |
| FRONT heavy | 34.9% | 1.35 s | 61.50% | 11.95% |
| Interspace | 346.2% | 1.35 s | 59.74% | 5.35% |
| Generated pool | 132.7% | 1.40 s | 43.12% | 12.83% |
| RegulaTor low | 13.4% | 200.32 s | 35.50% | 2.90% |

Sources: [simulated costs](../results/overhead_sim2.json), `results/def-*.json`
(12 epochs) and [transfer](../results/transfer.json) (14 epochs). Lower accuracy
means less identification under that particular test. The two model columns use
different training setups. They neither establish a strongest attacker nor isolate
the effect of randomization. The older `bw_overhead_pct` and `lat_overhead_pct`
field names refer to packet counts and median trace duration. There is no evidence
for a general 25% packet loss in the simulator.

The separate BigEnough runs in `overhead.json` and `overhead_long.json` used Tor
traces and different caps. They must not be combined with either browser study.
