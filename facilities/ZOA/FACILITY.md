# ZOA: Oakland Air Route Traffic Control Center (simulated, v0.3)

## Owns

- Airspace: the FAA ZOA ARTCC boundary (high), every altitude, in the WEST region (`EnRoute("WEST")`).
- Sectors (synthetic): nearest of KSFO, KSMF, KFAT, split at FL240 into high (`ZOA:SFO-H`) and low (`ZOA:SFO-L`).
- Traffic: departures from and arrivals to KSFO, KOAK, KSJC, KSMF; overflights between ZLA and points north.

## Hand-offs

- To and from ZLA and ZAB at the Center boundary (counted as Center-to-Center hand-offs). No letters of agreement are
  modelled yet: the receiving Center takes the flight as it comes (no boundary altitude or miles-in-trail restrictions).
- Arrivals to the Bay Area airports at their 30 NM TRACON ring at or below 11,000 ft, 10 NM in trail per stream.

## Positions

The sector supervisor (`atmsim/ersim.py`, `Supervisor`) opens one position for all of ZOA when it is quiet, high and low
when a position passes 12 aircraft, and every sector at the peak; it combines them again as traffic falls.

## Lessons

See `lessons/` (created by the oversight agent when an incident happens here).
