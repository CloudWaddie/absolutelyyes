"""Aggregate fixed offline privacy checks without publishing site-level data."""

import json
import random
import sys
from pathlib import Path
from statistics import mean


def summarize(folder, extra=()):
    names = ("noop", "front-ft1", "ripple", *extra)
    scores = {}
    for name in names:
        result = json.loads((folder / f"{name}.json").read_text())
        if (result["train"], result["test"], result["classes"]) != (4158, 1782, 99):
            raise ValueError(f"Wrong split: {name}")
        if Path(result["data"]).parts[-2:] != ("seed-0", name):
            raise ValueError(f"Wrong condition: {name}")
        scores[name] = [result["per_class"][str(i)] for i in range(99)]
        if round(mean(scores[name]), 4) != result["acc"]:
            raise ValueError(f"Not balanced: {name}")
    summary = {
        "simulator_seed": 0,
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
    pairs = [("ripple", "front-ft1"), ("ripple", "noop"), ("front-ft1", "noop")]
    pairs.extend((name, "ripple") for name in extra)
    for left, right in pairs:
        delta = [100 * (a - b) for a, b in zip(scores[left], scores[right], strict=True)]
        rng = random.Random(0)
        samples = sorted(sum(rng.choices(delta, k=99)) / 99 for _ in range(10000))
        summary["paired_differences_pp"][f"{left} minus {right}"] = {
            "mean": round(mean(delta), 3),
            "site_bootstrap_95": [round(samples[i], 3) for i in (249, 9749)],
        }
    return summary


if __name__ == "__main__":
    print(json.dumps(summarize(Path(sys.argv[1]), sys.argv[2:]), indent=2))
