# ATM-SIM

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
| E4 | Brain B2: one learned network over all flights (attention over neighbours), trained by imitation of B1, flown behind a safety shield; B3 (RL fine-tune, real ADS-B) later | **B2 done**, B3 planned |
| E5 | Center → gate: ZLA hand-offs to the KSAN TRACON feed the Phase 0 chain (approach, tower, ground, ramp); en-route map links each arrival to the approach replay | **Done** |

## Quickstart (Phase 0)

```bash
python3 fetch_data.py KSAN                     # downloads data/ (not committed, see DATA.md)
python3 run.py                                 # writes runs/demo/*, web/replay.js
python3 -m unittest discover -s tests
python3 -m http.server 8765 --directory web    # open http://localhost:8765

python3 fetch_enroute.py ZLA                   # E1: FAA en-route data for Los Angeles Center (~2 MB, rate-limited, ~7 min)
python3 -m atmsim.enroute                      # airway vs direct vs SUA-free per city pair, writes web/enroute.js
python3 -m atmsim.ersim --seed 0               # E2-E4: same 60 flights under B0, B1, B2, writes runs/er_b*_s0/*, web/enroute_run.js
python3 -m atmsim.ersim --compare 12           # B0 / B1 / B2 tables below (12 seeds, ~7 min)
python3 run.py --enroute runs/er_b1_s0         # E5: the KSAN arrivals of that Center run, flown on to the gate -> web/replay.js

uv venv .venv && uv pip install -r requirements-ml.txt   # E4, optional: torch + numpy, only to retrain B2
.venv/bin/python -m atmsim.b2_train           # records B1 on seeds 100-439 (~13 min on 8 cores), trains, writes atmsim/b2_weights.json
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
| Holding (min per flight) | 0.49 | 0.34 |
| Upstream entry + departure release delay (min per flight) | 0.04 | 0.25 |
| Flight time in ZLA (min per flight) | 23.7 | 22.5 |
| Track miles / great-circle | 1.050 | 1.021 |
| Fuel (relative model, kg per flight) | 1279 | 1221 |
| Instructions incl. hand-offs (per flight) | 7.6 | 5.9 |

B1 cuts level flight in climb and descent by about 80 %, holding by 30 %, fuel by 5 %, flight time by 5 % and track miles
by 3 %, with no losses and miles-in-trail at hand-off close to B0 (10 vs 8 misses in about 520 arrivals). The price is upstream
entry delay: traffic waits a little longer outside ZLA until its entry is conflict-free (0.25 vs 0.04 min per flight). Fuel
is a fixed per-type table, so treat it as relative.

**Learned brain B2 (E4)**: one small network (about 10 k parameters) looks at every flight each 12 s probe cycle: its own
state, the B1 probe's view (predicted conflicts, whether its wanted level is clear, its slot error) and its 8 nearest
neighbours through one attention head. It picks one of 19 manoeuvres (none, climb or descend to the wanted level, step,
level-off, ±2000 ft, metering speed, ±speed, 250 kt for the profile, resume speed, 20/35° vectors, path stretch, hold,
direct); a small deterministic primitive fills in the number. It was trained by imitation of B1 on seeds 100 to 399
(153 k decisions, NONE down-sampled) and reaches 78 % recall of B1's actions on held-out seeds 400 to 439 with 0.3 % false
actions. Flown closed-loop on seeds 0 to 11 (never seen in training), behind a **safety shield**: every net action is checked by
B1's 8-minute probe before it is said, and any conflict still predicted afterwards is solved by B1's resolver.

| Metric (12 seeds x 60 flights) | B1 | B2 + shield | B2 alone (ablation) |
|---|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 18 / 4 |
| Validator rejections | 0 | 0 | 0 |
| MIT violations at hand-off | 10 | 13 | 12 |
| Arrivals at or below 11,000 ft at hand-off | 99.4 % | 98.1 % | 98.5 % |
| Level flight while climbing / descending (min per flight) | 0.25 / 0.22 | 0.33 / 0.23 | 0.30 / 0.13 |
| Holding (min per flight) | 0.34 | 0.20 | 0.17 |
| Upstream entry + departure release delay (min per flight) | 0.25 | 0.28 | 0.30 |
| Flight time in ZLA (min per flight) | 22.5 | 22.3 | 22.7 |
| Track miles / great-circle | 1.021 | 1.014 | 1.034 |
| Fuel (relative model, kg per flight) | 1221 | 1207 | 1225 |
| Instructions incl. hand-offs (per flight) | 5.9 | 5.6 | 6.8 |
| Learned brain: instructions from the net / from the shield | - | 2055 / 65 | 2947 / 0 |

With the shield, B2 has no losses and still gives 97 % of the instructions itself; on these seeds it flies slightly shorter
tracks and burns slightly less fuel than B1, at the cost of more miles-in-trail misses (13 vs 10) and a few more arrivals
high at hand-off. Without the shield, the same net has 18 losses and 4 SUA infringements: imitation alone is not safe, which
is why the shield is part of the design (and the starting point for B3, an RL fine-tune behind the same shield).
Building B2 also exposed a probe bug in all brains (the climb rate was extrapolated past FL250, where it drops from 2000 to
1100 fpm); it is fixed and the tables above include the fix.

**Center to gate (E5)**: every flight a Center brain hands off to the KSAN TRACON keeps its hand-off time, position,
altitude and type and is flown on by the Phase 0 agents: Approach (TRACON), Tower, Ground, Ramp. Entering on the approach
side it flies straight in to a join point 14 NM out; otherwise downwind (6 NM abeam, at or above 8,000 ft, 1,000 ft above
straight-in traffic) and base. Approach fixes the landing order at first contact (estimated landing time, re-sequenced after
a go-around), spaces each arrival behind whichever is tighter, the previous in sequence or the aircraft physically ahead,
first by speed and then by path stretching (extend the downwind, or a dog-leg vector for straight-in traffic), and only
clears a descent or a stretch that a 3-minute route-following probe shows clean (5 NM / 1,000 ft). The validator refuses
descents into traffic inside the 3 NM radar minimum and stretches that change the FAF or add more than 20 NM.

| Center → gate, KSAN, seeds 0 to 9 | B0 traffic | B1 traffic |
|---|---|---|
| Arrivals handed off / landed and parked | 147 / 147 | 147 / 147 |
| Losses of separation / wake-spacing losses / go-arounds in the TRACON | 0 / 0 / 0 | 0 / 0 / 0 |
| Validator rejections | 0 | 0 |
| Path stretches Approach needed | 65 | 38 |
| Closest pair on final | 4.14 NM | 4.15 NM |

Approach was tuned on seeds 0 to 4; seeds 5 to 9 were held out and are clean too. B1 traffic needs 40 % fewer stretches:
the one brain already delivers a better-spaced flow. Click a KSAN arrival on the en-route map to follow it to its stand.

Python 3.10+, standard library only (torch is needed only to retrain B2). Agents implement `act(obs, world) -> [Instr]`; every instruction is checked by the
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
atmsim/b2_train.py     B2 training (optional torch); weights committed as atmsim/b2_weights.json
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
speed, altitude and path stretches (no free vectors), slots are per corner post rather than per runway. E4: B2 is behaviour
cloning only (no DAgger or RL yet), so states B1 never visits are out of distribution; its manoeuvres are discrete classes whose
numbers (which level, which speed) come from small deterministic primitives; the first-contact plan (route + slot) stays B1's.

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
- How to cite: [CITATION.cff](CITATION.cff)
- Code and docs: **Apache License 2.0** ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- Data is **not** in this repository; it is downloaded by scripts and keeps its own licence (OpenStreetMap is ODbL). Generated
  runs that contain OSM-derived geometry must carry OSM attribution. See [DATA.md](DATA.md).
