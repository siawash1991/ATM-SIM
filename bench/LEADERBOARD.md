# ATM-Bench v0.3 leaderboard (2026-12-11)

Rank: fewest safety events over all tracks, then fuel per flight on tactical.

| Rank | Entrant | Safety events, all tracks | Fuel, tactical (kg per flight) |
|---|---|---|---|
| 1 | B3 | 0 | 1210 |
| 2 | B2 | 0 | 1261 |
| 3 | T0 | 0 | 1266 |
| 4 | B1 | 0 | 1279 |
| 5 | B0 | 0 | 1328 |
| 6 | B2-noshield (ablation) | 133 | 1252 |

## tactical: 12 samples, 60 flights in 90 min

| Metric | B3 | B2 | T0 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 0 | 24 |
| Close calls | 1 | 1 | 2 | 4 | 15 | 28 |
| Probe cycles with no clean fix | 0 | 0 | 0 | 1 | 0 | 0 |
| MIT violations | 16 | 13 | 17 | 20 | 10 | 5 |
| Arrivals at altitude (%) | 98.2 | 98.7 | 98.5 | 99.1 | 98.9 | 99.1 |
| Fuel (kg per flight) | 1210 | 1261 | 1266 | 1279 | 1328 | 1252 |
| Track / great-circle | 1.007 | 1.027 | 1.034 | 1.037 | 1.053 | 1.03 |
| Holding (min per flight) | 0.0 | 0.53 | 0.88 | 0.79 | 0.54 | 0.52 |
| Upstream delay (min per flight) | 0.33 | 0.34 | 0.5 | 0.32 | 0.04 | 0.38 |
| Instructions per flight | 5.23 | 5.59 | 5.74 | 5.78 | 7.59 | 7.33 |

## stress: 4 samples, 100 flights in 60 min

| Metric | B3 | B2 | T0 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 0 | 25 |
| Close calls | 0 | 2 | 1 | 6 | 14 | 4 |
| Probe cycles with no clean fix | 5 | 1 | 0 | 2 | 0 | 0 |
| MIT violations | 17 | 14 | 3 | 18 | 9 | 4 |
| Arrivals at altitude (%) | 96.0 | 98.0 | 97.3 | 98.7 | 96.7 | 99.3 |
| Fuel (kg per flight) | 1296 | 1378 | 1407 | 1464 | 1509 | 1325 |
| Track / great-circle | 1.01 | 1.039 | 1.054 | 1.073 | 1.076 | 1.025 |
| Holding (min per flight) | 0.0 | 0.85 | 1.48 | 1.77 | 1.38 | 0.22 |
| Upstream delay (min per flight) | 0.71 | 0.64 | 1.36 | 0.74 | 0.09 | 1.03 |
| Instructions per flight | 5.98 | 6.46 | 6.26 | 6.94 | 9.11 | 9.14 |

## west: 4 samples, 150 flights in 180 min, WEST

| Metric | B3 | B2 | T0 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 0 | 40 |
| Close calls | 1 | 2 | 1 | 9 | 65 | 26 |
| Probe cycles with no clean fix | 0 | 5 | 0 | 4 | 0 | 0 |
| MIT violations | 24 | 17 | 8 | 20 | 24 | 9 |
| Arrivals at altitude (%) | 95.3 | 98.3 | 97.5 | 97.7 | 92.2 | 99.5 |
| Fuel (kg per flight) | 2494 | 2547 | 2593 | 2591 | 2747 | 2549 |
| Track / great-circle | 1.022 | 1.038 | 1.043 | 1.051 | 1.071 | 1.039 |
| Holding (min per flight) | 0.01 | 0.77 | 1.42 | 1.09 | 1.81 | 0.53 |
| Upstream delay (min per flight) | 1.05 | 1.0 | 1.53 | 0.94 | 0.08 | 1.32 |
| Instructions per flight | 10.46 | 11.18 | 10.97 | 11.59 | 14.02 | 16.51 |
| Center-to-Center hand-offs per flight | 0.97 | 0.98 | 0.96 | 0.99 | 0.96 | 0.98 |
| Frequency changes per flight | 3.29 | 3.36 | 3.36 | 3.42 | 3.4 | 3.27 |
| Most positions open at once | 16 | 20 | 16 | 20 | 16 | 16 |
| Position-hours staffed per sample | 31.8 | 32.2 | 33.7 | 32.5 | 32.0 | 31.7 |
| Position-minutes over 12 aircraft per sample | 63.8 | 61.2 | 62.5 | 66.2 | 50.0 | 60.0 |

## regressions: 9 samples

| Metric | B3 | B2 | T0 | B1 | B0 | B2-noshield |
|---|---|---|---|---|---|---|
| Safety events (NMAC + LoS + SUA) | 0 | 0 | 0 | 0 | 0 | 44 |
| Close calls | 0 | 3 | 3 | 8 | 48 | 41 |
| Probe cycles with no clean fix | 5 | 5 | 0 | 4 | 0 | 0 |
| MIT violations | 39 | 26 | 10 | 29 | 21 | 13 |
| Arrivals at altitude (%) | 95.7 | 98.5 | 97.7 | 98.7 | 95.2 | 98.8 |
| Fuel (kg per flight) | 1691 | 1750 | 1784 | 1794 | 1908 | 1767 |
| Track / great-circle | 1.015 | 1.035 | 1.046 | 1.051 | 1.077 | 1.04 |
| Holding (min per flight) | 0.0 | 0.78 | 1.4 | 1.2 | 1.55 | 0.79 |
| Upstream delay (min per flight) | 0.72 | 0.73 | 1.24 | 0.77 | 0.08 | 1.03 |
| Instructions per flight | 7.53 | 7.95 | 7.97 | 8.3 | 10.5 | 11.63 |
