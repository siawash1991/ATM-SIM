# ZAB: Albuquerque Air Route Traffic Control Center (simulated, v0.3)

## Owns

- Airspace: the FAA ZAB ARTCC boundary (high), every altitude, in the WEST region (`EnRoute("WEST")`).
- Sectors (synthetic): nearest of KPHX, KTUS, KABQ, split at FL240 into high (`ZAB:PHX-H`) and low (`ZAB:PHX-L`).
- Traffic: departures from and arrivals to KPHX, KTUS, KABQ.

## Hand-offs

- To and from ZLA and ZOA at the Center boundary. No letters of agreement yet (see ZOA).
- Arrivals at the 30 NM TRACON ring at or below 11,000 ft, 10 NM in trail per stream (corner post).

## Positions

As ZOA: one position, then high and low, then every sector, opened and closed by the sector supervisor.

## Lessons

See `lessons/`.
