"""Aggregate fixed offline privacy checks without publishing site-level data."""

import argparse
import json
import random
from pathlib import Path
from statistics import mean


def paired_difference(left, right):
    delta = [100 * (a - b) for a, b in zip(left, right, strict=True)]
    rng = random.Random(0)
    samples = sorted(sum(rng.choices(delta, k=99)) / 99 for _ in range(10000))
    return {
        "mean": round(mean(delta), 3),
        "site_bootstrap_95": [round(samples[i], 3) for i in (249, 9749)],
    }


def read_scores(folder, names, simulator_seed):
    scores = {}
    for name in names:
        result = json.loads((folder / f"{name}.json").read_text())
        if (result["train"], result["test"], result["classes"]) != (4158, 1782, 99):
            raise ValueError(f"Wrong split: {name}")
        if Path(result["data"]).parts[-2:] != (f"seed-{simulator_seed}", name):
            raise ValueError(f"Wrong condition: {name}")
        scores[name] = [result["per_class"][str(i)] for i in range(99)]
        if round(mean(scores[name]), 4) != result["acc"]:
            raise ValueError(f"Not balanced: {name}")
    return scores


def summarize(folder, extra=(), reference=None, simulator_seed=0, replicates=()):
    if reference is None:
        reference = "ripple"
        names = ("noop", "front-ft1", "ripple", *extra)
        pairs = [("ripple", "front-ft1"), ("ripple", "noop"), ("front-ft1", "noop")]
    else:
        names = (reference, *extra)
        pairs = []
    if len(set(names)) != len(names):
        raise ValueError("Duplicate comparison condition")
    pairs.extend((name, reference) for name in extra)
    runs = [
        read_scores(path, names, simulator_seed + i)
        for i, path in enumerate([folder, *replicates])
    ]
    scores = {name: [mean(site) for site in zip(*(r[name] for r in runs), strict=True)] for name in names}
    summary = {
        "simulator_seed": simulator_seed,
        "model_seed": 0,
        "epochs": 12,
        "batch_size": 64,
        "window_packets": 2000,
        "training_pool": 4158,
        "validation_rows": 519,
        "test_rows": 1782,
        "test_page_indices": [2, 4, 8],
        "accuracy": {k: round(mean(v), 6) for k, v in scores.items()},
        "paired_differences_pp": {},
    }
    if replicates:
        del summary["simulator_seed"]
        summary["accuracy_by_simulator_seed"] = {
            str(simulator_seed + i): {k: round(mean(v), 6) for k, v in run.items()}
            for i, run in enumerate(runs)
        }
    for left, right in pairs:
        summary["paired_differences_pp"][f"{left} minus {right}"] = paired_difference(
            scores[left], scores[right]
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("extra", nargs="*")
    parser.add_argument("--reference")
    parser.add_argument("--simulator-seed", type=int, default=0)
    parser.add_argument("--replicates", type=Path, nargs="+", default=(), help="folders for consecutive additional simulator seeds")
    args = parser.parse_args()
    result = summarize(args.folder, args.extra, args.reference, args.simulator_seed, args.replicates)
    print(json.dumps(result, indent=2))
