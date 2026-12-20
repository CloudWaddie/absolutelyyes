# Drift B: a shared budget for normal and padding sends

This Maybenot-only experiment asks whether Drift B can back off on busy
connections without adding a blocking action. The original [Drift B
definition](../defenses/drift-b.def) is unchanged. No DAITA software, deployed
traffic or live VPN was used.

**None of the seven variants beat Drift B on identification accuracy.**
Light is the clearest low-delay tradeoff. Across three simulation seeds it
reduced the number of visits with any added delay under the 1,000 packets/s
constraint by 88.4%, but the model correctly identified 5.01 percentage
points more visits on the standard replay. Wide is the more promising
compromise for a further test. It avoided 1,001 of 1,415 delayed trace runs
and introduced none. Its privacy estimate is based on only one simulator seed.

## Privacy results

The [matched check](../results/guard-privacy.json) uses the same model
architecture and split as the [earlier study](RESULTS.md#matched-privacy-check),
retrained separately per condition. Lower identification is better. The
intervals use 10,000 paired site resamples and are exploratory, not corrected
for selecting among variants. A range crossing zero does not establish
equivalence.

| Profile | Identification, seed 0 | Change from Drift B (percentage points) | 95% interval |
|---|---:|---:|---:|
| Drift B | 39.06% | — | — |
| Wide | 41.86% | +2.81 | −0.28 to +5.78 |
| Ease | 41.92% | +2.86 | −0.39 to +6.06 |
| Guard | 44.44% | +5.39 | +1.85 to +8.98 |
| Coast | 46.07% | +7.02 | +3.54 to +10.55 |
| Glide | 46.35% | +7.30 | +4.10 to +10.49 |
| Light | 46.63% | +7.58 | +3.93 to +11.22 |
| Reserve | 47.08% | +8.03 | +4.27 to +11.73 |

For the [replication](../results/guard-replication.json), only the simulator
seed varies. The model seed, training procedure and 1,782 test visit IDs
remain fixed. The same 99 site labels appear in each run; we average each
site's results across the seeds before resampling sites. Light's mean increase
was **5.01 points** (95% interval 2.62–7.37). This is not a replication on
fresh sites, dates or model initializations.

| Simulator seed | Drift B | Light |
|---|---:|---:|
| 0 | 39.06% | 46.63% |
| 1 | 43.71% | 46.02% |
| 2 | 39.45% | 44.61% |
| Mean | 40.74% | 45.75% |

The identification results use the standard high-capacity simulation, **not**
the constrained timing runs. They do not estimate identification on a
congested link. The model observes up to 2,000 packets; at seed 0 that window
cut off 94 held-out traces for Drift B and 77 for Light. The repeated use of
this split and unverified final page contents limit generalization.

## Why change the send budget?

On the 4,158 development captures, 335 visits had a later normal packet with
Drift B than with no-op at Maybenot's 1,000 packets/s setting. All 335 also
exceeded 1,000 incoming packets in a rolling second of the corresponding
high-capacity Drift B replay. Only 23 crossed that threshold on upload. This
points to the server padding schedule as the first place to intervene.

Drift B redraws its padding timeout on a normal send, but only a padding send
consumes the machine's padding limit. The guard instead draws a shared credit
count when the first normal send or receive arms the machine. Each **subsequent**
local normal send or machine padding send consumes one credit. At zero, the
machine explicitly cancels the pending padding action. The single-stage
profiles stop padding; two other profiles test a slower second stage.
Tunnel notifications and received packets do not spend credits. The guard
neither blocks normal traffic nor measures link capacity. It is a one-shot
budget per machine initialization, not a sliding-window limiter or a policy
for long-lived tunnels.

| Profile | Server credits | Server minimum gap / scale (µs) | Client |
|---|---:|---:|---|
| Drift B | 12–820 padding only | 280 / 280 | Original |
| [Wide](../defenses/drift-b-wide.def) | 12–820 | 280 / 280 | Original |
| [Guard](../defenses/drift-b-guard.def) | 80–500 | 280 / 280 | Original |
| [Light](../defenses/drift-b-light.def) | 40–300 | 280 / 280 | Original |
| [Glide](../defenses/drift-b-glide.def) | 60–720 | 520 / 640 | Original |
| [Reserve](../defenses/drift-b-reserve.def) | 100–760 | 920 / 700 | 60–300 shared credits, 3,600 / 2,200 µs |
| [Coast](../defenses/drift-b-coast.def) | 40–300 then 12–520 padding | 280 / 280 then 1,350 / 1,200 | Original |
| [Ease](../defenses/drift-b-ease.def) | 80–500 then 12–320 padding | 280 / 280 then 2,400 / 1,800 | Original |

The original client has a 12–220 padding limit and 3,200 / 3,000 µs minimum
gap / scale. The [spacing distribution](SHOAL.md#how-drift-differs) and
random choice of rate band are unchanged for the initial stage. After
cancellation, Coast and Ease arm a slower timer on the next normal send,
normal receive or local padding send. That phase has a single rate band;
normal sends redraw the timeout but only padding consumes the final limit.
Neither profile can return to its fast stage. The counter truncates a uniform
draw to an integer, whereas the original action limit rounds. Nominal ranges
are bounds, not the amount ultimately emitted. Keeping the original client
definition does not guarantee identical packet counts when the server changes.

## Where the latency improvement holds

Each row covers the [same 5,940 captures](../results/replay-audit.json) under
three simulator seeds. A visit counts as delayed if any normal packet's logged
time is later than the matching no-op packet, by direction and ordinal. The
peak is the largest positive shift per visit. The table uses the highest
per-seed p99 and maximum, not a pooled percentile. Packet cost is the mean
ratio of added packet counts to no-op at the standard 100,000 packets/s setting.

| Profile | Extra packets | Delayed visits at 1,000 packets/s (seeds 0 / 1 / 2) | Worst p99 peak | Worst single peak |
|---|---:|---:|---:|---:|
| Drift B | 88.09% | 453 / 484 / 478 | 19,767 ms | 203,198 ms |
| Wide | 72.69% | 126 / 142 / 146 | 2,554 ms | 22,486 ms |
| Guard | 60.90% | 73 / 78 / 86 | 747 ms | 20,825 ms |
| Light | 44.98% | 47 / 53 / 64 | 32 ms | 21,673 ms |
| Glide | 63.28% | 87 / 102 / 106 | 1,952 ms | 24,806 ms |
| Reserve | 64.29% | 93 / 108 / 106 | 2,110 ms | 22,292 ms |
| Coast | 82.24% | 196 / 195 / 191 | 12,661 ms | 141,703 ms |
| Ease | 81.65% | 187 / 191 / 203 | 9,998 ms | 94,333 ms |

[Native delay results](../results/guard-1000pps.json) and [packet costs](../results/guard-costs.json).
Across the three seeds, Light reduced delayed trace runs from 1,415 to 164
(88.4% fewer). This is a paired comparison, not 17,820 independent visits:
Light introduced no newly delayed visit relative to Drift B in any seed.
Of the 5,774 visits per seed that did not already experience a shift under
the constrained no-op compared with high-capacity no-op, only 4 / 3 / 4
had a new shift under Light, versus 357 / 377 / 365 under Drift B.

The two-stage profiles performed worse on this check. Coast avoided 1,036
of Drift B's delays but introduced 203 in other runs. Ease avoided 1,020
and introduced 186. A smaller total count does not imply that every visit
improved.

The [native one-second bottleneck model](SHOAL.md#native-bottleneck-sensitivity)
can accumulate delays. The extreme numbers above are simulator sensitivity
results, **not** predictions of network or page-load latency. At [5,000
packets/s](../results/guard-5000pps.json), no profile shifted a normal packet
later in seed 0. At 100,000 packets/s all normal packet times matched across
the three seeds. All runs retained normal counts and stayed below the
60,000-packet simulator cap.

An independent [FIFO stress test](../results/guard-fifo.json) gives a more
modest result. At 10 Mbps up, 50 Mbps down and 1,420 assumed bytes per event,
Light's worst-seed p95 peak remained 6.82 ms, the same as Drift B, and its
p99 fell from 19.07 to 17.04 ms. Reserve achieved 4.54 and 9.09 ms respectively.
This estimate serializes events without TCP feedback or competing traffic.
The [full-drain check](../results/guard-drain.json) also matters: at seed 0
letting outstanding padding finish raised Light's extra packets from 45.16%
to 51.09%. Its p95 extra trace duration was 2.38 s with full drain, the same
as Drift B. This is padding after normal traffic, not application delay.

## Reproducing simulator measurements

Follow the [pinned build and input audit](../README.md) through the generator
step. Use a new directory per condition, each initialized by `replay_audit.py`.
Set `high` to the standard replay directory and `low` to a second, identical
input directory. Copy `defenses/replay.toml` to `$work/limited.toml` and change
only `network.packets_per_sec` to `[1_000, 1_000]`. NumPy is required for
the latency summaries. Run with Bash:

```bash
set -euo pipefail
names=(drift-b drift-b-{guard,glide,reserve,light,wide,coast,ease})
sim="$work/maybenot/target/release/maybenot"
for seed in 0 1 2; do
    bash "$repo/tools/replay.sh" "$sim" "$high" "$seed" noop "${names[@]}"
    SIM_CONFIG="$work/limited.toml" bash "$repo/tools/replay.sh" "$sim" "$low" "$seed" noop "${names[@]}"
done
python3 "$repo/tools/replay_cost.py" "$high" 0 1 2 > guard-costs.json
python3 "$repo/tools/replay_latency.py" "$high" "${names[@]}" > guard-fifo.json
python3 "$repo/tools/replay_latency.py" "$low" "${names[@]}" --native \
    --unconstrained "$high" --control drift-b > guard-1000pps.json
python3 -B -m unittest discover -s "$repo/tools" -p 'test_*.py'
cargo test --manifest-path "$work/maybenot/Cargo.toml" --locked --release -p maybenot --example padding
```

For the two sensitivity checks use fresh replay directories and seed 0 only.
Change the original config to `[5_000, 5_000]` for the native check or set
`stop_after_all_normal_packets_processed = false` for the full-drain check.
