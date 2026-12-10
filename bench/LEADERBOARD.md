# ATM-Bench v0.3 leaderboard (2026-12-10)

Rank: fewest safety events over all tracks, then fuel per flight on tactical.

| Rank | Entrant | Safety events, all tracks | Fuel, tactical (kg per flight) |
|---|---|---|---|
| 1 | B3 | 0 | 1211 |
| 2 | B2 | 0 | 1261 |
| 3 | B1 | 0 | 1279 |
| 4 | B0 | 0 | 1328 |
| 5 | B2-noshield (ablation) | 133 | 1252 |

## tactical: 12 samples, 60 flights in 90 min

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 24 |
| Close calls | 1 | 1 | 4 | 14 | 28 |
| Probe cycles with no clean fix | 0 | 0 | 1 | 0 | 0 |
| MIT violations | 16 | 13 | 20 | 10 | 5 |
| Arrivals at altitude (%) | 98.2 | 98.7 | 99.1 | 98.9 | 99.1 |
| Fuel (kg per flight) | 1211 | 1261 | 1279 | 1328 | 1252 |
| Track / great-circle | 1.007 | 1.027 | 1.037 | 1.053 | 1.03 |
| Holding (min per flight) | 0.0 | 0.53 | 0.79 | 0.54 | 0.52 |
| Upstream delay (min per flight) | 0.33 | 0.34 | 0.32 | 0.04 | 0.38 |
| Instructions per flight | 5.22 | 5.59 | 5.78 | 7.59 | 7.33 |

## stress: 4 samples, 100 flights in 60 min

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 25 |
| Close calls | 0 | 2 | 6 | 14 | 4 |
| Probe cycles with no clean fix | 5 | 1 | 2 | 0 | 0 |
| MIT violations | 18 | 13 | 20 | 9 | 4 |
| Arrivals at altitude (%) | 95.7 | 98.0 | 98.7 | 96.7 | 99.3 |
| Fuel (kg per flight) | 1299 | 1379 | 1468 | 1509 | 1325 |
| Track / great-circle | 1.011 | 1.039 | 1.074 | 1.076 | 1.025 |
| Holding (min per flight) | 0.0 | 0.85 | 1.83 | 1.38 | 0.22 |
| Upstream delay (min per flight) | 0.74 | 0.67 | 0.73 | 0.09 | 1.03 |
| Instructions per flight | 6.05 | 6.45 | 7.01 | 9.11 | 9.14 |

## west: 4 samples, 150 flights in 180 min, WEST

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 40 |
| Close calls | 2 | 1 | 8 | 65 | 26 |
| Probe cycles with no clean fix | 0 | 17 | 4 | 0 | 0 |
| MIT violations | 25 | 18 | 23 | 24 | 9 |
| Arrivals at altitude (%) | 95.3 | 98.2 | 97.7 | 92.2 | 99.5 |
| Fuel (kg per flight) | 2494 | 2546 | 2617 | 2747 | 2549 |
| Track / great-circle | 1.022 | 1.038 | 1.056 | 1.071 | 1.039 |
| Holding (min per flight) | 0.01 | 0.75 | 1.31 | 1.81 | 0.53 |
| Upstream delay (min per flight) | 1.05 | 1.0 | 0.98 | 0.08 | 1.32 |
| Instructions per flight | 10.45 | 11.17 | 11.79 | 14.02 | 16.51 |
| Center-to-Center hand-offs per flight | 0.97 | 0.98 | 1.0 | 0.96 | 0.98 |
| Frequency changes per flight | 3.29 | 3.36 | 3.41 | 3.4 | 3.27 |
| Most positions open at once | 16 | 20 | 20 | 16 | 16 |
| Position-hours staffed per sample | 31.8 | 32.2 | 32.6 | 32.0 | 31.7 |
| Position-minutes over 12 aircraft per sample | 63.8 | 61.2 | 67.5 | 50.0 | 60.0 |

## regressions: 9 samples

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 44 |
| Close calls | 0 | 2 | 8 | 48 | 41 |
| Probe cycles with no clean fix | 5 | 5 | 4 | 0 | 0 |
| MIT violations | 40 | 26 | 31 | 20 | 13 |
| Arrivals at altitude (%) | 95.6 | 98.4 | 98.7 | 95.2 | 98.8 |
| Fuel (kg per flight) | 1693 | 1751 | 1800 | 1909 | 1767 |
| Track / great-circle | 1.016 | 1.035 | 1.052 | 1.078 | 1.04 |
| Holding (min per flight) | 0.0 | 0.79 | 1.25 | 1.56 | 0.79 |
| Upstream delay (min per flight) | 0.74 | 0.74 | 0.77 | 0.08 | 1.03 |
| Instructions per flight | 7.55 | 7.96 | 8.36 | 10.46 | 11.63 |
