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
| E3 | Brain B1: rolling-horizon optimiser (time-based sequencing, direct routes, CCO/CDO, 4D conflict resolution) | Planned |
| E4 | Brain B2/B3: one learned network over all flights (imitation of B1 + real ADS-B, then RL with a safety shield) | Planned |
| E5 | Web: en-route + approach views, Center → TRACON handoff into the Phase 0 chain | Planned |

## Quickstart (Phase 0)

```bash
python3 fetch_data.py KSAN                     # downloads data/ (not committed, see DATA.md)
python3 run.py                                 # writes runs/demo/*, web/replay.js
python3 -m unittest discover -s tests
python3 -m http.server 8765 --directory web    # open http://localhost:8765

python3 fetch_enroute.py ZLA                   # E1: FAA en-route data for Los Angeles Center (~2 MB, rate-limited, ~7 min)
python3 -m atmsim.enroute                      # airway vs direct vs SUA-free per city pair, writes web/enroute.js
python3 -m atmsim.ersim --seed 0               # E2: 60 flights / 90 min under B0, writes runs/er_b0_s0/*, web/enroute_run.js
```

First E1 result (FL350, every SUA treated as active): KLAS→KSAN is 225 NM direct (crosses R-2501), 231 NM on the shortest
SUA-free path and 301 NM on published jet airways; KPHX→KSAN 264 / 268 / 278 NM. That gap is the headroom the one-brain planner
is meant to recover.

**B0 baseline (E2)**: today's style, the reference every later brain must beat. 12 seeds × 60 synthetic flights (90 min each) between
KLAX, KSAN, KLAS, KPHX and KSFO on filed jet airways; low/high sectors split at FL240 with a 90 s coordination delay; 5-minute
route-following conflict probe (altitude first, then vectors); 10 NM miles-in-trail per arrival stream at the TRACON boundary
(speed, then holding with an EFC time).

| Metric (per flight unless noted) | B0 |
|---|---|
| Losses of separation / hard-SUA infringements (720 flights) | 0 / 0 |
| MIT violations at hand-off (521 arrivals) | 6 |
| Arrivals at or below 11,000 ft at hand-off | 96 % |
| Level flight while climbing / descending | 1.1 / 2.0 min |
| Holding | 0.5 min |
| Track miles flown / great-circle | 1.05 |
| Fuel (fixed fuel-flow table, relative only) | 1.3 t |
| Instructions incl. hand-offs | 8.9 |

Python 3.10+, standard library only. Agents implement `act(obs, world) -> [Instr]`; every instruction is checked by the
validator before it is transmitted, so a scripted, optimised, learned or LLM agent can be swapped in behind the same interface.

### Layout

```
atmsim/world.py        airport model from OurAirports + OSM (runways, taxi graph, terminal stands)
atmsim/sim.py          tick-based kernel: flights, radio channels, validator (safety net), events
atmsim/agents.py       scripted Approach / Tower / Ground / Ramp controllers (baselines)
atmsim/phraseology.py  instruction -> radio text, readbacks
atmsim/enroute.py      en-route world (ARTCC, airway graph, SUA) + airway / free-route routing
atmsim/ersim.py        en-route kernel (validator, truth monitor, metrics), B0 sector controllers, scenario generator
fetch_enroute.py       FAA open data + Natural Earth + OurAirports for one ARTCC
run.py                 scenario runner -> runs/<name>/{events.jsonl, metrics.json, replay.json}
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
upstream facilities only hand off separated traffic.

### Optional: 3D view in Gods Eye View

`python3 bridge_gev.py runs/demo --port 8090` serves a finished run as a readsb-style `aircraft.json` in real time (1x,
looping). In [gods-eye-view](https://github.com/bilawalsidhu/gods-eye-view)'s `.env` set
`LOCAL_RECEIVER_FEEDS=1090=http://localhost:8090/aircraft.json` and enable the *Local ADS-B* layer. Aircraft are labelled
`SIMULATED`.

### Hosted viewer

`web/` is deployed as a static site on Vercel. Redeploy after `python3 run.py` with `cd web && vercel deploy --prod --yes`.

## Contributing, citing, licence

- How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md)
- How to cite: [CITATION.cff](CITATION.cff)
- Code and docs: **Apache License 2.0** ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- Data is **not** in this repository; it is downloaded by scripts and keeps its own licence (OpenStreetMap is ODbL). Generated
  runs that contain OSM-derived geometry must carry OSM attribution. See [DATA.md](DATA.md).
