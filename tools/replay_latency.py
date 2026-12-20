"""Compare simulator normal traffic and stress test optional per-direction FIFO links."""

import argparse
import json
from pathlib import Path

import numpy as np


def parse(data):
    encoded = data
    for i, token in enumerate((b"sn", b"rn", b"sp", b"rp")):
        encoded = encoded.replace(b"," + token + b",514\n", b"," + str(i).encode() + b"\n")
    values = np.fromstring(encoded.rstrip(b"\n").replace(b"\n", b","), dtype=np.int64, sep=",")
    if len(values) != 2 * data.count(b"\n") or not len(values):
        raise ValueError("Expected client-side Maybenot traces with size 514")
    t, code = values.reshape(-1, 2).T
    if np.any(t[1:] < t[:-1]):
        raise ValueError("Nonmonotonic simulator times")
    return [(t[code % 2 == d], code[code % 2 == d] < 2) for d in (0, 1)]


def finish_ms(arrival_ns, service_ms):
    slot = np.arange(len(arrival_ns)) * service_ms
    return np.maximum.accumulate(arrival_ns / 1e6 - slot) + slot + service_ms


def compare(reference, candidate, service):
    max_delay = np.zeros(len(service))
    for direction, ((base, real), (all_times, normal)) in enumerate(zip(reference, candidate, strict=True)):
        if not real.all() or not np.array_equal(base, all_times[normal]):
            raise ValueError("Normal packet timestamps or counts differ from no-op")
        if len(base) == 0:
            continue
        for idx, pair in enumerate(service):
            defended = finish_ms(all_times, pair[direction])[normal]
            baseline = finish_ms(base, pair[direction])
            max_delay[idx] = max(max_delay[idx], np.max(defended - baseline))
    return max_delay


def native_delay(reference, candidate):
    peak = 0
    for (base, real), (t, normal) in zip(reference, candidate, strict=True):
        if not real.all() or len(base) != normal.sum():
            raise ValueError("Normal packet counts differ from no-op")
        peak = max(peak, (t[normal] - base).max(initial=0))
    return peak / 1e6


def quantiles(delays):
    values = np.percentile(delays, [50, 95, 99, 100], method="higher")
    return dict(zip(("median", "p95", "p99", "max"), values.round(4).tolist(), strict=True))


def stress(root, seeds, names, native=False):
    scenarios = [(size, up, down) for size in (514, 1420) for up, down in ((10, 50), (50, 200))]
    service = [(size * 0.008 / up, size * 0.008 / down) for size, up, down in scenarios]
    ids = [line.split("\t")[0] for line in (root / "manifest.tsv").read_text().splitlines()]
    audit = json.loads((root / "audit.json").read_text())
    if len(set(ids)) != len(ids) or len(ids) != audit["replay"]["unique_captures"]:
        raise ValueError("Invalid manifest")
    result = {}
    for seed in seeds:
        run = root / f"seed-{seed}"
        values = {name: [] for name in names}
        normal_total = 0
        for trace in ids:
            baseline = parse((run / "noop" / trace).read_bytes())
            normal_total += sum(len(t) for t, _ in baseline)
            for name in names:
                candidate = parse((run / name / trace).read_bytes())
                delay = native_delay(baseline, candidate) if native else compare(baseline, candidate, service)
                values[name].append(delay)
        if native:
            result[seed] = {
                "traces_per_condition": len(ids),
                "normal_timestamps_per_condition": normal_total,
                "native_peak_added_ms_per_trace": {
                    name: {**quantiles(delays), "visits_with_delay": int(np.count_nonzero(delays))}
                    for name, delays in values.items()
                },
            }
            continue
        result[seed] = {
            "traces_per_condition": len(ids),
            "identical_normal_timestamps_per_condition": normal_total,
            "fifo_peak_added_ms_per_trace": {},
        }
        for name, delays in values.items():
            result[seed]["fifo_peak_added_ms_per_trace"][name] = [
                {
                    "bytes": size, "up_mbps": up, "down_mbps": down,
                    **quantiles(row),
                }
                for (size, up, down), row in zip(scenarios, np.asarray(delays).T, strict=True)
            ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("names", nargs="+")
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    parser.add_argument("--native", action="store_true", help="measure simulator timestamps without FIFO")
    args = parser.parse_args()
    print(json.dumps(stress(args.root, args.seeds, args.names, args.native), indent=2))
