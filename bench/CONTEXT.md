# Room: ATM-Bench and oversight (`bench/`)

Load for: running the benchmark, adding an entrant, reading incidents, regressions, lessons.
Do not load: training code, `web/` (except `web/bench.html` for the leaderboard page).

## Files

| File | What |
|---|---|
| `../atmsim/bench.py` | runner: tracks, entrants, scoring, writes the three outputs below |
| `../atmsim/oversight.py` | oversight agent: finds incidents in a run, explains them, files regressions and lessons |
| `results.json` | last full run (all numbers, worst incidents per entrant) |
| `LEADERBOARD.md` | the same as tables |
| `regressions/*.json` | traffic samples that once caused a severity A/B incident; every entrant flies all of them |
| `../web/bench.js` | `results.json` for the leaderboard page |

## Pipeline

1. `python3 -m atmsim.bench` runs every entrant on every track (8 processes, about 5 min).
2. Oversight reviews each run. Severity A/B incidents of a non-ablation entrant become a regression (one per traffic sample)
   and a lesson in `facilities/ZLA/lessons/`. Nothing in a controller changes automatically.
3. A fix is proposed by a person or agent, must keep every regression at zero safety events and must not move other
   tracks for the worse without saying so; then a person approves it and the lesson's status becomes `fixed in <commit>`.

## Tracks and scoring

tactical (12 samples x 60 flights / 90 min, seeds 1000-1011), stress (4 x 100 / 60 min, seeds 2000-2003), regressions.
Rank: fewest safety events (NMAC + losses of separation + hard-SUA infringements) over all tracks, then fuel per flight on
tactical. Close calls, MIT, altitude at hand-off, holding, delay and instructions are reported, not scored.

## Add an entrant

Any class with `act(sim)` that changes flights only through `sim.issue(Instr(...))`:
`python3 -m atmsim.bench --entrant MyBrain=mypkg.mymod:MyBrain --only B1 MyBrain`.
A language-model entrant needs a text adapter (planned, v0.6): observation to text, reply to `Instr`.
