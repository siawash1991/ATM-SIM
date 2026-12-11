# Room: web viewers (`web/`)

Load for: the en-route map, approach replay, leaderboard page, deploying the site.
Do not load: training code, `runs/`, `bench/regressions/`.

## Files

| File | What | Built by |
|---|---|---|
| `index.html` | home page, live map (v0.6 UI phase 1): globe with the US real-traffic replay (B3), synced to the clock; Control units panel (20 Centers, open positions, aircraft each works); flight card (route, last instructions, trail). MapLibre + OpenFreeMap tiles | by hand; data from `python3 -m atmsim.live` |
| `live.json`, `live_instr.json`, `live_centers.json` | home page data: B3's US run in lon/lat (busy part only), instructions, Center outlines + world mask | `python3 -m atmsim.live` (after `adsb run --region CONUS`) |
| `vendor/maplibre/` | MapLibre GL JS 6.22.0, BSD-3-Clause, unmodified dist files (see `VERSION`) | vendored, committed |
| `enroute.html` | "Lab view": ZLA map: traffic per brain, agent inspector, oversight incidents, run metrics, fuel saved vs B0 | by hand |
| `approach.html` + `replay.js` | KSAN approach replay (Center arrivals flown to the gate) | `python3 run.py --enroute runs/er_b1_s0` |
| `bench.html` + `bench.js` | ATM-Bench leaderboard | `python3 -m atmsim.bench` |
| `enroute.js` | ZLA world geometry | `python3 -m atmsim.enroute` |
| `enroute_run.js` | seed-0 runs of every brain, with reasoning and incidents | `python3 -m atmsim.ersim --seed 0` |
| `enroute_west.js`, `enroute_run_west.js` | three Centers (`?r=west`) | `python3 -m atmsim.enroute WEST`, `python3 -m atmsim.ersim --region WEST --peak --supervisor` |
| `enroute_run_real.js` | real traffic (`?r=real`): every brain on 3 h of real flights, plus the flights as flown ("REAL") | `python3 -m atmsim.adsb run` |
| `enroute_conus.js`, `enroute_run_real_conus.js` + `enroute_run_real_conus_<brain>.js` | the lower 48 (`?r=us`); the main file has metrics, each run's frames are a separate file loaded when picked (10-30 MB each) | `python3 -m atmsim.enroute CONUS`, `python3 -m atmsim.adsb run --region CONUS` |

`replay.js`, `enroute*.js` contain OSM/FAA/ADS-B-derived data: git-ignored, built locally, deployed. ADS-B is ODbL (adsb.lol).

## Rules

- Static files only, no build step, no external scripts (MapLibre is vendored). The home page's basemap tiles come from
  OpenFreeMap at runtime (free, OSM, attribution shown by MapLibre); every other page is self-contained. Light and dark themes via CSS variables.
- Accessibility: data comparisons are real `<table>`s with `<caption>` and `scope` headers; controls are buttons/selects.
- `python3 -m atmsim.ersim --seed N` overwrites `enroute_run.js`: rebuild seed 0 last before deploying.
- `live*.json` and the `enroute*.js` files hold FAA/ADS-B/OSM-derived data: git-ignored, built locally, deployed.

## Deploy

1. `git config user.email` must be `pishingoto@gmail.com`.
2. `cd web && vercel deploy --prod --yes`, then `rm -f web/.env.local`.
3. Check https://atm-sim-sigma.vercel.app (never atm-sim.vercel.app). Local preview: `python3 -m http.server 8765 --directory web`
   through the browser pane (loopback HTTP from the shell hangs here).
