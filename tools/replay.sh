#!/usr/bin/env bash
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
sim=$(realpath "${1:?Maybenot binary required}")
config=$(realpath "${SIM_CONFIG:-$repo/defenses/replay.toml}")
cd "${2:?Replay directory required}"
seed=${3:-0}
shift $(( $# >= 3 ? 3 : 2 ))
if (( $# == 0 )); then
    set -- noop front-ft1 ripple front-heavy eph-10k regulator-low interspace pad-l pad-h burst-l padd-l tail-l
fi
mkdir -p "seed-$seed"
for name in "$@"; do
    dest="seed-$seed/$name"
    if [[ -e "$dest" ]]; then
        echo "Refusing to mix runs: $dest already exists" >&2
        exit 1
    fi
    "$sim" sim -c "$config" --seed "$seed" \
        -i "$repo/defenses/$name.def" -o "$dest" > "$dest.log" 2>&1
    diff -u <(cut -f1 manifest.tsv | LC_ALL=C sort) \
        <(find "$dest" -type f -name '*.log' -printf '%P\n' | LC_ALL=C sort)
    echo "Checked all output IDs: $dest"
done
