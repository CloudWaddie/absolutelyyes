#!/usr/bin/env python3
"""Run the full loop on our own traces: simulate defenses, then attack each set.

  python pipeline.py --base data/own --out runs/$(date +%s) [--defense front]
"""
import argparse, json, os, subprocess, sys, time

MAYBENOT = "/workspace/ta/maybenot/target/release/maybenot"
PY = "/workspace/ta/.venv/bin/python"

DEFENSES = {
    "noop":      (["noop"], ["noop"]),
    "front":     (["front 100 1000 2000 6"], ["front 100 1000 2000 6"]),
    "interspace": (["interspace_client"], ["interspace_server"]),
    "regulator": (["regulator_client 6 1000"], ["regulator_server 1 1 0.5 2000 100"]),
}


def sim_config(base, out, defenses_file):
    cfg = f"""[sim]
base_dataset = "{base}"
trace_length = 60_000
events_multiplier = 100
network.rtt_in_ms = [10, 100]
network.packets_per_sec = [100_000, 100_000]
seed = "0"
stop_after_all_normal_packets_processed = true

[sim.client]
padding_budget = [1_000, 2_000]
padding_frac = [0.95, 0.95]

[sim.server]
padding_budget = [1_000, 3_000]
padding_frac = [0.95, 0.95]
"""
    p = os.path.join(out, "sim.toml")
    with open(p, "w") as f:
        f.write(cfg)
    return p


def make_defense(out, name, client, server):
    path = os.path.join(out, f"{name}.def")
    if os.path.exists(path):
        return path
    cmd = [MAYBENOT, "fixed", "--output", path]
    if client:
        cmd += ["--client"] + client
    if server:
        cmd += ["--server"] + server
    cmd += ["--seed", name]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"defense build failed for {name}: {r.stderr[-400:]}")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="/workspace/ta/data/own")
    ap.add_argument("--out", required=True)
    ap.add_argument("--defenses", default="noop,front,interspace,regulator")
    ap.add_argument("--classes", default="")
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--max-len", type=int, default=3000)
    ap.add_argument("--min-visits", type=int, default=3)
    ap.add_argument("--skip-sim", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    results = {}
    for name in a.defenses.split(","):
        if name not in DEFENSES:
            raise SystemExit(f"unknown defense {name}")
        client, server = DEFENSES[name]
        simdir = os.path.join(a.out, f"sim-{name}")
        if not a.skip_sim and not os.path.isdir(simdir):
            dfile = make_defense(a.out, name, client, server)
            cfg = sim_config(a.base, a.out, dfile)
            t0 = time.time()
            r = subprocess.run([MAYBENOT, "sim", "-c", cfg, "-i", dfile, "-o", simdir],
                               capture_output=True, text=True)
            if r.returncode != 0:
                print(f"[{name}] sim failed: {r.stderr[-500:]}", flush=True)
                continue
            print(f"[{name}] simulated in {time.time()-t0:.1f}s", flush=True)
        data = simdir if os.path.isdir(simdir) else a.base
        for attack in ("sota", "kfp"):
            key = f"{name}__{attack}"
            outfile = os.path.join(a.out, f"{key}.json")
            if attack == "sota":
                cmd = [PY, "/workspace/ta/attack_sota.py", "--data", data, "--epochs", str(a.epochs),
                       "--max-len", str(a.max_len), "--min-visits", str(a.min_visits), "--out", outfile]
            else:
                cmd = [PY, "/workspace/ta/kfp.py", "-d", data]
            if a.classes and attack == "sota":
                cmd += ["--classes", a.classes]
            t0 = time.time()
            r = subprocess.run(cmd, capture_output=True, text=True)
            line = [l for l in r.stdout.strip().split("\n") if l.strip()]
            if r.returncode != 0:
                print(f"[{key}] attack failed: {r.stderr[-400:]}", flush=True)
                continue
            try:
                res = json.loads(line[-1])
            except Exception:
                print(f"[{key}] unparsable output: {line[-1][:200]}", flush=True)
                continue
            res["defense"] = name
            res["secs_wall"] = round(time.time() - t0, 1)
            if attack == "kfp":
                json.dump(res, open(outfile, "w"), indent=1)
            results[key] = res
            print(f"[{key}] acc={res.get('acc')}", flush=True)
    json.dump(results, open(os.path.join(a.out, "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
