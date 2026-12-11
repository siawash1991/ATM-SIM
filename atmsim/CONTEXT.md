# Room: simulator and brains (`atmsim/`)

Load for: the Center kernel, a brain, the probe, the shield, the validator, Phase 0 airport agents, training.
Do not load: `web/` (unless the change shows on the map), `bench/results.json`, `runs/`.

## Files

| File | What | Read when |
|---|---|---|
| `ersim.py` | Center kernel (`ErSim`: validator, truth monitor, metrics), sector `Supervisor`, B0, B1, scenarios, web export | almost always |
| `enroute.py` | world: one ARTCC (`EnRoute("ZLA")`) or a region (`EnRoute("WEST")` = ZLA + ZOA + ZAB, `EnRoute("CONUS")` = all 20): airways, fixes, SUA, routing | routes, SUA |
| `fuel.py`, `fuel_openap.json` | fuel flow by type, altitude, airspeed, phase (table built offline with OpenAP) | fuel |
| `b2.py` | B2: observation, 19 manoeuvre classes, plain-Python net, safety shield | learned brains |
| `b3.py` | B3 (PPO fine-tune of B2): weights, rollout sampler, per-flight cost | RL |
| `b2_train.py`, `b3_train.py` | training (torch, optional) | retraining only |
| `textbrain.py` | text adapter (v0.6): `describe` (traffic -> prompt), `parse` (reply -> actions), `TextBrain` = B2's primitives and shield with a text model; `RuleModel` (T0), `Chat` + `LMBrain` (OpenAI-compatible server, reply cache) | language-model entrants |
| `adsb.py` | real traffic (v0.4, `--region CONUS` since v0.5): adsb.lol day -> airliner legs -> scenario, inactive SUA, as-flown baseline, `run` | real traffic |
| `live.py` | home page data: the US replay (one brain) in lon/lat, Center outlines, instructions -> `web/live*.json` | the live map |
| `oversight.py` | oversight agent: incidents, causes, regressions, lessons | safety review |
| `bench.py` | ATM-Bench runner and leaderboard | benchmark |
| `sim.py`, `agents.py`, `world.py`, `phraseology.py` | Phase 0 airport chain (approach, tower, ground, ramp, radio) | KSAN terminal |

## Pipeline of a Center run

scenario (seeded) -> `ErSim.step` every 4 s: spawn (upstream probe) -> `brain.act(sim)` every 12 s -> `issue` -> `validate`
-> move -> truth monitor (`separation_loss`, `nmac`, `close_call`, `sua_infringement`) -> `summary()`.

## Invariants

- `issue` is the only way to change a flight. `validate` refuses unsafe instructions (logged as `rejected`).
- Learned brains act only behind the shield (probe veto, then B1's resolver). `B2NoShield` is an ablation, never deployed.
- `sim.think(role, text, cs=[...])` records a controller's reasoning; it must never change behaviour. After touching a
  brain, check the seed-0 metrics are unchanged unless the change is meant to change them.
- Probe, validator and resolver are shared by every brain: a fix there moves all brains; rerun `--compare 12` and the bench.
- Fuel is a fixed per-type table: relative, not absolute.

## Verify

`python3 -m unittest discover -s tests`; `python3 -m atmsim.ersim --compare 12` (12 min); `python3 -m atmsim.bench` (about 5 min).
