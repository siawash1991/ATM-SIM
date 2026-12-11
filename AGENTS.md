# ATM-SIM: map (read this first, then only the room you need)

Open, reproducible multi-agent air-traffic-control simulator and benchmark on real FAA/OSM data: Los Angeles Center (ZLA)
to the San Diego (KSAN) gate, and since v0.3 three Centers together (WEST: ZLA, ZOA, ZAB) with a sector supervisor. Controllers ("brains") B0-B3 fly synthetic traffic; an oversight agent reviews every run;
ATM-Bench ranks entrants. Author: Siavash Dehnavi, DirectTo Lab. Apache-2.0. Python 3.10+, standard library only (torch only to retrain).

This repo is laid out with the Folder Method (Interpretable Context Methodology): this file is the map (layer 1), each room
has a `CONTEXT.md` (layer 2), the files in a room are the work (layer 3). Read the room's `CONTEXT.md` before its files.

## Routing

| Task | Read | Do not read |
|---|---|---|
| Change the Center sim, a brain, the shield or the probe | `atmsim/CONTEXT.md` | `web/`, `docs/research-fa.html` |
| Fuel model (OpenAP table) | `atmsim/fuel.py` (docstring) | everything else |
| Three Centers, Center-to-Center hand-offs, sector supervisor | `atmsim/CONTEXT.md`, then `Supervisor` in `atmsim/ersim.py` | training code |
| Retrain B2 / B3 | `atmsim/CONTEXT.md`, then `atmsim/b2_train.py` or `atmsim/b3_train.py` | `web/`, `facilities/` |
| Real traffic from ADS-B (adsb.lol), sim vs as flown, the lower 48 (`--region CONUS`) | `atmsim/CONTEXT.md`, then `atmsim/adsb.py` | training code, `facilities/` |
| Run or extend the benchmark, add an entrant, review incidents | `bench/CONTEXT.md` | `atmsim/b*_train.py`, `web/` |
| What a facility (ZLA Center, SoCal TRACON, KSAN tower) does, its rules and lessons | `facilities/CONTEXT.md` | `atmsim/b*_train.py` |
| Web map, approach replay, leaderboard page, deploy | `web/CONTEXT.md` | `atmsim/b*_train.py`, `runs/` |
| Phase 0 airport chain (approach, tower, ground, ramp) | `atmsim/CONTEXT.md` (Phase 0 part) | `atmsim/b*.py` |
| Concept, roadmap, why | `docs/concept.md` | everything else |
| Data sources and licences | `DATA.md` | everything else |

## Rules that always apply

- Git identity for every commit: `pishingoto@gmail.com` (GitHub `siawash1991`). Vercel blocks other authors silently.
- Never commit downloaded data (`data/`), generated runs (`runs/`) or web files built from OSM/FAA data
  (`web/replay.js`, `web/enroute.js`, `web/enroute_run.js`); they are git-ignored. OSM is ODbL.
- Large downloads (for example adsb.lol daily dumps, ~3.6 GB) and new packages or models need the owner's approval first.
  Approved so far: torch, numpy, openap (all only in `.venv`, optional).
- Every instruction goes through a validator; learned brains also go through the safety shield. Never remove either to win
  a metric. A safety fix must pass the benchmark, regressions included.
- A result that changes a metric says which seeds and scenarios it used. Report what did not work too.
- Tests: `python3 -m unittest discover -s tests` (about 5 min).

## Naming

- DirectTo Lab is the lab; ATM-SIM is its project. Repo, site, package (`atmsim`) and DOIs keep the ATM-SIM name.
- `bench/regressions/<track>-s<seed>-n<flights>-m<minutes>.json`: a traffic sample that once caused a severity A/B incident.
- `facilities/<ID>/lessons/<YYYY-MM-DD>-<entrant>-<regression id>-<callsigns>.md`: one lesson per incident.
- `runs/er_<brain>_s<seed>/`: one Center run (git-ignored).

## Status (2026-12-11)

- v0.1.0 released (DOI 10.5281/zenodo.24906562): Phase 0, E1-E5, B0-B3.
- v0.2.0 released 2026-12-09 (DOI 10.5281/zenodo.25018144): this folder layout, facility folders, oversight agent, ATM-Bench,
  agent inspector on the web map, two hold fixes found by oversight. Open lessons: B0 climb into descending traffic
  (kept, B0 is the reference). SCT Approach: 0 losses in 3,228 Center-to-gate arrivals (60 seeds x 4 brains) after the
  speed probe, CLIMB, ILS gate and RESEQUENCE fixes.
- v0.3.0 released 2026-12-10 (DOI 10.5281/zenodo.25039843): three Centers in one world (WEST: ZLA, ZOA, ZAB), Center-to-Center hand-offs, sector supervisor,
  OpenAP fuel table, west benchmark track (B1-B3 0 safety events). Open: synthetic sectors overload at the peak, no LOAs.
- v0.4.0 released 2026-12-10 (DOI 10.5281/zenodo.25054992): real traffic. One adsb.lol day (2026-12-09, downloaded with approval) -> 1,168 airliner
  flights, 14-17 UTC, flown by every brain and compared with the flights as flown (`atmsim/adsb.py`). B1-B3 0 safety events;
  B3 -10.4 % fuel vs B0, +2.8 % vs as flown (sim climb model). Open: sectors saturate under real demand, B3 arrival gaps.
- v0.5.0 released 2026-12-11 (DOI 10.5281/zenodo.25092370): all 20 lower-48 Centers (`EnRoute("CONUS")`, 116 positions), 3 h of real US traffic (4,601 flights,
  `adsb run --region CONUS`). B1-B3 0 losses, 0 SUA; B3 -1.5 % fuel vs as flown. Four shared safety fixes (probe between samples,
  hold-circle ALT check, probed path stretch, shield SUA re-route). Open: positions saturate (~100 aircraft), TRACON/tower only at KSAN.
- v0.6 (in work, 2026-12-11): text adapter (`atmsim/textbrain.py`): traffic as text every 12 s, reply `CALLSIGN ACTION` -> B2's
  actions behind B2's shield. T0 (scripted text model) is the baseline entrant; `LMBrain` talks to any OpenAI-compatible server
  (no model run yet, needs the owner's choice). New validator rule: a hold's way back to the route must be SUA-free.
  UI phase 1: the home page is a live map (globe, US replay of B3 synced to the clock, Control units panel, flight card;
  `atmsim/live.py`, MapLibre vendored, OpenFreeMap tiles). Old home page is `web/approach.html`.
  Next: run a language model through the adapter, flow manager, radio model, investigator; UI phase 2 (zoom detail,
  agent decision feed, brain switch). See `docs/concept.md`.
