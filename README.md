# Maybenot privacy experiments

Offline evaluation of padding defenses on traffic metadata from automated browser visits.
These are **simulations**, not tests of Tor, a deployed VPN, or real users. See
[measured results and corrections](docs/RESULTS.md) or download the
[standalone report](docs/replay.html).

**Latest Drift B tests:** [Shared padding budgets](docs/DRIFT-B.md) reduced
simulated bottleneck delays, but none of the seven variants improved privacy.
Across three simulator seeds, Light reduced delayed visits by 88.4% under the
1,000 packets/s limit. On the standard replay, identification rose from 40.74%
to 45.75%. The original machine remains available unchanged.

**Earlier single-seed comparison:** [Drift B](defenses/drift-b.def) reduced identification
from 43.0% with Ripple to 39.1% at 88.1% extra packets. It reduced estimated
queueing on the tested FIFO links but performed worse under Maybenot's tight
1,000 packets/s limit. See the [full comparison and constraints](docs/SHOAL.md).

In the corrected 99-label check, the same network retrained separately on each
simulation identified **64.1%** of held-out visits with no padding, **53.1%** with
FRONT light and **43.0%** with Ripple. This is a single model seed. Ripple added
slightly fewer packets on average, but more in the worst case and with a longer
simulated tail.

**Correction:** the original 5,940-row comparison accidentally reused captures across
subpages. Its accuracy scores and detector ranking are withdrawn. The separate 9,076-row
study did not use that sampling code, but its split was about 70:30, not 80:20. Neither
study establishes state-of-the-art performance.

## What's included

- [Drift B shared budgets](docs/DRIFT-B.md): seven variants that count ordinary
  traffic against padding credits, with matched bottleneck and queue measurements.
- [Ripple](defenses/ripple.def): a bounded, two-sided padding machine, with the
  [Rust generator](tools/padding.rs) for it and five exploratory client-only variants.
- [Shoal and Drift](docs/SHOAL.md): twelve Maybenot-only padding configurations with per-direction
  rate controls and a [FIFO latency stress test](tools/replay_latency.py).
- [Replay configuration](defenses/replay.toml) and standard Maybenot definitions.
  `front-ft1` denotes FRONT light, `eph-10k` the generated pool.
- [Input audit](results/replay-audit.json), per-run measurements in `results/`, and
  [tests](tools/test_replay.py) for filename collisions, duplicates and action limits.
- The frozen archive in `data-samples/own-traces.tar.gz` contains 9,082 monitored
  traces and 234 background logs. Only the former are considered for replay. Older
  loose samples, site lists, research plans and scripts are historical, not the
  experiment manifest. Some legacy scripts require machine-specific paths.

## Reproduce the simulation and audit

From the repository root on Linux with Python 3.11+, Git and Rust/Cargo. The replay
does not capture network traffic, require root or visit websites. Keep generated
files outside this checkout. Use a new working directory for each run.

```bash
repo=$PWD
work=$(mktemp -d)
python3 -B -m unittest discover -s tools -p 'test_replay.py'
python3 tools/replay_audit.py data-samples/own-traces.tar.gz "$work/replay"
cmp results/replay-audit.json "$work/replay/audit.json"

git clone https://github.com/maybenot-io/maybenot.git "$work/maybenot"
cd "$work/maybenot"
git checkout --detach 539f6457830b8d720af2a0c5b68010fe350e4012
git apply "$repo/tools/stable-order.patch"
cp "$repo/tools/maybenot.lock" Cargo.lock
mkdir -p crates/maybenot/examples
cp "$repo/tools/padding.rs" crates/maybenot/examples/
cargo build --locked --release -p maybenot-cli --bin maybenot -p maybenot --example padding
cd "$work"
maybenot/target/release/examples/padding
for f in *.def; do cmp "$f" "$repo/defenses/$f" || exit 1; done
for seed in 0 1 2; do
    bash "$repo/tools/replay.sh" maybenot/target/release/maybenot replay "$seed" || exit 1
done
python3 "$repo/tools/replay_cost.py" replay 0 1 2 > costs.json
```

The upstream CLI enumerates files in filesystem order before assigning randomized
settings. The one-line sort in the patch makes this order stable. `manifest.tsv`
records replay path, original filename and content SHA-256. Its expected digest
is in the audit. Each run checks all output IDs; the cost script verifies input
hashes and no-op direction counts, then flags truncation and normal-count mismatches.
`output_sha256` hashes the ordered sequence of binary trace digests.

## Scope

The archive is Chromium TCP metadata from one datacenter vantage. There are no
stored response codes, redirect chains or page contents to verify that each path
produced a distinct page. Equal visits per index do not guarantee representative
browsing. No background-domain conclusions, open-world false-positive rates or
deployment guarantees follow from this dataset.

`docs/attacker-design.md`, `docs/dataset-plan.md` and `docs/evaluation-protocol.md`
are planning notes, not completed experiments or verified literature reviews.
The historical `kfp.py` is an n-gram forest, not canonical k-fingerprinting.
