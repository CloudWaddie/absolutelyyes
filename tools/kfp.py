"""k-fingerprinting-style attacker (Hayes & Danezis 2016), reimplemented:
bag-of-n-grams over packet direction/time sequences -> TF-IDF -> Random Forest.
Independent of the DF/RF networks shipped with Maybenot."""
import os, sys, json, time, argparse
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score

ap = argparse.ArgumentParser()
ap.add_argument("-d", required=True)
ap.add_argument("-c", type=int, default=95)
ap.add_argument("-p", type=int, default=10)
ap.add_argument("-s", type=int, default=6)
ap.add_argument("-f", type=int, default=0)
ap.add_argument("--length", type=int, default=5000)
ap.add_argument("--seq", default="dir", choices=["dir", "dirtime"])
a = ap.parse_args()

def read(fn, length):
    toks = []
    for line in open(fn):
        parts = line.split(",")
        if len(parts) < 3: break
        d = "s" if "s" in parts[1] else "r"
        if a.seq == "dirtime":
            t = float(parts[0]) / 1e9
            bucket = int(min(t, 10.0) * 10)  # 100ms buckets
            toks.append(f"{d}{bucket}")
        else:
            toks.append(d)
        if len(toks) >= length: break
    return " ".join(toks)

ids, X, y = [], [], []
for c in range(a.c):
    for p in range(a.p):
        for s in range(a.s):
            fid = f"{c:04d}-{p:04d}-{s:04d}"
            fn = os.path.join(a.d, str(c), fid + ".log")
            if not os.path.exists(fn): continue
            ids.append((c, p, s)); X.append(read(fn, a.length)); y.append(c)
y = np.array(y)
p_idx = np.array([i[1] for i in ids])
test = ((p_idx + a.f) % a.p) >= a.p - 2
tr = ~test
vec = TfidfVectorizer(analyzer="word", ngram_range=(1, 6), token_pattern=r"\S+",
                      sublinear_tf=True, lowercase=False)
Xtr = vec.fit_transform([X[i] for i in np.where(tr)[0]])
Xte = vec.transform([X[i] for i in np.where(test)[0]])
if a.seq == "dirtime":
    chars = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 6), sublinear_tf=True)
    Ctr = chars.fit_transform([X[i] for i in np.where(tr)[0]])
    Cte = chars.transform([X[i] for i in np.where(test)[0]])
    from scipy.sparse import hstack
    Xtr, Xte = hstack([Xtr, Ctr]), hstack([Xte, Cte])
clf = RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=0)
t0 = time.time()
clf.fit(Xtr, y[tr])
acc = accuracy_score(y[test], clf.predict(Xte))
print(json.dumps({"acc": round(acc, 4), "secs": round(time.time() - t0),
                  "train": int(tr.sum()), "test": int(test.sum()), "seq": a.seq}))
