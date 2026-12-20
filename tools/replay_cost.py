"""Summarize paired simulator costs. No packet capture or network access."""

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

PADDING_LIMITS = {
    "ripple": (92, 92),
    "shoal-100": (400, 400),
    "shoal-240": (960, 960),
    "shoal-450": (1800, 1800),
    "shoal-paced": (960, 960),
    "shoal-gentle": (960, 960),
    "shoal-asym": (128, 960),
    "drift-a": (180, 600),
    "drift-b": (220, 820),
    "drift-b-guard": (220, 500),
    "drift-b-glide": (220, 720),
    "drift-b-reserve": (300, 760),
    "drift-b-light": (220, 300),
    "drift-b-wide": (220, 820),
    "drift-b-coast": (220, 820),
    "drift-b-ease": (220, 820),
    "drift-c": (150, 780),
    "drift-d": (160, 920),
    "drift-e": (120, 640),
    "drift-f": (128, 460),
}


def counts(data):
    return tuple(data.count(token) for token in (b",sn,514\n", b",rn,514\n", b",sp,514\n", b",rp,514\n"))


def duration(data):
    return int(data.rstrip(b"\n").rsplit(b"\n", 1)[-1].split(b",")[0]) / 1e9


def count_information(pairs):
    joint = Counter(pairs)
    sites = Counter(site for site, _ in pairs)
    bins = Counter(bucket for _, bucket in pairs)
    n = len(pairs)
    return sum(
        (k / n) * math.log2(k * n / (sites[site] * bins[bucket]))
        for (site, bucket), k in joint.items()
    )


def measure(folder, reference):
    if {p.relative_to(folder).as_posix() for p in folder.glob("*/*.log")} != set(reference):
        raise ValueError(f"Unexpected IDs: {folder}")
    ends, extensions, pairs = [], [], []
    total = sent = received = mismatches = capped = above_window = 0
    max_endpoint = max_padding = 0
    fingerprint = hashlib.sha256()
    for name, (normal, baseline_end) in reference.items():
        data = (folder / name).read_bytes()
        fingerprint.update(hashlib.sha256(data).digest())
        sn, rn, sp, rp = counts(data)
        length = sn + rn + sp + rp
        if not length or length != data.count(b"\n"):
            raise ValueError(f"Invalid simulator output: {folder / name}")
        if folder.name in PADDING_LIMITS:
            up_limit, down_limit = PADDING_LIMITS[folder.name]
            if sp > up_limit or rp > down_limit:
                raise ValueError(f"Exceeded {folder.name.capitalize()} limit: {name}")
        mismatches += (sn, rn) != normal
        capped += length >= 60000
        above_window += length > 2000
        ends.append(duration(data))
        extensions.append(ends[-1] - baseline_end)
        total += length
        sent += sp
        received += rp
        max_endpoint = max(max_endpoint, sp, rp)
        max_padding = max(max_padding, sp + rp)
        pairs.append((name.split("/")[0], length.bit_length() - 1))
    base = sum(sum(normal) for normal, _ in reference.values())
    return {
        "traces": len(reference),
        "total_packets": total,
        "extra_packets_pct": round(100 * (total / base - 1), 3),
        "padding_sent": sent,
        "padding_received": received,
        "max_padding_one_side": max_endpoint,
        "max_padding_total": max_padding,
        "median_end_s": round(median(ends), 6),
        "p95_paired_end_delta_s": round(sorted(extensions)[math.ceil(0.95 * len(ends)) - 1], 6),
        "normal_count_mismatches": mismatches,
        "at_simulator_cap": capped,
        "over_2000_packets": above_window,
        "empirical_site_log2_count_mi_bits": round(count_information(pairs), 6),
        "output_sha256": fingerprint.hexdigest(),
    }


def summarize(root, seed):
    manifest = (root / "manifest.tsv").read_bytes()
    audit = json.loads((root / "audit.json").read_text())
    if hashlib.sha256(manifest).hexdigest() != audit["manifest_sha256"]:
        raise ValueError("Changed manifest")
    run = root / f"seed-{seed}"
    reference = {}
    for line in manifest.decode().splitlines():
        name, _, expected = line.split("\t")
        raw = (root / "input" / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"Changed input: {name}")
        directions = (raw.count(b",s,"), raw.count(b",r,"))
        noop = (run / "noop" / name).read_bytes()
        if counts(noop) != (*directions, 0, 0):
            raise ValueError(f"No-op changed packet counts: {name}")
        reference[name] = directions, duration(noop)
    if len(reference) != audit["replay"]["unique_captures"]:
        raise ValueError("Non-unique manifest")
    return {p.name: measure(p, reference) for p in sorted(run.iterdir()) if p.is_dir()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("seeds", type=int, nargs="+")
    args = parser.parse_args()
    print(json.dumps({seed: summarize(args.root, seed) for seed in args.seeds}, indent=2))
