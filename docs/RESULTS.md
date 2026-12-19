# Results: our attacker vs. Maybenot

All numbers from **traces we collected ourselves** on a Linux cloud box (headless Chromium,
root packet capture, cold cache per visit, QUIC disabled), then replayed through the Maybenot
simulator. Nothing here is BigEnough or Tor.

## Dataset

| Property | Value |
|---|---|
| Classes | 104 monitored (28 adult, 76 other) + 60 unmonitored |
| Subpages per class | 10 |
| Visits per subpage | 3–10 (8,600+ usable traces) |
| Total traces | 9,076 |
| Split | unseen subpages, 8:2 (6,349 train / 2,727 test) |
| Chance accuracy | 0.96% |

## The attacker

Multi-channel dilated TCN with self-attention (6 channels: direction, signed log size,
inter-arrival, same-direction inter-arrival, cumulative signed bytes, elapsed time; strided
stem; four dilated residual blocks; attention over 250 tokens), plus a LightGBM ensemble over
information-leakage features.

**Clean accuracy: 74.8%** (95% CI 73.1–76.4) at 35 epochs; **70.9%** at the 12-epoch budget used
for all defense rows below. Data volume is still the binding constraint: 2,876 → 9,076 traces
moved accuracy 61.4% → 74.8%.

## Result 1 — attacker retrained on defended traces (adaptive, strongest attacker)

| Defense | Bandwidth | Median load | Accuracy | Drop |
|---|---|---|---|---|
| none | — | 1.35 s | **70.9%** | — |
| FRONT light | +18.9% | 1.35 s | 62.0% | −8.9 |
| FRONT heavy | +34.9% | 1.35 s | 61.5% | −9.4 |
| Interspace | +346.2% | 1.35 s | 59.7% | −11.2 |
| Generated / ephemeral | +132.7% | 1.40 s | 43.1% | −27.8 |
| RegulaTor | +13.4% | 200.3 s | 35.5% | −35.4 |

## Result 2 — attacker trained clean, pointed at defended traffic (blind attacker)

| Defense | Accuracy | Drop |
|---|---|---|
| none | **71.8%** | — |
| FRONT light | 21.5% | −50.3 |
| FRONT heavy | 12.0% | −59.8 |
| Generated / ephemeral | 12.8% | −59.0 |
| Interspace | 5.4% | −66.4 |
| RegulaTor | 2.9% | −68.9 |

## Reading

- **Randomization wins per byte.** The generated ephemeral set buys a 27.8-point drop for 133%
  bandwidth; Interspace buys 11.2 points for 346%. Same family of mechanism, ~3× the cost, less
  than half the effect.
- **FRONT is cheap and weak**: ~9 points for +19% bandwidth, consistent with the literature.
- **RegulaTor's headline drop is bought with unusable latency** (200 s median load time).
- **A blind attacker collapses** under every defense. If the adversary cannot train on defended
  traffic, even FRONT is worth 50 points. This is the case that matters for a deployed VPN, and
  it is the strongest argument for defenses of this class.

## Method notes

- Every row uses the same simulator pipeline; the baseline is a `noop` defense run, never raw
  traces. Raw traces and simulated traces differ by ~25% of packets because the simulator drops
  or merges packets whose timing violates its fixed-delay network model.
- Maybenot's default padding budgets (1,000–3,000 packets) are sized for long Tor circuits. Our
  page loads average 499 packets, so untuned settings produce absurd overheads (Interspace at
  +346% is already tuned down). Operating points are stated with each row.
- 12 epochs for every defense row; the 74.8% clean number uses 35 epochs, so it is not directly
  comparable to the table's baseline row.
- No open-world result is reported here: 60 unmonitored sites cannot support TPR at 1% FPR.
- Single vantage point, single day, datacenter IP. No drift measurement.
