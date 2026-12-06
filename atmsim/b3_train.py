"""Train B3: PPO fine-tuning of the B2 network behind the shield (E4). Needs torch + numpy (requirements-ml.txt).

    .venv/bin/python -m atmsim.b3_train --iters 60

Each iteration: 2 training seeds x 4 sampled rollouts (8 processes); advantage per flight = mean cost of the same flight in the
other 3 rollouts of its seed minus its own cost; clipped PPO update + KL penalty to the starting (B2) policy. Every 10 iterations
the greedy policy is scored on validation seeds 440-447 and the best one is written to atmsim/b3_weights.json.
Seeds 0-11 (the comparison seeds) are never used."""
import argparse, json, math, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
import torch
from .b2 import WEIGHTS, K, D_NB, CLASSES, Net, B2
from .b2_train import Policy
from .b3 import WEIGHTS3, Rollout, flight_costs

ROOT = Path(__file__).resolve().parent.parent
CUR = ROOT / "runs" / "b3_cur.json"
KEEP_NONE, CLIP, KL, LR = 0.05, 0.2, 0.02, 3e-4


def _rollout(a):
    path, seed, k, it = a
    from .enroute import EnRoute
    from .ersim import run
    br = Rollout(Net(path), seed=hash((seed, k, it)) & 0xffffffff, keep_none=KEEP_NONE)
    sim = run(EnRoute("ZLA"), br, seed=seed, n=60)
    return seed, br.log, flight_costs(sim, br), sim.summary(), br.b2

def _greedy(a):
    path, seed = a
    from .enroute import EnRoute
    from .ersim import run
    br = B2(net=Net(path)); sim = run(EnRoute("ZLA"), br, seed=seed, n=60); c = flight_costs(sim, br)
    return sum(c.values()) / len(c), sim.summary()

def load(model, path):
    d = json.loads(Path(path).read_text())
    model.load_state_dict({k.replace(".w", ".weight") if k.endswith(".w") else k.replace(".b", ".bias"): torch.tensor(v) for k, v in d["w"].items()})
    return d["meta"]

def save(model, meta, path, **info):
    w = {k.replace(".weight", ".w").replace(".bias", ".b"): v.detach().numpy().round(6).tolist() for k, v in model.state_dict().items()}
    Path(path).write_text(json.dumps(dict(meta={**meta, **info}, w=w), separators=(",", ":")))

def batch(results, meta):
    """Flatten rollouts into tensors with leave-one-out advantages."""
    by_seed = {}
    for seed, log, cost, _, _ in results: by_seed.setdefault(seed, []).append(cost)
    rows = []
    for seed, log, cost, _, _ in results:
        others = [c for c in by_seed[seed] if c is not cost]
        for own, nb, k, lp, cs in log:
            base = sum(o.get(cs, cost[cs]) for o in others) / len(others)
            rows.append((own, nb, k, lp, base - cost[cs]))
    n = len(rows); mo, so, mn, sn = (np.array(meta[k], np.float32) for k in ("mu_own", "sd_own", "mu_nb", "sd_nb"))
    own = (np.array([r[0] for r in rows], np.float32) - mo) / so
    nb, mask = np.zeros((n, K, D_NB), np.float32), np.zeros((n, K), bool)
    for i, r in enumerate(rows):
        if r[1]: nb[i, :len(r[1])] = (np.array(r[1], np.float32) - mn) / sn; mask[i, :len(r[1])] = True
    a = np.array([r[2] for r in rows]); adv = np.array([r[4] for r in rows], np.float32)
    w = np.where(a == 0, 1 / KEEP_NONE, 1.0).astype(np.float32)
    adv = (adv - np.average(adv, weights=w)) / (math.sqrt(np.average((adv - np.average(adv, weights=w)) ** 2, weights=w)) + 1e-6)
    T = torch.tensor
    return T(own), T(nb), T(mask), T(a), T(np.array([r[3] for r in rows], np.float32)), T(adv), T(w)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=60); ap.add_argument("--seeds", default="100:400"); ap.add_argument("--rollouts", type=int, default=4)
    a = ap.parse_args(); pool_seeds = list(range(*map(int, a.seeds.split(":"))))
    model, ref = Policy(), Policy(); meta = load(model, WEIGHTS); load(ref, WEIGHTS); ref.eval()
    nb_ = torch.zeros(len(CLASSES)); nb_[0] = meta["none_bias"]
    logits = lambda m, o, n, k: m(o, n, k) + nb_                        # as deployed: NONE prior included
    opt = torch.optim.Adam(model.parameters(), LR); val = [(None, s) for s in range(440, 448)]
    best = None
    with Pool(8) as pool:
        def evaluate(tag):
            save(model, meta, CUR); R = pool.map(_greedy, [(str(CUR), s) for _, s in val])
            m = float(np.mean([r[0] for r in R])); S = lambda k: sum(r[1][k] for r in R)
            print(f"  [val {tag}] cost/flight {m:.1f}  mit {S('mit_violations')}  losses {S('losses')}  fuel/flight {1000 * S('fuel_t') / S('flights'):.0f}", flush=True)
            return m
        best = (evaluate("start"), 0); save(model, meta, WEIGHTS3, rl_iters=0)
        for it in range(1, a.iters + 1):
            t = time.time(); seeds = [pool_seeds[(2 * it + j) % len(pool_seeds)] for j in range(2)]
            save(model, meta, CUR)
            res = pool.map(_rollout, [(str(CUR), s, k, it) for s in seeds for k in range(a.rollouts)])
            o, n, m, act, lp_old, adv, w = batch(res, meta)
            model.train()
            for _ in range(4):
                for b in torch.randperm(len(act)).split(1024):
                    lg = logits(model, o[b], n[b], m[b]); lp = torch.log_softmax(lg, -1)
                    r = torch.exp(lp.gather(1, act[b, None]).squeeze(1) - lp_old[b])
                    pg = -torch.min(r * adv[b], r.clamp(1 - CLIP, 1 + CLIP) * adv[b])
                    with torch.no_grad(): lr_ = torch.log_softmax(logits(ref, o[b], n[b], m[b]), -1)
                    kl = (lr_.exp() * (lr_ - lp)).sum(-1)
                    loss = ((pg + KL * kl) * w[b]).sum() / w[b].sum()
                    opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0); opt.step()
            model.eval()
            cost = np.mean([np.mean(list(c.values())) for _, _, c, _, _ in res]); S = lambda k: sum(r[3][k] for r in res)
            print(f"iter {it:3d}  seeds {seeds}  cost/flight {cost:.1f}  mit {S('mit_violations')}  losses {S('losses')}  "
                  f"shield {sum(r[4]['shield_fixes'] for r in res)}  kl {kl.mean().item():.3f}  {time.time() - t:.0f} s", flush=True)
            if it % 10 == 0:
                v = evaluate(f"iter {it}")
                if v < best[0]: best = (v, it); save(model, meta, WEIGHTS3, rl_iters=it, val_cost=round(v, 1))
    print(f"best: iter {best[1]}  val cost/flight {best[0]:.1f}  -> {WEIGHTS3}")

if __name__ == "__main__": main()
