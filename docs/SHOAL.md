# Shoal and Drift: padding in Maybenot

This is an offline Maybenot experiment only. No DAITA client, server, integration
or deployed traffic was involved. We treat extra packets as a cost to measure
rather than a hard constraint. The two constraints for this experiment are no
intentional blocking and low queueing risk for ordinary traffic.

**Drift B is the most promising candidate for further testing on links with
headroom.** It reduced identification from 42.99% to 39.06%, or 70 fewer
correct identifications in 1,782 visits. The paired site-bootstrap 95% interval
for the reduction was 0.45–7.30 percentage points. Its worst-seed p95 peak
queueing estimate was 6.82 ms on the 10/50 Mbps stress profile, versus
39.48 ms for Ripple. It is **not** a universal low-latency replacement: it
increased the frequency of delayed visits under Maybenot’s own 1,000 packets/s
limit. Shoal 450 bought just seven fewer identifications than Drift B, but had
much larger queueing spikes. No candidate established low delay at every
capacity.

| Definition | Identification | Added packets (mean of three seeds) |
|---|---:|---:|
| No-op | 64.09% | 0% |
| Ripple | 42.99% | 18.59% |
| Shoal 100 | 45.40% | 71.99% |
| Shoal 240 | 40.01% | 105.27% |
| Shoal 450 | 38.66% | 121.14% |
| Shoal Paced | 44.44% | 145.62% |
| Shoal Gentle | 45.68% | 135.00% |
| Shoal Asym | 48.09% | 93.62% |
| [Drift B](../defenses/drift-b.def) | 39.06% | 88.09% |
| Drift D | 43.83% | 72.69% |
| Drift F | 44.28% | 52.51% |

Sources: [Shoal accuracy](../results/shoal-privacy.json), [Drift accuracy](../results/drift-privacy.json),
[Shoal costs](../results/shoal-costs.json), [Drift costs](../results/drift-costs.json).

## Privacy test design

The baseline and the new runs use the [corrected replay](RESULTS.md) and
the same network retrained on each simulated condition: 99 labels, 3,639
fit rows, 519 validation rows and 1,782 held-out visits, 12 epochs, simulator
and model seed 0. We verified both control hashes against the earlier replay.
Lower identification is better. This is a closed-set, single-model diagnostic,
not the percentage of all web browsing that could be identified. The three
replay seeds are for packet and timing costs only.

We tested all six Shoal variants. For Drift we screened six spacing profiles
for queueing risk and selected B, D and F for the privacy check before seeing
their accuracy scores. A, C and E have cost measurements only. Results are
exploratory: the same test partition has been used repeatedly, and paired
site-bootstrap intervals are not adjusted for the number of comparisons.
Fresh captures and repeated model seeds are needed to confirm a winner.

The network observes at most 2,000 packets, but costs include every event.
Of the 1,782 held-out visits, that window cut off 148 for Shoal 450 and 157
for Paced, versus 94 for Drift B, 89 for D and 78 for F. A longer observation
window could change the ranking.

## How Shoal works

Each endpoint runs a 13-state machine. A normal send or receive starts the first
phase. Each phase samples a rate band, then independently samples each padding
timeout within that band. The machine draws a packet limit between one quarter
and all of the phase budget. The probabilities of continuing after the first
three phases are 100%, 75% and 50%; the fourth always ends. The simulator's
framework limits and stopping rule can terminate padding sooner. All actions
are `SendPadding` with `replace: true` and `bypass: false`. There is no
`BlockOutgoing` action, traffic classification or dependence on the site label.

| Variant | Client / server phase budget | Minimum spacing, client / server | Normal send reschedules padding |
|---|---:|---:|---|
| Shoal 100 | 100 / 100 | 150 / 150 µs | No |
| Shoal 240 | 240 / 240 | 150 / 150 µs | No |
| Shoal 450 | 450 / 450 | 150 / 150 µs | No |
| Paced | 240 / 240 | 2,400 / 480 µs | Yes |
| Gentle | 240 / 240 | 4,800 / 960 µs | Yes |
| Asym | 32 / 240 | 8,200 / 720 µs | Yes |

The three unpaced variants use 150–450, 350–1,250 and 900–3,600 µs bands.
The others use 1–1.5, 1.5–3 and 3–6 times their endpoint minimum, respectively.
Band probabilities are 37.5%, 37.5% and 25%. When a paced endpoint sends
ordinary data, it redraws the pending timeout within its current band without
resetting the phase's packet limit. This leaves a quiet interval after each
normal send. It does not measure actual queue depth or available bandwidth.

## How Drift differs

Drift samples one spacing distribution per endpoint. Every padding send
draws a fresh lognormal delay (log standard deviation 1.6) on top of a minimum
gap. The total timeout is clipped at 40 ms. The median of the unclipped
random component is 0.2×, 1× or 4× a configuration-specific scale, chosen
with probabilities 25%, 50% and 25%. The send limit is sampled uniformly from
12 to the endpoint cap. Unlike Shoal, there are no phase changes.

| Drift | Minimum gap up / down (µs) | Scale up / down (µs) | Cap up / down | Reschedule after normal sends |
|---|---:|---:|---:|---|
| A | 2,600 / 340 | 2,400 / 360 | 180 / 600 | Neither |
| B | 3,200 / 280 | 3,000 / 280 | 220 / 820 | Both |
| C | 4,800 / 420 | 3,200 / 400 | 150 / 780 | Server |
| D | 5,000 / 230 | 1,350 / 230 | 160 / 920 | Client |
| E | 7,000 / 600 | 1,800 / 440 | 120 / 640 | Neither |
| F | 4,000 / 370 | 3,200 / 500 | 128 / 460 | Client |

## Normal traffic versus padding tails

No-op, Ripple and all twelve variants each used the [same 5,940 distinct
captures](../results/replay-audit.json) at three simulator seeds. No trace
hit the 60,000-packet simulator cap. In every condition, all 2,896,652 normal
packet timestamps per seed matched no-op exactly, by direction and ordinal at
the client. This is **not** proof of zero latency on a real link. The simulator
uses a 100,000 packets/s network setting, not an access-link congestion model.

We therefore applied an independent FIFO stress test to the logged events.
Each direction starts empty. For a packet arriving at time `t`, its departure
time is `max(t, previous_departure) + 8 × bytes / bits_per_second`. We compare
each normal packet's departure time with the corresponding no-op departure
time and take the largest increase in each visit. Padding after the last
normal packet cannot inflate this measure. The table reports the **worst
of three per-seed percentiles** over visits, not a percentile over all packets.

| Variant | 10/50 Mbps p95 | 10/50 Mbps p99 | 50/200 Mbps p95 | 10/50 Mbps worst visit |
|---|---:|---:|---:|---:|
| Ripple | 39.48 ms | 60.99 ms | 0.57 ms | 98.83 ms |
| Shoal 100 | 131.84 ms | 185.37 ms | 0.73 ms | 325.08 ms |
| Shoal 240 | 186.86 ms | 258.71 ms | 0.85 ms | 783.41 ms |
| Shoal 450 | 205.84 ms | 328.95 ms | 0.82 ms | 1,017.94 ms |
| Paced | 14.77 ms | 56.80 ms | 0.22 ms | 339.21 ms |
| Gentle | 5.68 ms | 24.99 ms | 0.21 ms | 152.22 ms |
| Asym | 2.27 ms | 5.68 ms | 0.16 ms | 62.25 ms |
| Drift A | 10.22 ms | 23.86 ms | 0.23 ms | 116.72 ms |
| Drift B | 6.82 ms | 19.07 ms | 0.21 ms | 102.24 ms |
| Drift C | 7.95 ms | 18.18 ms | 0.23 ms | 90.88 ms |
| Drift D | 5.68 ms | 13.63 ms | 0.20 ms | 123.30 ms |
| Drift E | 6.82 ms | 14.77 ms | 0.23 ms | 76.57 ms |
| Drift F | 4.54 ms | 11.36 ms | 0.20 ms | 74.98 ms |

Rates are upload/download. The table assumes every event consumes 1,420 bytes,
a sensitivity scenario, **not** an observed packet size. With the simulator's
514 bytes, Asym's worst-seed p95 on 10/50 Mbps is 0.34 ms. The
[Shoal](../results/shoal-latency.json) and [Drift](../results/drift-latency.json)
results contain both sizes and both link speeds.
These are post-processing estimates without TCP feedback, cross traffic, loss,
queue management, scheduling jitter or competing flows. No page-load latency,
RTT change or actual byte overhead was measured.

Simulated duration is different again. The primary replay requests a stop
when normal traffic ends. A [seed-0 sensitivity run](../results/shoal-drain.json)
let all machines finish instead. For Asym this changed packet overhead from
93.46% to 96.18% and p95 extra trace duration from 0.88 s to 1.70 s. Gentle
had a 6.84 s p95 padding tail with full drain. For [Drift B, D and F](../results/drift-drain.json)
the full-drain p95 tails were 2.38, 1.29 and 1.51 s respectively. Extra cover
traffic can cost radio time even after the application is done. Model scores
use the primary stopping rule, not these full-drain replays.

## Native bottleneck sensitivity

We repeated the simulated no-op and privacy-tested definitions at seed 0 with
the simulator's own packet limit set to 1,000 or 5,000 packets/s. These are
**separate tests**, not link-speed conversions of the FIFO scenarios. We compare
normal packet timestamps by direction and ordinal against a fresh no-op under
the same limit, taking the largest positive shift per visit. The logs contain
no packet ID, so ordinal matching assumes ordering within each direction.

The pinned [simulator network model](https://github.com/maybenot-io/maybenot/blob/539f6457830b8d720af2a0c5b68010fe350e4012/crates/maybenot-simulator/src/network.rs#L97-L118)
uses a one-second window per direction. It computes a penalty for each packet
above the threshold and can [propagate the accumulated delay](https://github.com/maybenot-io/maybenot/blob/539f6457830b8d720af2a0c5b68010fe350e4012/crates/maybenot-simulator/src/network.rs#L372-L385)
to later events. The resulting outliers are not predictions of physical queue
times. They do show why a nonblocking definition alone cannot guarantee low
latency in simulation.

At [5,000 packets/s](../results/native-5000pps.json) none of the ten tested
conditions showed a positive normal packet shift relative to the matching no-op.
At [1,000 packets/s](../results/native-1000pps.json), Ripple delayed at least
one ordinary packet on 44 of 5,940 visits. Shoal 450 did so on 540 visits
(p95 peak shift 13.422 s). Drift F did so on 99 visits. Its p95 was zero,
but its p99 was 1.129 s. Drift B affected 453 visits (p95 914 ms, p99 16.188 s).
The comparison under this constraint measures
timing only, not identification accuracy. In 166 visits the 1,000 packets/s
no-op already had later normal packets than the 100,000 packets/s no-op.
Restricting the comparison to the other 5,774 visits, Ripple introduced a
positive shift in 1, Shoal 450 in 472, Drift B in 357, D in 207 and F in 31.
The differences are therefore not solely due to congestion present in the
unprotected traces.

## Reproduce the cost and latency tests

Use the [pinned simulator build and input audit](../README.md) in a fresh
working directory. After generating the definitions, run this block instead
of the standard twelve-condition loop. The latency script needs NumPy
(tested with 2.5.5). It aborts if normal packet times or counts differ.

```bash
names=(ripple shoal-100 shoal-240 shoal-450 shoal-paced shoal-gentle shoal-asym)
for seed in 0 1 2; do
    bash "$repo/tools/replay.sh" maybenot/target/release/maybenot replay "$seed" noop "${names[@]}" || exit 1
done
python3 "$repo/tools/replay_cost.py" replay 0 1 2 > shoal-costs.json
python3 "$repo/tools/replay_latency.py" replay "${names[@]}" > shoal-latency.json
python3 -B -m unittest discover -s "$repo/tools" -p 'test_*.py'
```

For the [Drift costs](../results/drift-costs.json) and [link simulations](../results/drift-latency.json),
use a fresh replay directory, `names=(drift-a drift-b drift-c drift-d drift-e drift-f)`
and distinct output filenames. The [Shoal cost file](../results/shoal-costs.json)
includes trace hashes, window counts, padding totals and cap checks.
For the drain sensitivity run use a
separate output tree, the same seed-0 definitions and config, changing only
`stop_after_all_normal_packets_processed` to `false`. Pass the changed file as
`SIM_CONFIG=/absolute/path/to/file.toml` to `replay.sh`. For each native
bottleneck test instead set both `network.packets_per_sec` endpoints to the
same limit in a copy of `replay.toml`, keeping the original stopping rule.
Run seed 0 with no-op and the following definitions, then summarize:

```bash
names=(ripple shoal-100 shoal-240 shoal-450 shoal-paced shoal-gentle shoal-asym drift-b drift-d drift-f)
SIM_CONFIG="$work/limited.toml" bash "$repo/tools/replay.sh" maybenot/target/release/maybenot replay 0 noop "${names[@]}"
python3 "$repo/tools/replay_latency.py" replay "${names[@]}" --seeds 0 --native
```
