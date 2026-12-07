# ATM-SIM

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24906562.svg)](https://doi.org/10.5281/zenodo.24906562)

[![B3, the learned controller, flying synthetic traffic through Los Angeles Center](docs/media/atm-sim-b3.gif)](https://atm-sim-sigma.vercel.app/enroute.html)

**An open, reproducible air-traffic-management simulator and benchmark, built from real data.**
AI agents control traffic from the en-route Center to the gate. The long-term question it measures: can a single planner
("one brain") that sees every flight from the first moment fly everyone on near-direct routes with continuous climb and
continuous descent, without losing separation, and how much does that buy over today's sector-by-sector control?

Live: [KSAN approach replay](https://atm-sim-sigma.vercel.app) · [ZLA en-route map](https://atm-sim-sigma.vercel.app/enroute.html) ·  Concept and training plan: [docs/concept.md](docs/concept.md)

> Research prototype. Not certified, not for operational use, no safety claim.

## Status

| Phase | Scope | State |
|---|---|---|
| 0 | KSAN arrival chain: Approach → Tower → Ground → Ramp agents, pilots, half-duplex radio, readback/hearback, deterministic safety net, real airport layout + METAR, synthetic traffic | **Done** |
| 1 | Real KSAN traffic from ADS-B history, FCFS/optimised baselines, metrics harness comparing sim vs reality | Next |
| E1 | En-route world for Los Angeles Center (ZLA): ARTCC boundaries, airways, fixes, navaids, SUA, US state map; airway vs direct vs SUA-free routing; web map | **Done** (winds and sector boundaries still open) |
| E2 | Brain B0: scripted sector controllers (today's style) flying synthetic ZLA traffic, animated on the map | **Done** |
| E3 | Brain B1: one planner over every flight (time-based slots, SUA-free direct routes, CCO/CDO, 4D conflict resolution); B0 vs B1 on the same traffic, brain switch on the web map | **Done** |
| E4 | Brains B2 / B3: one learned network over all flights (attention over neighbours), trained by imitation of B1 + DAgger (B2), then fine-tuned by reinforcement learning (B3, PPO); both flown behind a safety shield | **Done** |
| E5 | Center → gate: ZLA hand-offs to the KSAN TRACON feed the Phase 0 chain (approach, tower, ground, ramp); en-route map links each arrival to the approach replay | **Done** |

## Quickstart (Phase 0)

```bash
python3 fetch_data.py KSAN                     # downloads data/ (not committed, see DATA.md)
python3 run.py                                 # writes runs/demo/*, web/replay.js
python3 -m unittest discover -s tests
python3 -m http.server 8765 --directory web    # open http://localhost:8765

python3 fetch_enroute.py ZLA                   # E1: FAA en-route data for Los Angeles Center (~2 MB, rate-limited, ~7 min)
python3 -m atmsim.enroute                      # airway vs direct vs SUA-free per city pair, writes web/enroute.js
python3 -m atmsim.ersim --seed 0               # E2-E4: same 60 flights under B0, B1, B2, B3, writes runs/er_b*_s0/*, web/enroute_run.js
python3 -m atmsim.ersim --compare 12           # B0 / B1 / B2 / B3 tables below (12 seeds, ~12 min)
python3 run.py --enroute runs/er_b1_s0         # E5: the KSAN arrivals of that Center run, flown on to the gate -> web/replay.js

uv venv .venv && uv pip install -r requirements-ml.txt   # E4, optional: torch + numpy, only to retrain B2 / B3
.venv/bin/python -m atmsim.b2_train --dagger 2  # B2: records B1 on seeds 100-439, 2 DAgger rounds (~95 min on 8 cores) -> atmsim/b2_weights.json
.venv/bin/python -m atmsim.b3_train --iters 60  # B3: PPO from B2's weights (~35 min on 8 cores) -> atmsim/b3_weights.json
```

First E1 result (FL350, every SUA treated as active): KLAS→KSAN is 225 NM direct (crosses R-2501), 231 NM on the shortest
SUA-free path and 301 NM on published jet airways; KPHX→KSAN 264 / 268 / 278 NM. That gap is the headroom the one-brain planner
is meant to recover.

**B0 vs B1 (E2, E3)**: same synthetic traffic, 12 seeds × 60 flights (90 min each) between KLAX, KSAN, KLAS, KPHX and KSFO.
*B0* is today's style, the reference every later brain must beat: filed jet airways, low/high sectors split at FL240 with a
90 s coordination delay (step climbs/descents), 5-minute conflict probe (altitude first, then vectors), 10 NM miles-in-trail
per arrival stream at the TRACON boundary (speed, then holding). *B1* is the first "one brain": it sees each flight from
first contact and gives it an SUA-free direct route, one climb to cruise (CCO), a time slot at its corner post met by speed
(linear holding), a computed top of descent (CDO) and an 8-minute 4D conflict probe with cheapest-fix-first resolution.

| Metric (12 seeds x 60 flights) | B0 | B1 |
|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 |
| Validator rejections | 2 | 0 |
| MIT violations at hand-off | 8 | 10 |
| Arrivals at or below 11,000 ft at hand-off | 98.5 % | 99.4 % |
| Level flight while climbing / descending (min per flight) | 1.25 / 1.38 | 0.25 / 0.22 |
| Holding (min per flight) | 0.49 | 0.33 |
| Upstream entry + departure release delay (min per flight) | 0.04 | 0.25 |
| Flight time in ZLA (min per flight) | 23.7 | 22.5 |
| Track miles / great-circle | 1.050 | 1.021 |
| Fuel (relative model, kg per flight) | 1279 | 1220 |
| Instructions incl. hand-offs (per flight) | 7.6 | 5.9 |

B1 cuts level flight in climb and descent by about 80 %, holding by 30 %, fuel by 5 %, flight time by 5 % and track miles
by 3 %, with no losses and miles-in-trail at hand-off close to B0 (10 vs 8 misses in about 520 arrivals). The price is upstream
entry delay: traffic waits a little longer outside ZLA until its entry is conflict-free (0.25 vs 0.04 min per flight). Fuel
is a fixed per-type table, so treat it as relative.

**Learned brains B2 and B3 (E4)**: one small network (about 10 k parameters) looks at every flight each 12 s probe cycle:
its own state, the B1 probe's view (predicted conflicts, whether its wanted level is clear, its slot error) and its 8 nearest
neighbours through one attention head. It picks one of 19 manoeuvres (none, climb or descend to the wanted level, step,
level-off, ±2000 ft, metering speed, ±speed, 250 kt for the profile, resume speed, 20/35° vectors, path stretch, hold,
direct); a small deterministic primitive fills in the number. No pretrained model is used: the network starts from random
weights and learns only from this simulator. Both are flown behind a **safety shield**: every net action is checked by B1's
8-minute probe before it is said, and any conflict still predicted afterwards is solved by B1's resolver.

- *B2* imitates B1: behaviour cloning on seeds 100 to 399 (153 k decisions), then 2 rounds of **DAgger** (the net flies, B1
  labels the states it reaches; 516 k decisions in total). Recall of B1's actions on held-out seeds 400 to 439: 78 % after
  cloning, 83 % after DAgger.
- *B3* starts from B2's weights and is fine-tuned by **PPO** to lower a per-flight cost: fuel + 500 kg per miles-in-trail
  miss + 1,000 kg per arrival too high at hand-off + 1,000 kg per loss + 30 kg per shield intervention + small costs per
  vetoed action and per instruction. Each flight is an agent of the shared policy; its advantage is its own cost against the
  same flight in 3 other sampled rollouts of the same seed. 60 iterations x 8 rollouts on seeds 102 to 221; the checkpoint is
  picked on validation seeds 440 to 447.

| Metric (12 seeds x 60 flights) | B1 | B2 + shield | B3 + shield | B2 alone (ablation) |
|---|---|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 0 / 0 | 36 / 0 |
| Validator rejections | 0 | 0 | 0 | 0 |
| MIT violations at hand-off | 10 | 14 | 12 | 7 |
| Arrivals at or below 11,000 ft at hand-off | 99.4 % | 99.8 % | 99.2 % | 100.0 % |
| Level flight while climbing / descending (min per flight) | 0.25 / 0.22 | 0.29 / 0.20 | 0.31 / 0.22 | 0.22 / 0.15 |
| Holding (min per flight) | 0.33 | 0.17 | 0.00 | 0.08 |
| Upstream entry + departure release delay (min per flight) | 0.25 | 0.23 | 0.29 | 0.24 |
| Flight time in ZLA (min per flight) | 22.5 | 22.2 | 22.0 | 22.3 |
| Track miles / great-circle | 1.021 | 1.014 | 1.006 | 1.020 |
| Fuel (relative model, kg per flight) | 1220 | 1206 | 1195 | 1207 |
| Instructions incl. hand-offs (per flight) | 5.9 | 5.6 | 5.4 | 7.1 |
| Learned brain: instructions from the net / from the shield | - | 2051 / 55 | 1998 / 56 | 3179 / 0 |

Behind the shield both learned brains have no losses and give 97 % of the instructions themselves. B3 flies the shortest
tracks, never holds and burns the least fuel (2 % less than B1), with miles-in-trail misses between B1 and B2. What did
**not** work, reported on purpose:

- *DAgger does not teach separation.* It made B2 better at its job (altitude at hand-off 98.1 % to 99.8 %, fewer shield
  interventions, 65 to 55), but without the shield the net has *more* losses than after cloning alone (18 to 36). Avoiding
  conflicts is rare in the labels and is left to the shield, which is therefore part of the design, not an add-on.
- *A reward has to price a constraint, not mention it.* A first B3 run with 300 / 200 kg for a miles-in-trail miss / an
  arrival too high learned to trade hand-off altitude for fuel (96.4 % of arrivals at altitude). Raising both fixed it.
- *RL found holes in the shield.* The second B3 run, on seeds it had never seen, had 2 losses and 2 SUA infringements behind
  the shield. All three causes were in code every brain shares and are fixed: the probe assumed a speed increase was
  reachable beyond the aircraft's speed at its level, the validator checked a vector against SUA only at the current level
  and not on the way back to the route, and the resolver gave up on pairs already inside its buffer (the buffer for
  prediction error now starts after t = 0). B0 is unchanged; B1 moves marginally (holding 0.34 to 0.33 min, fuel 1221 to
  1220 kg per flight).

Earlier, building B2 also exposed a probe bug in all brains (the climb rate was extrapolated past FL250, where it drops from
2000 to 1100 fpm); it is fixed and all tables include the fix.

**Center to gate (E5)**: every flight a Center brain hands off to the KSAN TRACON keeps its hand-off time, position,
altitude and type and is flown on by the Phase 0 agents: Approach (TRACON), Tower, Ground, Ramp. Entering on the approach
side it flies straight in to a join point 14 NM out; otherwise downwind (6 NM abeam, at or above 8,000 ft, 1,000 ft above
straight-in traffic) and base. Approach fixes the landing order at first contact (estimated landing time, re-sequenced after
a go-around), spaces each arrival behind whichever is tighter, the previous in sequence or the aircraft physically ahead,
first by speed and then by path stretching (extend the downwind, or a dog-leg vector for straight-in traffic), and only
clears a descent or a stretch that a 3-minute route-following probe shows clean (5 NM / 1,000 ft). The validator refuses
descents into traffic inside the 3 NM radar minimum and stretches that change the FAF or add more than 20 NM.

| Center → gate, KSAN, seeds 0 to 9 | B0 traffic | B1 traffic | B2 traffic | B3 traffic |
|---|---|---|---|---|
| Arrivals handed off / landed and parked | 147 / 147 | 147 / 147 | 147 / 147 | 147 / 147 |
| Losses of separation / wake-spacing losses / go-arounds in the TRACON | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| Validator rejections | 0 | 0 | 0 | 0 |
| Path stretches Approach needed | 65 | 38 | 27 | 57 |
| Closest pair on final | 4.14 NM | 4.15 NM | 3.86 NM | 4.21 NM |

Approach was tuned on seeds 0 to 4; seeds 5 to 9 were held out and are clean too. B1 traffic needs 40 % fewer stretches:
the one brain already delivers a better-spaced flow. B3 is the exception among the planners: it never holds in the Center, so
more of the spacing is left to Approach (57 stretches); its reward stops at the Center boundary, and pricing TRACON work is
the obvious next term. Click a KSAN arrival on the en-route map to follow it to its stand.

Python 3.10+, standard library only (torch is needed only to retrain B2 / B3). Agents implement `act(obs, world) -> [Instr]`; every instruction is checked by the
validator before it is transmitted, so a scripted, optimised, learned or LLM agent can be swapped in behind the same interface.

### Layout

```
atmsim/world.py        airport model from OurAirports + OSM (runways, taxi graph, terminal stands)
atmsim/sim.py          tick-based kernel: flights, radio channels, validator (safety net), events
atmsim/agents.py       scripted Approach / Tower / Ground / Ramp controllers (baselines)
atmsim/phraseology.py  instruction -> radio text, readbacks
atmsim/enroute.py      en-route world (ARTCC, airway graph, SUA) + airway / free-route routing
atmsim/ersim.py        en-route kernel (validator, truth monitor, metrics), B0 sector controllers, B1 one-brain planner, scenarios
atmsim/b2.py           B2 learned brain: observation, action classes, plain-Python inference, safety shield; B1 recorder
atmsim/b2_train.py     B2 training: cloning + DAgger (optional torch); weights committed as atmsim/b2_weights.json
atmsim/b3.py           B3: RL fine-tune of B2 (same network, same shield); rollout sampler and per-flight cost
atmsim/b3_train.py     B3 training: PPO (optional torch); weights committed as atmsim/b3_weights.json
fetch_enroute.py       FAA open data + Natural Earth + OurAirports for one ARTCC
run.py                 Phase 0 runner (synthetic arrivals, or --enroute: a Center run's hand-offs) -> runs/<name>/*
web/                   static viewers: approach replay (index.html), en-route map (enroute.html)
bridge_gev.py          optional: serve a run as aircraft.json for the Gods Eye View 3D globe
docs/                  concept, research report (Persian)
```

### Known simplifications

Point-mass flight, no wind drift, one runway in use, no departures, no runway crossings (routes within 40 m of a runway are
refused), stands limited to terminal stands (an OSM `aeroway=gate` within 300 m), wake minima are ICAO legacy values still to be
verified against Doc 4444, paraphrased FAA-style phraseology. En-route (E1): SUA always active and AGL limits read as MSL,
airways treated as two-way, no SIDs/STARs, no winds, sector boundaries not public (ARTCC level only), free routes avoid
convex hulls of SUA (conservative); restricted/warning/prohibited areas are hard and always active, MOAs and alert areas are
advisory. E2: synthetic traffic, point mass, instant turns, no wind, TRACONs are 30 NM rings, arrival streams are TRACON
quadrants (corner posts), sectors are synthetic (FAA sector maps are not public), fuel from a fixed per-type table (OpenAP later),
upstream facilities only hand off separated traffic. E3: B1 uses first-come-first-served slots (no optimiser yet), constant-speed
4D probe with a 1 NM buffer, inside 150 NM of hand-off a tactical in-trail check spaces each arrival behind the
flight really ahead of it, no winds in the timing model. E5: one fixed TRACON pattern per runway (no STARs), Approach separates with
speed, altitude and path stretches (no free vectors), slots are per corner post rather than per runway. E4: the learned
brains choose discrete manoeuvre classes whose numbers (which level, which speed) come from small deterministic primitives; the
first-contact plan (route + slot) stays B1's; separation is the shield's job (not learned); B3's credit is per flight over the
whole episode (no value function) and its reward ends at the Center boundary; 12 test seeds, so differences of a few
miles-in-trail misses are within noise.

### Optional: 3D view in Gods Eye View

`python3 bridge_gev.py runs/demo --port 8090` serves a finished run as a readsb-style `aircraft.json` in real time (1x,
looping). In [gods-eye-view](https://github.com/bilawalsidhu/gods-eye-view)'s `.env` set
`LOCAL_RECEIVER_FEEDS=1090=http://localhost:8090/aircraft.json` and enable the *Local ADS-B* layer. Aircraft are labelled
`SIMULATED`.

### Hosted viewer

`web/` is deployed as a static site on Vercel. The hosted pages are one chain: `python3 -m atmsim.ersim --seed 0`, then
`python3 run.py --enroute runs/er_b1_s0`, then `cd web && vercel deploy --prod --yes`. Both files must come from the same seed.

## Contributing, citing, licence

- How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md)
- Author and maintainer: **Siavash Dehnavi** ([@siawash1991](https://github.com/siawash1991))
- How to cite: [CITATION.cff](CITATION.cff), DOI [10.5281/zenodo.24906562](https://doi.org/10.5281/zenodo.24906562) (all versions; v0.1.0 is 10.5281/zenodo.24906563)
- Code and docs: **Apache License 2.0** ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- Data is **not** in this repository; it is downloaded by scripts and keeps its own licence (OpenStreetMap is ODbL). Generated
  runs that contain OSM-derived geometry must carry OSM attribution. See [DATA.md](DATA.md).
