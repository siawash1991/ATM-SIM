# ATM-SIM

*A DirectTo Lab project.*

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24906562.svg)](https://doi.org/10.5281/zenodo.24906562)

[![B3, the learned controller, flying synthetic traffic through Los Angeles Center](docs/media/atm-sim-b3.gif)](https://atm-sim-sigma.vercel.app/enroute.html)

**An open, reproducible air-traffic-management simulator and benchmark, built from real data.**
AI agents control traffic from the en-route Center to the gate. The long-term question it measures: can a single planner
("one brain") that sees every flight from the first moment fly everyone on near-direct routes with continuous climb and
continuous descent, without losing separation, and how much does that buy over today's sector-by-sector control?

Live: [live map of the US (home)](https://atm-sim-sigma.vercel.app) · [KSAN approach replay](https://atm-sim-sigma.vercel.app/approach.html) · [ZLA en-route map with agent inspector](https://atm-sim-sigma.vercel.app/enroute.html) · [three Centers with the sector supervisor](https://atm-sim-sigma.vercel.app/enroute.html?r=west) · [real traffic (ADS-B), three Centers](https://atm-sim-sigma.vercel.app/enroute.html?r=real) · [the lower 48 (4,601 real flights)](https://atm-sim-sigma.vercel.app/enroute.html?r=us) · [ATM-Bench leaderboard](https://atm-sim-sigma.vercel.app/bench.html) · Concept and roadmap: [docs/concept.md](docs/concept.md)

New here, or an AI coding agent? Start at [AGENTS.md](AGENTS.md): the map of this repository and which folder to read for which task.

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
| v0.2 | Folder layout (map + rooms), facility folders with lessons, oversight agent, ATM-Bench (tactical, stress, regressions) with a leaderboard, agent inspector on the map | **Done** |
| v0.3 | Three Centers in one world (ZLA, ZOA, ZAB), Center-to-Center hand-offs, sector supervisor that opens and closes positions, OpenAP fuel model, west benchmark track | **Done** |
| v0.4 | Real traffic: one day of adsb.lol ADS-B flown by every brain, compared with the flights as really flown | **Done** |
| v0.5 | All 20 Centers of the lower 48 in one world (116 sector positions), 3 h of real US traffic (4,601 flights) flown by every brain | **Done** (TRACON and tower agents only at KSAN; no live server yet) |
| v0.6 | Language-model layer: text adapter so a language model can enter ATM-Bench (done), flow manager, radio model, incident investigator | In work |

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
python3 -m atmsim.bench                         # v0.2: ATM-Bench, every brain on every track (~6 min on 8 cores) -> bench/, web/bench.js
python3 -m atmsim.oversight --brain b1 --seed 0  # v0.2: oversight report for one run
python3 fetch_enroute.py ZOA && python3 fetch_enroute.py ZAB   # v0.3: two more Centers (~2 MB each, rate-limited)
for c in ZSE ZLC ZDV ZMP ZKC ZFW ZHU ZME ZID ZAU ZOB ZTL ZJX ZMA ZDC ZNY ZBW; do python3 fetch_enroute.py $c; done   # v0.5: the lower 48
python3 -m atmsim.enroute WEST                  # v0.3: three-Center world -> web/enroute_west.js
gh release download v2026.12.09-planes-readsb-prod-0 -R adsblol/globe_history_2026 -D data/adsblol   # v0.4: one day, 3.6 GB
python3 -m atmsim.adsb extract && python3 -m atmsim.adsb run   # real flights -> web/enroute_run_real.js (~25 min)
python3 -m atmsim.ersim --region WEST --n 150 --minutes 180 --peak --supervisor   # -> web/enroute_run_west.js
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
| MIT violations at hand-off | 9 | 12 |
| Arrivals at or below 11,000 ft at hand-off | 98.5 % | 99.4 % |
| Level flight while climbing / descending (min per flight) | 1.25 / 1.40 | 0.25 / 0.21 |
| Holding (min per flight) | 0.54 | 0.29 |
| Upstream entry + departure release delay (min per flight) | 0.04 | 0.25 |
| Flight time in ZLA (min per flight) | 23.7 | 22.4 |
| Track miles / great-circle | 1.052 | 1.020 |
| Fuel (OpenAP table, kg per flight) | 1337 | 1235 |
| Instructions incl. hand-offs (per flight) | 7.6 | 5.9 |

B1 cuts level flight in climb and descent by about 80 %, holding by 45 %, fuel by 7.6 %, flight time by 5 % and track miles
by 3 %, with no losses and miles-in-trail at hand-off close to B0 (12 vs 9 misses in about 520 arrivals). The price is upstream
entry delay: traffic waits a little longer outside ZLA until its entry is conflict-free (0.25 vs 0.04 min per flight).

*Fuel (v0.3).* Fuel now comes from a table built with [OpenAP](https://openap.dev) (TU Delft, open aircraft performance
model): fuel flow by type, altitude, true airspeed and phase (climb, level, idle descent), at one reference mass per type
and without wind ([atmsim/fuel.py](atmsim/fuel.py)); the simulator reads the table and stays standard-library Python.
Until v0.2 fuel was one cruise number per type times a fixed factor per phase, which could not see what the brains change:
a level-off at 11,000 ft costs a B738 about 50 % more fuel per mile than cruise at FL350, and an idle descent far less. With
OpenAP the savings against B0 are larger than before (12 seeds: B1 −7.6 % instead of −5.3 %, B3 −9.7 % instead of −7.0 %).
They are comparisons inside this simulator, not claims about real flights. B3 was trained with the old fuel model and is not
retrained.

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
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 0 / 0 | 34 / 0 |
| Validator rejections | 0 | 0 | 0 | 0 |
| MIT violations at hand-off | 12 | 8 | 12 | 7 |
| Arrivals at or below 11,000 ft at hand-off | 99.4 % | 99.8 % | 99.2 % | 100.0 % |
| Level flight while climbing / descending (min per flight) | 0.25 / 0.21 | 0.29 / 0.20 | 0.31 / 0.22 | 0.23 / 0.15 |
| Holding (min per flight) | 0.29 | 0.17 | 0.00 | 0.11 |
| Upstream entry + departure release delay (min per flight) | 0.25 | 0.23 | 0.29 | 0.26 |
| Flight time in ZLA (min per flight) | 22.4 | 22.2 | 22.0 | 22.3 |
| Track miles / great-circle | 1.020 | 1.014 | 1.006 | 1.021 |
| Fuel (OpenAP table, kg per flight) | 1235 | 1225 | 1207 | 1229 |
| Instructions incl. hand-offs (per flight) | 5.9 | 5.5 | 5.4 | 7.1 |
| Learned brain: instructions from the net / from the shield | - | 2027 / 51 | 1998 / 56 | 3171 / 0 |

Behind the shield both learned brains have no losses and give 97 % of the instructions themselves. B3 flies the shortest
tracks, never holds and burns the least fuel (2 % less than B1), with as many miles-in-trail misses as B1 (12; B2 has 8). What did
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
2000 to 1100 fpm); it is fixed and all tables include the fix, and the v0.2 hold fixes (below).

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
| Path stretches Approach needed | 42 | 45 | 28 | 51 |
| Closest pair on final | 4.37 NM | 4.19 NM | 3.79 NM | 4.15 NM |

Approach was tuned on seeds 0 to 4 and looked clean on 0 to 9. It was not robust: rerunning the chain on 50 more seeds
showed 19 losses of separation, 9 wake-spacing losses and 5 go-arounds in about 3,200 arrivals. Three causes, all fixed in
`atmsim/agents.py` / `atmsim/sim.py`: (1) speed changes were never probed, and the probe assumed current speeds, so a leader
slowed into a crossing follower and stretched traffic sped up toward aircraft only 5 NM away; now every speed change is probed
at assigned speeds (speeding up against everyone, slowing down against traffic ahead) and a follower never flies faster than
converging traffic ahead; (2) Approach had no vertical tool, so two arrivals on the same downwind at the same level could only
be spaced by speed; now the later one in the sequence is given 1,000 ft above (`CLIMB`) until the probe is clean; (3) the ILS
clearance was given whenever an aircraft was within 14 NM and roughly aligned, which cut a path stretch short or put it in
front of traffic already on the localizer; now it is given only with wake minimum + 1 NM to the aircraft ahead and behind.
The flight model also let a fast aircraft orbit a waypoint inside its turn radius forever; a waypoint behind it and inside
two turn radii now counts as passed.

Approach also had no way to resequence: an arrival refused the ILS for lack of spacing, with no route left, flew on and never
landed. It now gets vectors out and back (`RESEQUENCE`: turn out to 5 NM beside the final, outbound, back onto the
centreline behind the traffic; validated: same FAF, at most 45 NM extra; probed before it is said).

| Center → gate, 4 brains x 60 seeds (3,228 arrivals) | Before | After |
|---|---|---|
| Losses of separation / wake-spacing losses / go-arounds | 19 / 9 / 5 | 0 / 0 / 0 |
| Arrivals landed and parked | 3,228 | 3,228 |
| Closest pair on final | 1.72 NM | 3.67 NM |
| Path stretches / resequences | 671 / - | 733 / 8 |

Seeds 0 to 19 were used while fixing, 20 to 39 to check the first fixes, and 40 to 59 only once, at the end (before
9 / 4 / 2 in 1,040 arrivals, after 0 / 0 / 0). The price is 9 % more path stretches.

On seeds 0 to 9 B2 traffic needs the fewest stretches (28; B0 42, B1 45, B3 51). Before this fix B1 traffic needed far fewer
than B0's (39 vs 60); with a sounder Approach that gap is gone, so part of it was Approach's own weakness, not a better flow from
the Center. B3 needs the most: it never holds in the Center, so more of the spacing is left to Approach; its reward stops at
the Center boundary, and pricing TRACON work is the obvious next term. Click a KSAN arrival on the en-route map to follow it to its stand.

**ATM-Bench and oversight (v0.2)**: every brain flies the same fixed traffic on three tracks, and an **oversight agent**
reads each run's event log. It logs near mid-air collisions (inside 500 ft both ways), losses of separation, hard-SUA
infringements and close calls (kept 5 NM but came inside 6 NM below 1000 ft), and explains each from what was said to whom
and when. A serious incident becomes a **regression scenario** every entrant must fly from then on and a **lesson** in the
facility folder ([facilities/ZLA/lessons](facilities/ZLA/lessons)). It never changes a controller: fixes are proposed,
must pass the benchmark, and are approved by a person. Tracks: *tactical*, 12 held-out samples of 60 flights in 90 min
(seeds 1000 to 1011, never used for tuning or training); *stress*, 4 samples of 100 flights in 60 min (about 2.5 times the
density); *regressions*. Rank: fewest safety events over all tracks, then fuel per flight. Full tables:
[bench/LEADERBOARD.md](bench/LEADERBOARD.md); a new controller enters with `--entrant NAME=module:Class`.

| ATM-Bench (v0.6 code, 2026-12-11) | B3 | B2 | T0 (text) | B1 | B0 | B2 alone (ablation) |
|---|---|---|---|---|---|---|
| Safety events, all tracks (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 0 | 133 |
| Close calls, tactical / stress / west | 1 / 0 / 1 | 1 / 2 / 2 | 2 / 1 / 1 | 4 / 6 / 9 | 15 / 14 / 65 | 28 / 4 / 26 |
| Fuel, tactical / stress / west (kg per flight, OpenAP) | 1210 / 1296 / 2494 | 1261 / 1378 / 2547 | 1266 / 1407 / 2593 | 1279 / 1464 / 2591 | 1328 / 1509 / 2747 | 1252 / 1325 / 2549 |
| Track / great-circle, tactical | 1.007 | 1.027 | 1.034 | 1.037 | 1.053 | 1.03 |
| MIT violations, tactical | 16 | 13 | 17 | 20 | 10 | 5 |

*What oversight found on its first run.* On traffic no brain had seen, B1 had 4 losses of separation, B2 2 and B0 2,
while the 12 development seeds above showed none. Seven of the eight involved holding, and the oversight report pointed at
the instruction before each: "resume own navigation". Two bugs in code every brain shares: two aircraft that were both
holding were probed with one holding radius instead of two, and an aircraft was released from its hold at the planned time
without a probe. Both are fixed (every hold exit is probed; it holds 30 s longer if leaving would conflict). After the fix
B1, B2 and B3 have no safety events on any track or regression. B0 keeps one loss in the stress track (counted twice in the table: that sample is also a regression): its 5-minute probe let a
climb start toward descending traffic. B0 is the untuned reference, so it is left as it is and the lesson stays open. At v0.3 B3 ranked first but held tactical
miles-in-trail worst (15 vs B1's 8): its reward stops at the Center boundary. The table above is the current code: the v0.5
probe fixes also brought B0 to 0 safety events, and B1 now has the most MIT violations (20; B3 16, B0 10).

**Three Centers and a sector supervisor (v0.3)**: Los Angeles (ZLA), Oakland (ZOA) and Albuquerque (ZAB) Centers now run
as one world (`EnRoute("WEST")`, FAA open data for each). Traffic flies departure TRACON to arrival TRACON over 36 city pairs
(San Francisco, Oakland, San Jose, Sacramento, Los Angeles, San Diego, Las Vegas, Phoenix, Tucson, Albuquerque), crossing
Center boundaries on the way (about one Center-to-Center hand-off per flight). A **sector supervisor** opens and closes
controller positions with the traffic, the way facilities combine sectors at night: one position for a whole Center when
it is quiet, high and low when a position passes 12 aircraft, every sector at the peak, and back again; each open position
is one controller agent, and every decision is logged with its reason. The benchmark's *west* track flies 4 samples of 150
flights in 180 min with demand peaking mid-window ([map](https://atm-sim-sigma.vercel.app/enroute.html?r=west)).

| ATM-Bench v0.3, west track (4 x 150 flights, three Centers) | B3 | B2 | B1 | B0 |
|---|---|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 0 / 0 | 1 / 0 |
| Fuel (OpenAP, kg per flight) | 2490 | 2540 | 2575 | 2754 |
| Track / great-circle | 1.021 | 1.036 | 1.049 | 1.073 |
| Holding (min per flight) | 0.00 | 0.53 | 0.84 | 1.77 |
| Instructions per flight | 10.7 | 11.6 | 12.4 | 14.5 |
| Most positions open at once / position-hours per sample | 16 / 32.1 | 16 / 32.1 | 20 / 32.7 | 16 / 32.5 |

- B2 and B3 were trained only on ZLA traffic and fly the three Centers without a loss behind the shield (the shield-less
  ablation has 147 safety events on this track). B3 burns 9.6 % less fuel than B0.
- On seed 0 the supervisor staffs about 31 position-hours where keeping all 20 sectors open would take about 88 (65 % fewer).
- Not good enough yet: at the peak some positions carry more than 12 aircraft even with every sector open (about 50
  position-minutes per sample; on seed 0 mostly ZOA's Fresno high sector, on the San Francisco - Los Angeles corridor). Our
  sectors are synthetic and far fewer than the real ones; a real facility would also hold departures on the ground (flow
  management, planned for the language-model layer). B0 keeps its known weakness (a climb into descending traffic, now also
  in ZLA's Los Angeles high sector); Centers hand off without letters of agreement (no boundary restrictions yet).

**Real traffic (v0.4)**: the brains now fly real flights. One day of ADS-B history from [adsb.lol](https://adsb.lol)
(ODbL; 9 December 2026, 3.6 GB, about 72,700 aircraft) is streamed once and cut down to the 6,740 airliner legs that crossed
ZLA, ZOA or ZAB (`python3 -m atmsim.adsb extract`). The busiest 3 hours (14:00 to 17:00 UTC) give 1,168 flights: each keeps
its real callsign, type (mapped to the four sim types), entry time, entry point and altitude, highest level, and its flown
route simplified to 2 NM. Every brain flies these flights; the same flights *as really flown* are the reference
(`python3 -m atmsim.adsb run`, about 25 min; [map](https://atm-sim-sigma.vercel.app/enroute.html?r=real), where "REAL"
replays the real tracks next to each brain).

| 1,168 real flights, 9 Dec 2026 14-17 UTC, three Centers | B3 | B2 | B1 | B0 | As flown |
|---|---|---|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 5 | 0 pairs inside 5 NM / 800 ft at FL240+ |
| Fuel (OpenAP, kg per flight) | 2739 | 2808 | 2820 | 3026 | 2668 |
| Track miles, vs as flown | 0.991 | 1.005 | 1.009 | 1.039 | 1 |
| Time in the region, vs as flown | 0.998 | 1.026 | 1.029 | 1.094 | 1 |
| Holding (min per flight) | 0.00 | 1.36 | 1.35 | 4.08 | - |
| Instructions per flight | 6.1 | 6.3 | 6.1 | 8.4 | - |
| Arrival gaps under 4.5 NM at the TRACON hand-off | 58 | 34 | 15 | 55 | - |

(Re-run with the v0.5 code; the v0.4 release had B3 2,743 kg, B0 3,062 kg and one B0 loss.)

- On the same real flights B3 burns 9.5 % less fuel than B0 (today's style in this simulator), with no loss of separation;
  the shield-less ablation has 1,011 losses. B2 and B3 were trained only on synthetic ZLA traffic.
- The sim does **not** beat the real controllers here: B3 is 2.6 % above the flights as flown. At v0.4 that gap was mostly
  our model, not control: split by phase (first hour, B3 vs real), cruise fuel agreed within 0.3 %, but the sim climbs more
  slowly than a real jet (7.1 vs 6.5 min, about +60 kg per flight) and descends faster. Wind and the sim's speed schedule
  explain under 0.2 %. Brain against brain on the same flights is the fair comparison; sim against real is a calibration check.
- Airspace that day: 52 of the 167 restricted, warning and prohibited areas were crossed by real flights (a track segment
  inside the area, between its floor and ceiling) and are taken as inactive (no NOTAM feed; the flown tracks are the
  evidence). The other 115 stay active.
- Our first check of the real data showed 110 "losses" between real flights: every one was two aircraft on adjacent levels
  reporting 930 to 990 ft apart (25 ft steps, altimetry tolerance). With an 800 ft threshold there are none.
- Not good enough yet: real traffic is far denser than our synthetic samples (one supervisor position peaks at 112
  aircraft; all 20 synthetic sectors stay open and positions spend about 1,400 to 1,700 minutes over capacity; the real
  Centers have several times more sectors). B3 leaves more short arrival gaps at the TRACON hand-off than B1 (58 vs 15).
  B0 enters SUA 5 times. Airliners only (business jets, turboprops and GA are left out), no wind, and one day and one
  window: a single sample, not a benchmark track yet.

**The lower 48 (v0.5)**: all 20 FAA Centers in one world (`EnRoute("CONUS")`, FAA open data, 688 hard SUA areas, 116 sector
positions) and the busiest 3 hours of the same ADS-B day over the whole country (20:00 to 23:00 UTC, 4,601 airliner flights,
3,777 departures and 3,071 arrivals; `python3 -m atmsim.adsb extract --region CONUS`, then
`python3 -m atmsim.adsb run --region CONUS`, about 2 h and 3 GB of memory; [map](https://atm-sim-sigma.vercel.app/enroute.html?r=us)).

| 4,601 real flights, 9 Dec 2026 20-23 UTC, 20 Centers | B3 | B2 | B1 | B0 | As flown |
|---|---|---|---|---|---|
| Losses of separation / hard-SUA infringements | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 8 | 0 pairs inside 5 NM / 800 ft at FL240+ |
| Fuel (OpenAP, kg per flight) | 3851 | 3892 | 3907 | 4076 | 3910 |
| Fuel vs the same flights as flown | -1.5 % | -0.5 % | -0.2 % | +4.3 % | - |
| Track miles, vs as flown | 0.981 | 0.988 | 0.992 | 1.020 | 1 |
| Holding (min per flight) | 0.04 | 1.01 | 1.67 | 3.08 | - |
| Instructions per flight | 8.8 | 8.9 | 9.1 | 11.0 | - |
| Flights completed in the window | 4601 | 4598 | 4585 | 4598 | - |
| Arrival gaps under 4.5 NM at the TRACON hand-off | 120 | 66 | 60 | 94 | - |

- B3 saves about 1,035 t of fuel over B0 in these 3 hours (225 kg per flight). Over the whole country B3 is 1.5 % *below*
  the flights as flown, unlike on the West sample; longer cruise segments weigh more than the sim's slow climb. This is
  still a model comparison (no wind, sim speed schedule, direct routes the real system may not have allowed), not proof
  that real controllers could save that much.
- The shield-less ablation has 2,273 losses; the shield (probe veto, B1's resolver) is what makes B2 and B3 safe.
- Safety gaps fixed during v0.5, all in shared code and checked on the benchmark (B0-B3 0 safety events): the probe now
  checks between its 10 s samples and lets speed follow the climb; the sim climbs with the same model as the probe; a level
  change in a hold is checked against the hold circle (B1 descended into R-5002 in the US run); a path stretch is probed
  before it is issued (two B2 losses at 4.9 NM in the US run); the B2/B3 shield re-routes a flight whose route runs into
  active SUA (B3 held at FL200 flew into R-4401D).
- 149 of 688 hard SUA areas were crossed by real flights and are taken as inactive.
- Not good enough yet: our 116 synthetic positions saturate (a position peaks at 96 to 103 aircraft; about 9,100 to 10,000
  position-minutes over capacity); the real Centers have many more sectors. B3 has the most short arrival gaps (120).
  B1 leaves 10 flights unfinished at the end of the window. TRACON and tower agents run only at KSAN. One day, one window.

**Text adapter (v0.6, in work)**: a language model can now enter ATM-Bench (`atmsim/textbrain.py`). Every 12 s it gets the
flights that need attention as text, one line each with key=value notes from the same sensors B2's network sees (slot error,
predicted conflicts, SUA ahead, wanted level and whether it is clear), and answers one line per flight, `CALLSIGN ACTION`, with
B2's 19 actions. B2's primitives fill in the numbers and B2's shield stays on (probe veto, B1's resolver), so a model can be
wrong without being unsafe. T0 is the baseline: a scripted model that reads only the text. Any OpenAI-compatible server
(Ollama, LM Studio, vLLM, a hosted API) plugs in as `LM`; replies are cached so a run replays without the model.

| ATM-Bench, T0 vs the brains (fuel, kg per flight) | B3 | B2 | T0 | B1 | B0 |
|---|---|---|---|---|---|
| Safety events, all tracks | 0 | 0 | 0 | 0 | 0 |
| Tactical (12 x 60 flights) | 1210 | 1261 | 1266 | 1279 | 1328 |
| Stress (4 x 100) | 1296 | 1378 | 1407 | 1464 | 1509 |
| West (4 x 150, three Centers) | 2494 | 2547 | 2593 | 2591 | 2747 |

- T0's first benchmark run had one hard-SUA infringement (stress seed 2002: AAL2410 held beside R-2501D and resumed straight
  into it). The cause was shared: a hold was checked against SUA on its circle only. The validator now also checks the way
  back from the circle to the route (`HOLD_EXIT_INTO_SUA`); after the fix T0 has 0 safety events. B1-B3 are unchanged; B0
  moves slightly (one more close call on tactical).
- No language model has been run yet; T0 is the number to beat. One prompt per cycle covers the whole simulation (about 350
  characters on average on ZLA), which is fine for ZLA and WEST and too long for the lower 48.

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
atmsim/live.py         home page data: the US replay in lon/lat, Center outlines (web/live*.json)
atmsim/textbrain.py    text adapter (v0.6): traffic as text, model reply -> B2's actions behind the same shield; T0 (scripted), LM (any OpenAI-compatible server)
atmsim/oversight.py    oversight agent: incidents, likely causes, regression scenarios, lessons
atmsim/fuel.py         fuel flow from an OpenAP table (atmsim/fuel_openap.json, rebuilt offline with OpenAP)
atmsim/bench.py        ATM-Bench runner, scoring, leaderboard (bench/results.json, bench/LEADERBOARD.md, web/bench.js)
bench/                 benchmark room: results, leaderboard, regressions/*.json
facilities/            one folder per facility (ZLA Center, SCT TRACON, SAN tower): what its agents must know, lessons
AGENTS.md, */CONTEXT.md  map of the repository and one context file per room (Folder Method); CLAUDE.md points to AGENTS.md
fetch_enroute.py       FAA open data + Natural Earth + OurAirports for one ARTCC
run.py                 Phase 0 runner (synthetic arrivals, or --enroute: a Center run's hand-offs) -> runs/<name>/*
web/                   static viewers: live map home page (index.html, MapLibre vendored), approach replay (approach.html), en-route map (enroute.html)
bridge_gev.py          optional: serve a run as aircraft.json for the Gods Eye View 3D globe
docs/                  concept and roadmap, research report (Persian)
```

### Known simplifications

Point-mass flight, no wind drift, one runway in use, no departures, no runway crossings (routes within 40 m of a runway are
refused), stands limited to terminal stands (an OSM `aeroway=gate` within 300 m), wake minima are ICAO legacy values still to be
verified against Doc 4444, paraphrased FAA-style phraseology. En-route (E1): SUA always active and AGL limits read as MSL,
airways treated as two-way, no SIDs/STARs, no winds, sector boundaries not public (ARTCC level only), free routes avoid
convex hulls of SUA (conservative); restricted/warning/prohibited areas are hard and always active, MOAs and alert areas are
advisory. E2: synthetic traffic, point mass, instant turns, no wind, TRACONs are 30 NM rings, arrival streams are TRACON
quadrants (corner posts), sectors are synthetic (FAA sector maps are not public), fuel from an OpenAP table at one reference mass per type (no mass change, no wind),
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
`python3 run.py --enroute runs/er_b1_s0`, then `python3 -m atmsim.bench`, then (home page) `python3 -m atmsim.live` after `python3 -m atmsim.adsb run --region CONUS`, then `cd web && vercel deploy --prod --yes`. The first two must come from the same seed.

## Contributing, citing, licence

- How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md)
- Author and maintainer: **Siavash Dehnavi** ([@siawash1991](https://github.com/siawash1991)), DirectTo Lab
- How to cite: [CITATION.cff](CITATION.cff), DOI [10.5281/zenodo.24906562](https://doi.org/10.5281/zenodo.24906562) (all versions; v0.5.0 is [10.5281/zenodo.25092370](https://doi.org/10.5281/zenodo.25092370), v0.4.0 is 10.5281/zenodo.25054992, v0.3.0 is 10.5281/zenodo.25039843, v0.2.0 is 10.5281/zenodo.25018144, v0.1.0 is 10.5281/zenodo.24906563)
- Fuel model: OpenAP, Sun J., Hoekstra J.M., Ellerbroek J. (2020), Aerospace 7(8):104 (library LGPL-3.0; used offline only).
- Code and docs: **Apache License 2.0** ([LICENSE](LICENSE), [NOTICE](NOTICE)).
- Data is **not** in this repository; it is downloaded by scripts and keeps its own licence (OpenStreetMap is ODbL). Generated
  runs that contain OSM-derived geometry must carry OSM attribution. See [DATA.md](DATA.md).
