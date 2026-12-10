# ATM-Bench v0.3 leaderboard (2026-12-10)

Rank: fewest safety events over all tracks, then fuel per flight on tactical.

| Rank | Entrant | Safety events, all tracks | Fuel, tactical (kg per flight) |
|---|---|---|---|
| 1 | B3 | 0 | 1202 |
| 2 | B2 | 0 | 1253 |
| 3 | B1 | 0 | 1255 |
| 4 | B0 | 4 | 1328 |
| 5 | B2-noshield (ablation) | 254 | 1238 |

## tactical: 12 samples, 60 flights in 90 min

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 21 |
| Close calls | 4 | 5 | 7 | 13 | 20 |
| Probe cycles with no clean fix | 2 | 3 | 2 | 0 | 0 |
| MIT violations | 15 | 14 | 8 | 6 | 13 |
| Arrivals at altitude (%) | 99.1 | 99.1 | 99.3 | 98.9 | 99.4 |
| Fuel (kg per flight) | 1202 | 1253 | 1255 | 1328 | 1238 |
| Track / great-circle | 1.007 | 1.028 | 1.032 | 1.054 | 1.026 |
| Holding (min per flight) | 0.0 | 0.6 | 0.61 | 0.55 | 0.19 |
| Upstream delay (min per flight) | 0.29 | 0.31 | 0.24 | 0.04 | 0.32 |
| Instructions per flight | 5.42 | 5.9 | 5.94 | 7.61 | 7.24 |

## stress: 4 samples, 100 flights in 60 min

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 1 | 22 |
| Close calls | 7 | 3 | 3 | 19 | 16 |
| Probe cycles with no clean fix | 0 | 1 | 2 | 1 | 0 |
| MIT violations | 13 | 9 | 9 | 11 | 7 |
| Arrivals at altitude (%) | 97.7 | 99.0 | 98.7 | 97.0 | 99.3 |
| Fuel (kg per flight) | 1293 | 1356 | 1366 | 1510 | 1337 |
| Track / great-circle | 1.01 | 1.029 | 1.045 | 1.079 | 1.035 |
| Holding (min per flight) | 0.0 | 0.54 | 0.8 | 1.44 | 0.32 |
| Upstream delay (min per flight) | 0.51 | 0.63 | 0.43 | 0.1 | 0.68 |
| Instructions per flight | 6.3 | 6.5 | 6.89 | 9.46 | 8.94 |

## west: 4 samples, 150 flights in 180 min, WEST

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 1 | 147 |
| Close calls | 3 | 5 | 22 | 86 | 55 |
| Probe cycles with no clean fix | 0 | 5 | 4 | 1 | 0 |
| MIT violations | 32 | 15 | 13 | 32 | 14 |
| Arrivals at altitude (%) | 96.2 | 97.3 | 98.7 | 91.8 | 97.8 |
| Fuel (kg per flight) | 2490 | 2540 | 2575 | 2754 | 2663 |
| Track / great-circle | 1.021 | 1.036 | 1.049 | 1.073 | 1.064 |
| Holding (min per flight) | 0.0 | 0.53 | 0.84 | 1.77 | 2.19 |
| Upstream delay (min per flight) | 0.93 | 0.87 | 0.9 | 0.07 | 1.08 |
| Instructions per flight | 10.7 | 11.56 | 12.39 | 14.5 | 15.94 |
| Center-to-Center hand-offs per flight | 0.97 | 0.97 | 0.99 | 0.96 | 0.99 |
| Frequency changes per flight | 3.3 | 3.36 | 3.39 | 3.41 | 3.34 |
| Most positions open at once | 16 | 16 | 20 | 16 | 16 |
| Position-hours staffed per sample | 32.1 | 32.1 | 32.7 | 32.5 | 34.6 |
| Position-minutes over 12 aircraft per sample | 51.2 | 58.8 | 56.2 | 51.2 | 61.2 |

## regressions: 8 samples

| Metric | B3 | B2 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 2 | 64 |
| Close calls | 5 | 3 | 9 | 44 | 32 |
| Probe cycles with no clean fix | 0 | 4 | 3 | 2 | 0 |
| MIT violations | 28 | 13 | 12 | 21 | 18 |
| Arrivals at altitude (%) | 97.7 | 98.5 | 99.4 | 97.2 | 98.9 |
| Fuel (kg per flight) | 1491 | 1552 | 1563 | 1700 | 1569 |
| Track / great-circle | 1.013 | 1.033 | 1.042 | 1.078 | 1.043 |
| Holding (min per flight) | 0.0 | 0.77 | 0.9 | 1.46 | 0.82 |
| Upstream delay (min per flight) | 0.44 | 0.57 | 0.5 | 0.08 | 0.74 |
| Instructions per flight | 7.03 | 7.44 | 7.68 | 10.01 | 9.6 |
