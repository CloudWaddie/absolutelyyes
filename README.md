# absolutelyyes — Maybenot vs. a SOTA fingerprinting attacker

An end-to-end, reproducible harness that pits **traffic-analysis defenses** (Maybenot, the
state-machine padding framework behind Mullvad's DAITA) against **website-fingerprinting
attackers**, including a multi-channel conv+attention attacker built for this project.

Both sides are measured on the same traces, with the same splits, so the numbers are comparable.

## What is here

```
tools/          collection, attack, and evaluation code
  collect_pcap.py   headless Chromium + root packet capture -> trace files
  proxy.py          alternative chunk-level logging CONNECT proxy (no root)
  sites10.yaml      60 monitored classes x 10 subpages + 60 unmonitored sites
  attack_sota.py    multi-channel TCN + attention attacker, optional LightGBM ensemble
  kfp.py            k-fingerprinting reimplementation (n-gram TF-IDF + random forest)
  eval_attack.py    runs Maybenot's DF / RF / DF-TikTok scripts and records accuracy
  overhead.py       bandwidth / latency / padding-fraction overhead from simulated traces
defenses/       Maybenot defense files (.def) and simulator configs
docs/           research plans: attacker design, dataset design, evaluation protocol
results/        measured overhead numbers (JSON)
data-samples/   a few collected traces so the format is concrete
```

## Defense side (Maybenot)

Built from source (`maybenot-io/maybenot`, crates `maybenot-cli` and `maybenot-simulator`).
Defenses used, as machine strings accepted by `maybenot fixed`:

| Defense | Command | Notes |
|---|---|---|
| FRONT | `front 100 1000 2000 6` | light, ~2% bandwidth overhead |
| Interspace | `interspace_client` / `interspace_server` | ~58% |
| RegulaTor | `regulator_client 6 1000` / `regulator_server 1 1 0.5 2000 100` | delay-heavy |
| Tamaraw | `tamaraw 0.2 1000` | heavy padding rate; tune down for a realistic point |
| Break-Pad | `break_pad_client` / `break_pad_server` | heavy |
| Generated / ephemeral | `maybenot search` -> `maybenot combo` | randomized per trace, DAITA-style |

Simulation uses a 60k `trace_length` with `stop_after_all_normal_packets_processed = true`;
without that flag the machines keep padding after real traffic ends and overhead numbers are
meaningless (this bit us: see `docs/evaluation-protocol.md`, §2).

## Attack side

- **DF** (Sirinam et al., CCS'18), **RF** (Shen et al., USENIX Sec'23), **DF-TikTok** — the
  scripts shipped by Maybenot's repo. `rf.py` calls `.cuda()` unconditionally and dies on a
  CPU-only machine; `tools/eval_attack.py` runs a patched CPU copy.
- **k-FP** — bag of packet n-grams, TF-IDF, random forest.
- **SOTA attacker** — 6 channels (direction, signed log size, inter-arrival, same-direction
  inter-arrival, cumulative signed bytes, elapsed time), strided conv stem, four dilated
  residual blocks, two self-attention blocks, attention pooling; optional LightGBM ensemble on
  information-leakage features.

## Reproducing

```bash
# defenses
git clone https://github.com/maybenot-io/maybenot && cd maybenot
cargo build --release -p maybenot-cli -p maybenot-simulator
./target/release/maybenot fixed --output ../front.def --client "front 100 1000 2000 6" \
    --server "front 100 1000 2000 6" --seed a
./target/release/maybenot sim -c ../defenses/sim-long.toml -i ../front.def -o ../out/front

# collect your own traces (needs sudo for tcpdump)
sudo apt-get install -y tcpdump
python collect_pcap.py --sites sites10.yaml --out data/own --visits 3 --subpages 10

# attacks
python attack_sota.py --data data/own --epochs 60 --gbr
python kfp.py --data data/own -c 60 -p 10 -s 3
python eval_attack.py df data/own key-name
```

## Measured overhead (BigEnough, 1900 traces, 60k cap, padding stops with real traffic)

| Defense | Bandwidth overhead | Median duration | Padding fraction |
|---|---|---|---|
| FRONT | +2.3% | 26.3 s | 2.2% |
| RegulaTor | +22.5% | 8603 s | 18.4% |
| Interspace | +58.1% | 26.3 s | 36.7% |
| generated (55 machines, 1900 combos) | +55.9% | 26.6 s | 35.8% |
| Break-Pad | +413.8% | 20.7 s | 81.6% |
| Tamaraw (`0.2 1000`) | +616.8% | 1888 s | 86.4% |

## Caveats

- The Maybenot simulator is a **simulator**: fixed delay, no congestion, no blocking semantics,
  and it silently drops or merges packets whose timing violates its network model (~25% on
  BigEnough). Defended and undefended sets are therefore always compared through the same
  pipeline (a `noop` defense run), never against raw traces.
- Tor cells (BigEnough) and TLS-over-TCP packets (self-collected) are different traffic; do not
  compare accuracies across the two datasets.
- Self-collected traces come from a datacenter IP on a single day: no drift measurement, and
  some sites serve block/CAPTCHA pages.
- Research plans in `docs/` were produced by Devin sessions; their literature figures are from
  memory and must be verified before citation.
