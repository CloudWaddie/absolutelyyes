#!/usr/bin/env python3
"""Threat model (a): train on undefended traces, test on each defended set.

The attacker is blind to the defense, so this is the realistic deployment case.
"""
import json, os, sys
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, "/workspace/ta")
from attack_sota import WFNet, augment, featurize, load_trace, scan_dataset, split_by_subpage, wilson

BASE = "/workspace/ta/data/own"
DEFENSES = {
    "noop": "/workspace/ta/runs/sim2/noop",
    "front-light": "/workspace/ta/runs/sim2/front-light",
    "front-heavy": "/workspace/ta/runs/sim2/front-heavy",
    "eph-med": "/workspace/ta/runs/sim2/eph-med",
    "regulator-low": "/workspace/ta/runs/sim2/regulator-low",
    "interspace": "/workspace/ta/runs/sim2/interspace",
}
L = 2000
EPOCHS = 14
BATCH = 64


def build(items, label_of):
    X, y = [], []
    for c, sub, f in items:
        r = load_trace(f, L)
        if r is None:
            continue
        x, _ = featurize(r, L)
        X.append(x)
        y.append(label_of[c])
    return np.stack(X), np.asarray(y, dtype=np.int64)


def main():
    torch.manual_seed(0)
    np.random.seed(0)
    classes = sorted(int(d) for d in os.listdir(BASE) if d.isdigit())
    label_of = {c: i for i, c in enumerate(classes)}
    items = scan_dataset(DEFENSES["noop"], classes, 1)
    tr, te = split_by_subpage(items, seed=0)
    Xtr, ytr = build(tr, label_of)
    print(json.dumps({"train": len(ytr), "test_ref": len(te)}), flush=True)

    model = WFNet(len(classes))
    opt = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=3e-3, epochs=EPOCHS,
                                                steps_per_epoch=max(1, len(Xtr) // BATCH))
    lossf = nn.CrossEntropyLoss(label_smoothing=0.05)
    rng = np.random.default_rng(0)
    for ep in range(EPOCHS):
        model.train()
        order = rng.permutation(len(Xtr))
        for i in range(0, len(order) - BATCH + 1, BATCH):
            idx = order[i:i + BATCH]
            xb = np.stack([augment(Xtr[j], rng) for j in idx])
            out = model(torch.from_numpy(xb))
            loss = lossf(out, torch.from_numpy(ytr[idx]))
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            try:
                sched.step()
            except Exception:
                pass
    model.eval()

    out = {}
    for name, path in DEFENSES.items():
        items_d = scan_dataset(path, classes, 1)
        _, te_d = split_by_subpage(items_d, seed=0)
        Xte, yte = build(te_d, label_of)
        with torch.no_grad():
            pred = model(torch.from_numpy(Xte)).argmax(1).numpy()
        acc = float((pred == yte).mean())
        ci = wilson(int((pred == yte).sum()), len(yte))
        out[name] = {"acc": round(acc, 4), "ci95": [round(ci[0], 4), round(ci[1], 4)], "n": int(len(yte))}
        print(name, out[name], flush=True)
    json.dump(out, open("/workspace/ta/results/transfer.json", "w"), indent=1)


if __name__ == "__main__":
    main()
