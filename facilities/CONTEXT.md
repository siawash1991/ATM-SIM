# Room: facilities (`facilities/`)

One folder per air-traffic facility. It holds what that facility's controller agents must know: what it owns, how traffic
enters and leaves it, its rules, and lessons from past incidents. Real facilities work from documents like these (FAA Order
JO 7110.65, letters of agreement, local SOPs); here they are short and describe the simulator, not the real facility.

Load for: what an agent at a facility does, its hand-off rules, its lessons. A language-model agent (planned) is given its
facility's `FACILITY.md` plus the lessons, and nothing else from this folder.
Do not load: other facilities' folders unless the task is a hand-off between them.

| Folder | Facility | Agents in the simulator | Code |
|---|---|---|---|
| `ZLA/` | Los Angeles Center (ARTCC), en-route | sector controllers (B0) or one planner over all sectors (B1-B3) | `atmsim/ersim.py`, `atmsim/b2.py`, `atmsim/b3.py` |
| `ZOA/` | Oakland Center (v0.3, WEST region) | as ZLA | `atmsim/ersim.py` |
| `ZAB/` | Albuquerque Center (v0.3, WEST region) | as ZLA | `atmsim/ersim.py` |
| `SCT/` | Southern California TRACON, KSAN arrivals | Approach | `atmsim/agents.py` (`Approach`) |
| `SAN/` | San Diego International: tower, ground, ramp | Tower, Ground, Ramp | `atmsim/agents.py` |

Supervising agents are not facilities: the oversight agent reads every facility's lessons and writes new ones (to the
Center where an incident happened); the sector supervisor (v0.3) opens and closes each Center's positions.

## Lessons

`<ID>/lessons/*.md`, written by the oversight agent (`atmsim/oversight.py`) or by hand, one per incident. Each names its
regression scenario in `bench/regressions/`. Status is `open` until a fix passes the benchmark and a person approves it.
