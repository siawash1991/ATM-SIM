# ZLA: Los Angeles Air Route Traffic Control Center (simulated)

## Owns

- Airspace: the FAA ZLA ARTCC boundary, every altitude, from the departure TRACON ring to the arrival TRACON ring.
- Sectors (synthetic; real sector maps are not public): nearest of LAX, LAS, SAN, PSP, split at FL240 into low (`-L`) and
  high (`-H`). A flight crossing a sector line is handed off automatically (counted as an instruction).
- Traffic: KLAX, KSAN, KLAS, KPHX, KSFO city pairs; B738, A321, E175, B789.

## Accepts from upstream

- Departures at 12,000 ft at their TRACON ring, en-route entries at their requested level.
- Upstream releases a flight only if it is clear of everyone within 10 NM / 1000 ft and has no conflict within 3 min.
- B1-B3 may delay a departure's release (ground delay) so its arrival slot is met without airborne holding.

## Hands off downstream

- Arrivals at the destination's 30 NM TRACON ring, at or below 11,000 ft, 10 NM miles-in-trail per arrival stream
  (destination + corner post: NE, NW, SE, SW). KSAN arrivals go to `SCT`.
- Overflights and departures leaving ZLA at its boundary.

## Separation and safety

- 5 NM lateral or 1000 ft vertical. Every instruction is checked by the validator: no climb or descent through traffic
  within 5 NM, no descent, vector, hold or route into restricted, warning or prohibited airspace (treated as always active).
- B2/B3: every policy action is probed for 8 minutes before it is said; remaining conflicts go to B1's resolver.
- Oversight logs losses of separation, near mid-air collisions (500 ft both ways), close calls (inside 6 NM below 1000 ft)
  and SUA infringements.

## Controllers

| Brain | Style |
|---|---|
| B0 | today's sector controllers: filed airways, step climbs and descents with a 90 s coordination delay, 5-min probe, MIT by speed then holding |
| B1 | one planner: SUA-free direct routes, continuous climb and descent, arrival slots met by speed, 8-min 4D probe |
| B2 | learned policy (imitation of B1 + DAgger) behind the shield |
| B3 | B2 fine-tuned by PPO behind the shield |

## Lessons

See `lessons/`. Open lessons must be read before changing the probe, validator, resolver or shield.
