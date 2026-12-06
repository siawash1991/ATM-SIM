"""Train B2 by imitation of B1 (E4). Needs the optional ML extras:  uv pip install -r requirements-ml.txt  (torch, numpy)

    .venv/bin/python -m atmsim.b2_train --seeds 100:400 --val 400:440 [--dagger 2]

1. record: run B1 (Recorder) on training seeds, in parallel -> runs/b2_data.npz
2. train: own-MLP + neighbour-MLP + one attention head + MLP head, cross-entropy
3. export: atmsim/b2_weights.json (plain lists; inference in atmsim/b2.py needs neither torch nor numpy)
4. --dagger N: N rounds of DAgger: the current net flies (even seeds with the shield, odd seeds without), B1 labels the states
   it reaches (b2.Dagger), the samples are added to the set and the net is refit from scratch on everything
Seeds 0-11 (the B0/B1 comparison seeds) are never used for training."""
import argparse, json, math, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
import torch, torch.nn as nn
from .b2 import CLASSES, K, D_OWN, D_NB, WEIGHTS, Recorder, Dagger

ROOT = Path(__file__).resolve().parent.parent
KEEP_NONE = 0.05

def _record(seed):
    from .enroute import EnRoute
    from .ersim import run
    r = Recorder(KEEP_NONE, seed); run(EnRoute("ZLA"), r, seed=seed, n=60)
    return r.samples

def _dagger(seed):
    from .enroute import EnRoute
    from .ersim import run
    r = Dagger(KEEP_NONE, seed, shield=seed % 2 == 0); run(EnRoute("ZLA"), r, seed=seed, n=60)
    return r.samples

def record(seeds, jobs=8, fn=_record):
    with Pool(jobs) as p: parts = p.map(fn, seeds)
    S = [s for part in parts for s in part]
    own = np.array([s[0] for s in S], np.float32); y = np.array([s[2] for s in S], np.int64)
    nb, mask = np.zeros((len(S), K, D_NB), np.float32), np.zeros((len(S), K), bool)
    for i, s in enumerate(S):
        if s[1]: nb[i, :len(s[1])] = s[1]; mask[i, :len(s[1])] = True
    return own, nb, mask, y

class Policy(nn.Module):
    def __init__(self, H=32):
        super().__init__()
        self.o1, self.o2, self.n1, self.n2 = nn.Linear(D_OWN, H), nn.Linear(H, H), nn.Linear(D_NB, H), nn.Linear(H, H)
        self.q, self.k, self.v = nn.Linear(H, H), nn.Linear(H, H), nn.Linear(H, H)
        self.h1, self.h2 = nn.Linear(2 * H, H), nn.Linear(H, len(CLASSES))

    def forward(self, own, nb, mask):
        r = torch.relu
        ho = r(self.o2(r(self.o1(own)))); hn = r(self.n2(r(self.n1(nb))))
        sc = (self.k(hn) @ self.q(ho).unsqueeze(-1)).squeeze(-1) / math.sqrt(ho.shape[-1])
        sc = sc.masked_fill(~mask, -1e9)
        w = torch.softmax(sc, -1) * mask.any(-1, keepdim=True)        # no neighbours -> zero context (as in b2.Net)
        a = (w.unsqueeze(-1) * self.v(hn)).sum(1)
        return self.h2(r(self.h1(torch.cat([ho, a], -1))))

def norm_stats(own, nb, mask):
    mo, so = own.mean(0), own.std(0) + 1e-3
    rows = nb[mask]; mn, sn = rows.mean(0), rows.std(0) + 1e-3
    return mo, so, mn, sn

def report(model, data, stats, tag):
    own, nb, mask, y = data; mo, so, mn, sn = stats
    with torch.no_grad():
        lg = model(torch.tensor((own - mo) / so), torch.tensor((nb - mn) / sn), torch.tensor(mask))
        lg[:, 0] += math.log(1 / KEEP_NONE)                           # as deployed: NONE prior restored
        p = lg.argmax(-1).numpy()
    act = y != 0
    print(f"[{tag}] n={len(y)}  action recall {np.mean(p[act] == y[act]):.3f}  NONE kept {np.mean(p[~act] == 0):.3f}  "
          f"false actions {np.sum((p != 0) & ~act)} / true {act.sum()}")
    for c in range(1, len(CLASSES)):
        n = (y == c).sum()
        if n: print(f"   {CLASSES[c]:<11} n={n:<6} recall {np.mean(p[y == c] == c):.2f}  precision {np.mean(y[p == c] == c) if (p == c).any() else 0:.2f}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="100:400"); ap.add_argument("--val", default="400:440")
    ap.add_argument("--epochs", type=int, default=40); ap.add_argument("--rerecord", action="store_true")
    ap.add_argument("--dagger", type=int, default=0)
    a = ap.parse_args(); rng = lambda s: range(*map(int, s.split(":")))
    cache = ROOT / "runs" / f"b2_data_{a.seeds.replace(':', '-')}_{a.val.replace(':', '-')}.npz"
    if cache.exists() and not a.rerecord:
        z = np.load(cache); tr = tuple(z[k] for k in ("o", "n", "m", "y")); va = tuple(z[k] for k in ("vo", "vn", "vm", "vy"))
    else:
        t = time.time(); tr, va = record(list(rng(a.seeds))), record(list(rng(a.val)))
        cache.parent.mkdir(exist_ok=True); np.savez_compressed(cache, o=tr[0], n=tr[1], m=tr[2], y=tr[3], vo=va[0], vn=va[1], vm=va[2], vy=va[3])
        print(f"recorded {len(tr[3])} + {len(va[3])} samples in {time.time() - t:.0f} s")
    fit(tr, va, a.epochs, dict(train_seeds=a.seeds, val_seeds=a.val, dagger_rounds=0))
    for r in range(1, a.dagger + 1):
        dc = cache.with_name(cache.stem + f"_dagger{r}.npz")
        if dc.exists() and not a.rerecord: z = np.load(dc); d = tuple(z[k] for k in ("o", "n", "m", "y"))
        else:
            t = time.time(); d = record(list(rng(a.seeds)), fn=_dagger)
            np.savez_compressed(dc, o=d[0], n=d[1], m=d[2], y=d[3]); print(f"DAgger round {r}: {len(d[3])} samples in {time.time() - t:.0f} s")
        tr = tuple(np.concatenate([u, v]) for u, v in zip(tr, d))
        fit(tr, va, a.epochs, dict(train_seeds=a.seeds, val_seeds=a.val, dagger_rounds=r))

def fit(tr, va, epochs, info):
    stats = norm_stats(*tr[:3]); mo, so, mn, sn = stats
    T = lambda d: (torch.tensor((d[0] - mo) / so), torch.tensor((d[1] - mn) / sn), torch.tensor(d[2]), torch.tensor(d[3]))
    o, n, m, y = T(tr)
    torch.manual_seed(0); model = Policy(); opt = torch.optim.Adam(model.parameters(), 2e-3, weight_decay=1e-5)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs); lossf = nn.CrossEntropyLoss()
    for ep in range(epochs):
        perm = torch.randperm(len(y)); tot = 0.0
        for b in range(0, len(y), 512):
            i = perm[b:b + 512]; loss = lossf(model(o[i], n[i], m[i]), y[i])
            opt.zero_grad(); loss.backward(); opt.step(); tot += loss.item() * len(i)
        sched.step()
        if ep % 10 == 9 or ep == epochs - 1: print(f"epoch {ep + 1}: loss {tot / len(y):.4f}")
    model.eval(); report(model, tr, stats, "train"); report(model, va, stats, "val (held-out seeds)")
    w = {k: v.detach().numpy().round(6).tolist() for k, v in model.state_dict().items()}
    w = {k.replace(".weight", ".w").replace(".bias", ".b"): v for k, v in w.items()}
    meta = dict(classes=CLASSES, K=K, mu_own=mo.tolist(), sd_own=so.tolist(), mu_nb=mn.tolist(), sd_nb=sn.tolist(),
                none_bias=math.log(1 / KEEP_NONE), samples=int(len(y)), epochs=epochs, **info)
    WEIGHTS.write_text(json.dumps(dict(meta=meta, w=w), separators=(",", ":")))   # the next DAgger round flies these weights
    print(f"wrote {WEIGHTS} ({WEIGHTS.stat().st_size // 1024} KB)", flush=True)

if __name__ == "__main__": main()
