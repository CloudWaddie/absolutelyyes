#!/usr/bin/env python3
"""SOTA website-fingerprinting attacker.

Multi-channel (direction, size, inter-arrival) dilated TCN with channel attention,
trained with augmentation and label smoothing. Also provides a feature-based
gradient-boosting attacker on information-leakage style features.

Trace format: "ts_ns,direction,payload" per line, direction in {s,r}.
"""
import argparse, glob, json, math, os, random, time
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

# ---------------------------------------------------------------- data loading

DIRS = {"s": 1.0, "r": -1.0}


def load_trace(path, max_len, need_size=True):
    """Return dict of arrays: dir, size, dt (all length <= max_len)."""
    ts, ds, ss = [], [], []
    try:
        with open(path, "r", errors="ignore") as f:
            for line in f:
                p = line.strip().split(",")
                if len(p) < 3:
                    continue
                d = p[1]
                if d not in ("s", "r", "sn", "rn", "sp", "rp"):
                    continue
                try:
                    t = int(p[0])
                    s = int(p[2])
                except ValueError:
                    continue
                ts.append(t)
                ds.append(1.0 if d.startswith("s") else -1.0)
                ss.append(min(s, 65535) if need_size else 1.0)
                if len(ts) >= max_len:
                    break
    except FileNotFoundError:
        return None
    if len(ts) < 8:
        return None
    return {"t": np.asarray(ts, dtype=np.float64),
            "d": np.asarray(ds, dtype=np.float32),
            "s": np.asarray(ss, dtype=np.float32)}


CHANNELS = 6


def featurize(tr, L):
    """Six channels: direction, signed log size, log IAT, same-direction log IAT,
    cumulative signed bytes, log elapsed time."""
    t, d, s = tr["t"], tr["d"], tr["s"]
    n = len(t)
    raw_dt = np.zeros(n, dtype=np.float32)
    if n > 1:
        raw_dt[1:] = np.clip(np.diff(t) / 1e6, 0, 5000)
    dt = np.log1p(raw_dt)
    sdt = np.zeros(n, dtype=np.float32)
    last = {}
    for i in range(n):
        key = d[i]
        j = last.get(key)
        if j is None:
            sdt[i] = dt[i]
        else:
            sdt[i] = np.log1p(min((t[i] - t[j]) / 1e6, 5000.0))
        last[key] = i
    sz = np.log1p(np.abs(s)) * np.sign(d)
    cum = np.cumsum(d * np.log1p(np.abs(s)))
    cum = cum / (np.abs(cum).max() + 1e-6)
    elapsed = np.log1p(np.clip(t - t[0], 0, None) / 1e9)
    out = np.zeros((CHANNELS, L), dtype=np.float32)
    m = min(n, L)
    out[0, :m] = d[:m]
    out[1, :m] = sz[:m] / 10.0
    out[2, :m] = dt[:m] / 8.0
    out[3, :m] = sdt[:m] / 8.0
    out[4, :m] = cum[:m]
    out[5, :m] = elapsed[:m] / 6.0
    return out, m


def scan_dataset(root, classes, min_visits):
    items = []
    for c in classes:
        files = sorted(glob.glob(os.path.join(root, str(c), "*.log")))
        per = {}
        for f in files:
            base = os.path.basename(f)[:-4]
            parts = base.split("-")
            if len(parts) < 3:
                continue
            try:
                sub = int(parts[-2])
            except ValueError:
                continue
            per.setdefault(sub, []).append(f)
        for sub, fl in sorted(per.items()):
            if len(fl) < min_visits:
                continue
            for f in sorted(fl)[:12]:
                items.append((c, sub, f))
    return items


# ------------------------------------------------------------------ attack net

class Block(nn.Module):
    def __init__(self, ch, dil, k=5, drop=0.2):
        super().__init__()
        pad = (k - 1) * dil // 2
        self.conv1 = nn.Conv1d(ch, ch, k, padding=pad, dilation=dil)
        self.conv2 = nn.Conv1d(ch, ch, k, padding=pad, dilation=dil)
        self.bn1 = nn.BatchNorm1d(ch)
        self.bn2 = nn.BatchNorm1d(ch)
        self.drop = nn.Dropout(drop)

    def forward(self, x):
        h = F.gelu(self.bn1(self.conv1(x)))
        h = self.drop(h)
        h = self.bn2(self.conv2(h))
        return F.gelu(h + x)


class ChannelAttention(nn.Module):
    def __init__(self, ch, heads=4):
        super().__init__()
        self.att = nn.MultiheadAttention(ch, heads, batch_first=True, dropout=0.1)

    def forward(self, x):
        h = x.transpose(1, 2)
        a, _ = self.att(h, h, h, need_weights=False)
        return (h + a).transpose(1, 2)


class WFNet(nn.Module):
    def __init__(self, n_classes, ch=96, drop=0.25):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv1d(CHANNELS, ch, 7, stride=8, padding=3), nn.BatchNorm1d(ch), nn.GELU())
        self.blocks = nn.Sequential(*[Block(ch, d, drop=drop) for d in (1, 2, 4, 8)])
        self.attn = ChannelAttention(ch)
        self.head = nn.Sequential(
            nn.Linear(ch * 3, 256), nn.GELU(), nn.Dropout(drop), nn.Linear(256, n_classes)
        )

    def forward(self, x):
        h = self.stem(x)
        h = self.blocks(h)
        h = self.attn(h)
        pooled = torch.cat([h.max(dim=2).values, h.mean(dim=2), h[:, :, -64:].mean(dim=2)], dim=1)
        return self.head(pooled)


# ---------------------------------------------------------------- augmentation

def augment(x, rng):
    # random time shift / crop of the packet sequence
    L = x.shape[1]
    if rng.random() < 0.5:
        k = rng.integers(0, max(1, L // 40))
        x = np.roll(x, int(k), axis=1)
    if rng.random() < 0.5:
        # jitter inter-arrival channel
        ch = x[2] * 8.0
        ch = np.log1p(np.expm1(ch) * rng.uniform(0.7, 1.4))
        x = x.copy()
        x[2] = np.clip(ch, 0, 8) / 8.0
    if rng.random() < 0.3:
        # drop a small number of packets
        n = max(1, int((x[0] != 0).sum() * 0.02))
        idx = rng.integers(0, L, size=n)
        x = x.copy()
        x[:, idx] = 0
    return x


# ---------------------------------------------------------------------- helpers

def split_by_subpage(items, frac_test=0.34, seed=0):
    subs = sorted({s for _, s, _ in items})
    rng = np.random.RandomState(seed)
    rng.shuffle(subs)
    n_test = max(1, int(round(len(subs) * frac_test)))
    test_subs = set(subs[:n_test])
    tr = [i for i in items if i[1] not in test_subs]
    te = [i for i in items if i[1] in test_subs]
    return tr, te


def leakage_features(tr):
    """Information-leakage style features (packet count, timing, bursts, n-grams)."""
    t, d, s = tr["t"], tr["d"], tr["s"]
    n = len(t)
    dur = max((t[-1] - t[0]) / 1e9, 1e-6)
    dts = np.diff(t) / 1e9 if n > 1 else np.array([0.0])
    up = d > 0
    f = [n, n / dur, dur, np.log1p(dur), np.log1p(n),
         float(up.sum()), float((~up).sum()), float(up.mean()),
         float(np.log1p(np.abs(s)).mean()), float(np.log1p(np.abs(s)).std()),
         float(np.log1p(np.abs(s[up])).mean()) if up.any() else 0.0,
         float(np.log1p(np.abs(s[~up])).mean()) if (~up).any() else 0.0,
         float(np.log1p(dts).mean()), float(np.log1p(dts).std()),
         float(np.log1p(dts).max()), float((dts < 0.001).mean()), float((dts > 0.1).mean()),
         float(np.log1p(np.abs(np.diff(s))).mean()) if n > 1 else 0.0]
    # burst features
    signs = np.sign(d)
    changes = np.where(np.diff(signs) != 0)[0]
    groups = np.split(np.arange(n), changes + 1)
    lens = np.array([len(g) for g in groups]) if groups else np.array([0])
    f += [len(groups), float(lens.mean()), float(lens.max()), float(lens.std()) if len(lens) > 1 else 0.0]
    # direction n-grams over first 500 packets
    seq = "".join("1" if v > 0 else "0" for v in d[:500])
    for k in (2, 3, 4, 5, 6):
        grams = {}
        for i in range(len(seq) - k + 1):
            g = seq[i:i + k]
            grams[g] = grams.get(g, 0) + 1
        top = sorted(grams.values(), reverse=True)[:10]
        top += [0] * (10 - len(top))
        f += [v / max(len(seq) - k + 1, 1) for v in top]
    return np.asarray(f, dtype=np.float32)


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / den, (c + m) / den)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--classes", default="", help="comma list; default all numeric dirs")
    ap.add_argument("--min-visits", type=int, default=4)
    ap.add_argument("--max-len", type=int, default=3000)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--patience", type=int, default=10)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--lr", type=float, default=3e-3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--gbr", action="store_true", help="also train gradient-boosted feature attacker")
    ap.add_argument("--save-probs", default="", help="write .npz with net/gbr probabilities and labels")
    a = ap.parse_args()

    torch.manual_seed(a.seed)
    random.seed(a.seed)
    np.random.seed(a.seed)
    torch.set_num_threads(max(1, os.cpu_count() // 2))

    if a.classes:
        classes = [int(x) for x in a.classes.split(",")]
    else:
        classes = sorted(int(d) for d in os.listdir(a.data)
                         if d.isdigit() and os.path.isdir(os.path.join(a.data, d)))
    label_of = {c: i for i, c in enumerate(classes)}
    items = scan_dataset(a.data, classes, a.min_visits)
    if not items:
        raise SystemExit("no traces found")
    tr, te = split_by_subpage(items, seed=a.seed)
    tr = [i for i in tr if i[0] in label_of]
    te = [i for i in te if i[0] in label_of]

    def build(rows):
        X, y = [], []
        for c, sub, f in rows:
            r = load_trace(f, a.max_len)
            if r is None:
                continue
            x, _ = featurize(r, a.max_len)
            X.append(x)
            y.append(label_of[c])
        return np.stack(X), np.asarray(y, dtype=np.int64)

    Xtr, ytr = build(tr)
    Xte, yte = build(te)
    print(json.dumps({"train": int(len(ytr)), "test": int(len(yte)), "classes": len(classes)}), flush=True)

    model = WFNet(len(classes))
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, epochs=a.epochs,
                                                steps_per_epoch=max(1, len(Xtr) // a.batch))
    lossf = nn.CrossEntropyLoss(label_smoothing=0.05)
    rng = np.random.default_rng(a.seed)

    n_val = max(1, len(Xtr) // 8)
    perm = rng.permutation(len(Xtr))
    val_idx, trn_idx = perm[:n_val], perm[n_val:]
    best = -1.0
    bad = 0
    t0 = time.time()
    for ep in range(a.epochs):
        model.train()
        order = rng.permutation(trn_idx)
        for i in range(0, len(order) - a.batch + 1, a.batch):
            idx = order[i:i + a.batch]
            xb = np.stack([augment(Xtr[j], rng) for j in idx])
            yb = torch.from_numpy(ytr[idx])
            out = model(torch.from_numpy(xb))
            loss = lossf(out, yb)
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            try:
                sched.step()
            except Exception:
                pass
        model.eval()
        with torch.no_grad():
            pv = model(torch.from_numpy(Xtr[val_idx])).argmax(1).numpy()
        acc = float((pv == ytr[val_idx]).mean())
        if acc > best:
            best, bad = acc, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= a.patience:
                break
    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(Xte))
        prob = F.softmax(logits, 1).numpy()
    pred = prob.argmax(1)
    acc = float((pred == yte).mean())
    ci = wilson(int((pred == yte).sum()), len(yte))
    per_class = {}
    for i, c in enumerate(classes):
        m = yte == i
        if m.sum():
            per_class[str(c)] = float((pred[m] == i).mean())
    if a.save_probs:
        np.savez(a.save_probs, net=prob, y=yte, classes=np.asarray(classes))
    res = {"attack": "sota-tcn", "acc": round(acc, 4), "ci95": [round(ci[0], 4), round(ci[1], 4)],
           "train": int(len(ytr)), "test": int(len(yte)), "classes": len(classes),
           "val_acc": round(best, 4), "secs": round(time.time() - t0, 1),
           "per_class": per_class, "data": a.data}
    if a.gbr:
        try:
            import lightgbm as lgb
            Ftr, Fte = [], []
            for c, sub, f in tr:
                r = load_trace(f, a.max_len)
                if r is not None:
                    Ftr.append(leakage_features(r))
            for c, sub, f in te:
                r = load_trace(f, a.max_len)
                if r is not None:
                    Fte.append(leakage_features(r))
            g = lgb.LGBMClassifier(n_estimators=400, learning_rate=0.08, num_leaves=31,
                                   subsample=0.9, colsample_bytree=0.8, n_jobs=4, verbose=-1)
            g.fit(np.stack(Ftr), ytr[:len(Ftr)])
            gp = g.predict(np.stack(Fte))
            gacc = float((gp == yte[:len(Fte)]).mean())
            gci = wilson(int((gp == yte[:len(Fte)]).sum()), len(Fte))
            res["gbr_acc"] = round(gacc, 4)
            res["gbr_ci95"] = [round(gci[0], 4), round(gci[1], 4)]
            gp_full = g.predict_proba(np.stack(Fte))
            if a.save_probs:
                np.savez(a.save_probs.replace(".npz", "-gbr.npz"), prob=gp_full,
                         y=yte[:len(Fte)], classes=np.asarray(classes))
            if gp_full.shape == prob.shape:
                ens = 0.5 * prob + 0.5 * gp_full
                ep = ens.argmax(1)
                eacc = float((ep == yte).mean())
                eci = wilson(int((ep == yte).sum()), len(yte))
                res["ens_acc"] = round(eacc, 4)
                res["ens_ci95"] = [round(eci[0], 4), round(eci[1], 4)]
        except Exception as e:
            res["gbr_error"] = str(e)[:200]
    print(json.dumps(res), flush=True)
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
