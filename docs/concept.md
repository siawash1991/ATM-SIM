# Concept: one brain, gate-to-gate, continuous climb and descent

This document defines what ATM-SIM is trying to build after Phase 0, in operational terms first and ML terms second.
It is a research design, not an operational proposal.

## 1. Who controls what (US terms)

| Facility | US name | Rough job | ATM-SIM status |
|---|---|---|---|
| Clearance / Ground / Tower | ATCT | Runway and surface | Phase 0 (KSAN) |
| Approach / Departure | TRACON (e.g. SoCal TRACON "SCT") | ~30–60 NM around busy airports, up to ~FL170 | Phase 0 (arrival final only) |
| En route | ARTCC, "Center" (e.g. Los Angeles Center "ZLA") | Everything between TRACONs, split into low/high sectors | Planned (this document) |
| Flow management | TMU + ATCSCC, tools such as TBFM | Demand vs capacity, metering times | Planned, inside "the brain" |

ICAO says FIR/ACC; in the continental US the FIRs essentially follow ARTCC boundaries (ICAO code `KZLA` for Los Angeles), so
"a full FIR" in US terms means **one ARTCC's airspace and its sectors**. First target: **ZLA**, because it contains KSAN's arrival
streams (from Las Vegas, Phoenix, the Bay Area and the east) and hands them to SoCal TRACON.

Simulated span: from the moment a flight **leaves its departure TRACON** (handoff to Center) until it is **handed to the arrival
TRACON** at a meter fix / TRACON boundary. The existing Phase 0 approach-tower-ground chain then takes it to the gate.

## 2. Today's style vs the style we want

**Today (sector-tactical).** Each sector controller sees only their slice. Flights file airway routes; conflicts are found minutes
ahead and fixed with vectors, altitude changes and speed. Arrival demand is smoothed with miles-in-trail, step-down descents
("descend and maintain FL240 … 11000 … 7000") and, when it piles up, holding stacks near the airport. Each level-off and each
hold costs fuel, noise and emissions; nobody plans the whole trajectory.

**Target (strategic, one brain).** All flights are known from the first moment (filed plan + surveillance). A single planner
owns every trajectory end to end and:

1. **Flies the shortest practical path**: direct / user-preferred routes (US: NRP, Q/T RNAV routes; Europe: Free Route
   Airspace), bent only around Special Use Airspace, weather and terrain.
2. **Continuous Climb Operations (CCO, ICAO Doc 9993)** after departure: no intermediate level-offs to the cruise level.
3. **Continuous Descent Operations (CDO, ICAO Doc 9931)**: idle-thrust descent from top of descent to the final approach, no
   step-downs.
4. **Sequences arrivals early, by time, not by vectors.** Every arrival gets a scheduled time at the meter fix and runway long
   before it gets there, and the needed delay is absorbed by **speed in cruise** ("linear holding") instead of holding stacks. This
   already exists in pieces: FAA **TBFM** (time-based metering to meter fixes, schedules frozen inside a *freeze horizon*) and
   European **Extended AMAN / XMAN** (horizons cited from ~200 to 550 NM, e.g. 350 NM at Heathrow).
5. **De-conflicts strategically.** Separation (en route 5 NM / 1000 ft; terminal 3 NM) is guaranteed on the *predicted* 4D
   trajectories, so tactical vectors become the exception. This is what ICAO/FAA call **Trajectory-Based Operations (TBO)**.

Why it is hard, and therefore worth a benchmark:

- CDO and CCO need predictability; separation needs flexibility. A level-off is the cheapest tactical fix, so every conflict
  pushes against CDO/CCO.
- Uncertainty grows with horizon (wind, departure time, pilot technique). Plans must be **re-solved on a rolling horizon** and
  frozen near the meter fix, like TBFM does.
- The decision space is joint: the speed you give one flight 300 NM out changes who conflicts with whom 20 minutes later.

## 3. What "one brain" means here

One planner with the whole picture, re-planning every few seconds of simulated time:

```
state (all flights, airspace, wind, constraints)
   └─► Brain.plan(state)  ->  per flight: 4D trajectory (route, cruise level, speed profile, TOD, meter-fix time)
          └─► Safety net: conflict probe on predicted trajectories, SUA/terrain/performance checks  (deterministic, not learned)
                 └─► Instructions over radio/datalink ("proceed direct <fix>", "cross <fix> at <time>", "descend via <STAR>")
```

The safety net from Phase 0 stays the last word: nothing the brain outputs is executed unless it validates. Learning can make
the brain better; it never becomes the thing that guarantees separation.

## 4. How the brain is built and trained

A ladder, each step a baseline for the next:

| Brain | What it is | Why |
|---|---|---|
| **B0 sector-tactical** | Scripted sector controllers: airways, miles-in-trail, step descents, holding | Reproduces "today" so improvements are measured, not asserted |
| **B1 optimizer** | Rolling-horizon planner: (a) schedule meter-fix/runway times (FCFS then MILP/CP-SAT with wake and capacity constraints), (b) pick direct routes and cruise levels, (c) assign cruise speeds to meet times, (d) resolve remaining 4D conflicts with minimal-cost changes (speed > lateral offset > level) | Strong, explainable, needs no training. Becomes the teacher |
| **B2 learned (imitation)** | One network over the *set* of all flights (transformer / graph attention, shared weights) trained to reproduce B1 decisions and real ADS-B behaviour | Fast inference (amortised optimisation); handles variable traffic count |
| **B3 learned (RL fine-tune)** | Same network, fine-tuned with reinforcement learning (centralised training, e.g. PPO/MAPPO) on fuel, CDO/CCO adherence, delay, track miles; safety violations end the episode and the safety net shields execution | Can beat the teacher where the optimiser's heuristics are weak |

**B1 as built (E3, `atmsim/ersim.py`).** Deliberately simple so it stays explainable: first-come-first-served slots per
arrival stream (180 s → 160 s spacing at the corner post), an SUA-free direct route on first contact, one climb clearance to
cruise, top of descent from an idle-descent table, speed to meet the slot (linear holding), one path stretch, holding only as
a last resort, re-slotting when a flight can no longer make its slot, and inside 150 NM of hand-off a tactical check that
spaces each arrival behind the flight really ahead of it (descending aircraft may slow to 250 kt). Conflicts use an 8-minute
4D probe and the cheapest fix first (speed for same-direction traffic, short offsets, then levels); a climb or descent is
kept continuous by moving the level traffic in its way when that is clean. The MILP/CP-SAT scheduler above is still future
work. Measured result (12 seeds × 60 flights): level flight in climb/descent about −80 %, holding −30 %, fuel −5 %, flight
time −5 %, track ratio 1.050 → 1.021, 0 losses, miles-in-trail misses close to B0 (10 vs 8), but more upstream entry delay
(0.25 vs 0.04 min per flight). That delay, and the remaining misses after holding, are the first things B2/B3 should learn
to beat.

**B2 as built (E4, `atmsim/b2.py`, `atmsim/b2_train.py`).** Behaviour cloning of B1, scoped to the tactical layer: the
first-contact plan (route + slot) and the end of a hold stay algorithmic; every 12 s the network picks one of 19 manoeuvre
classes per flight and a deterministic primitive supplies the number. Input per flight: 35 own features (state, intent,
slot error, B1 probe outputs) and its 8 nearest neighbours (15 features each, in the own heading frame) through one
attention head; about 10 k parameters, trained with PyTorch, exported as JSON and run in plain Python (no torch at run time).
Safety shield: the probe vetoes unsafe net actions and B1's resolver handles whatever conflict is left. Two DAgger rounds
(B1 labels the states the net reaches) raise held-out recall from 78 % to 83 % and altitude compliance at hand-off, but do
not teach separation (more losses without the shield).

**B3 as built (E4, `atmsim/b3.py`, `atmsim/b3_train.py`).** PPO fine-tune of B2's weights behind the same shield. Shared
policy, one agent per flight; per-flight cost = fuel + priced penalties (miles-in-trail miss, arrival too high, loss,
shield intervention, vetoed action, instruction); advantage = the same flight's cost in 3 other sampled rollouts of the same
seed minus its own (leave-one-out, no value network); KL penalty to B2; checkpoint chosen on validation seeds. On seeds 0 to
11: 0 losses, the least fuel and track miles of all brains, no holding, miles-in-trail misses between B1 and B2. Lessons:
an under-priced constraint gets traded away (first run), and an optimiser probes the shield for holes (second run found
three, all fixed in shared code). Next: extend the reward past the Center boundary (TRACON stretches), a per-step value
function, and real ADS-B traffic (Phase 1).

Training data and loop:

- **Scenarios** come from real days: flights entering ZLA from adsb.lol/OpenSky history give entry times, types and
  destinations; FAA NASR gives airways, fixes and ARTCC/sector boundaries; GFS gives winds aloft.
- **Simulator** runs much faster than real time, headless; thousands of episodes with randomised wind, departure delays and
  pop-up flights (curriculum: light traffic -> peak days -> disruptions).
- **Evaluation is fixed and public**: same scenario set, same metrics, B0/B1/B2/B3 side by side.

Prior work to build on rather than repeat: TU Delft BlueSky (open ATM simulator, MIT) and its RL research line
(e.g. Brittain & Wei: multi-agent RL with attention for en-route separation), NASA ATD/TBFM papers, SESAR XMAN trials.
The gap ATM-SIM targets is the *combination*: real-data scenarios + gate-to-gate chain + a CDO/CCO-aware single planner
+ an open evaluation harness.

## 5. Metrics

| Metric | Goal |
|---|---|
| Losses of separation (5 NM/1000 ft en route, 3 NM terminal), SUA infringements | **0**, hard constraint |
| Time in level flight during climb / descent | Minimise (CCO/CDO adherence) |
| Track miles over great-circle distance | Minimise |
| Fuel / CO2 (OpenAP fuel model) | Minimise |
| Delay vs unconstrained arrival time; holding minutes | Minimise; move delay into cruise |
| Runway throughput at the arrival airport | Do not reduce |
| Instructions per flight; planner compute time | Report (workload and real-time feasibility) |

## 6. Non-goals and honesty

- Not certified, not for operational use, no claim of safety.
- Point-mass aircraft, simplified wind, no human factors model in early phases.
- A centralised brain is a single point of failure and hard to certify; real ATC is sectorised partly for these reasons. The
  benchmark measures what a central planner *could* buy, it does not argue that sectors should be removed.

## 7. After v0.2: from one Center to the whole country

The long-term target is a US-wide, always-running simulation: Centers, TRACONs and towers, each worked by agents, fed with
real traffic replayed from ADS-B with a delay (so origin and destination are known and runs are reproducible), with fuel
and CO2 saved against today's style shown live. Principles fixed now so later layers fit:

- **Model size follows the time horizon, not the facility.** Second-by-second separation stays with small networks behind
  a deterministic shield and validator, in every facility. Large language models work where decisions are slow and
  ambiguous: national flow management (reroutes, ground delays, every 10-15 min), incident investigation, explanations.
  Small fine-tuned models (LoRA) handle radio phraseology, readback checks and pilot requests.
- **Agents are instances, knowledge is files.** A supervisor opens and closes sectors with the traffic (as real facilities
  combine sectors at night) by starting another controller instance with that sector's folder under `facilities/`, not by
  training a new model. Long-running language agents fold finished work into short notes (context folding) so a 24-hour
  shift fits in memory.
- **Oversight closes the loop, people approve.** Every incident becomes a regression scenario and a lesson that all
  facilities read; fixes are proposed, must pass the benchmark, and are merged by a person.
- **Fuel savings are estimates and say so**: against B0 on the same traffic (fair), and against the real flown track
  (indicative only: real flights met winds, weather and constraints the simulator does not have).

| Version | Adds |
|---|---|
| v0.2 | done: folder layout, facility folders, oversight agent, ATM-Bench (tactical, stress, regressions), agent inspector |
| v0.3 | done: three Centers (ZLA, ZOA, ZAB) in one world, Center-to-Center hand-offs, sector supervisor that opens and closes positions, OpenAP fuel table |
| v0.4 | done: real traffic replayed from ADS-B (adsb.lol, ODbL, one day), every brain vs the flights as flown, on the map (`?r=real`) |
| v0.5 | done: all 20 CONUS Centers in one world, 3 h of real US traffic flown by every brain (`?r=us`). Not done, moved to later: TRACON and tower agents at about 30 busy airports; always-on server |
| v0.6 | in work: text adapter so a language model can enter the benchmark (done: T0 scripted baseline, 0 safety events; `LM` plugs in any OpenAI-compatible server). Next: a real language model through the adapter, flow manager, radio SLM, investigator |

Prior art at national scale exists (for example NASA's FACET). What this project adds is openness, learned controllers
behind a shield, inspectable reasoning per agent, and incidents that turn into regression tests automatically.
