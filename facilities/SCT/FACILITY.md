# SCT: Southern California TRACON, San Diego arrivals (simulated)

## Owns

- A 30 NM ring around KSAN, from the Center hand-off down to the final approach fix of runway 27.

## Accepts from ZLA

- Arrivals at the ring at or below 11,000 ft, 10 NM in trail per stream, with their hand-off time, position, altitude and type.

## Procedure (one fixed pattern; no STARs yet)

- Entering on the approach side: straight in to a join point 14 NM out.
- Otherwise: downwind 6 NM abeam, at or above 8,000 ft (1,000 ft above straight-in traffic), base turn 18 NM out.
- Landing order fixed at first contact by estimated landing time, re-sequenced after a go-around.
- Spacing behind the tighter of the previous in sequence and the aircraft physically ahead: speed first (250 / 210 / 180 kt
  bands), then a path stretch (extend the downwind, or a dog-leg for straight-in traffic).
- A descent or stretch is cleared only if a 3-minute route-following probe shows 5 NM / 1000 ft. The probe flies everyone at
  their assigned speed. A speed change is said only if it creates no new conflict inside 3.5 NM (speeding up: with anyone;
  slowing down: with traffic ahead), and a follower never closes on converging traffic ahead.
- A predicted conflict that speed cannot solve: the later aircraft in the sequence gets 1,000 ft above (`CLIMB`).
- ILS clearance only with wake minimum + 1 NM to the aircraft ahead and behind on the localizer. Refused, with no route
  left: vectors out and back (`RESEQUENCE`: 5 NM beside the final, outbound, back onto the centreline behind the traffic),
  probed before it is said; the landing order is then decided again.

## Validator

- Refuses resequences that change the FAF or add more than 45 NM; refuses descents (and climbs) into traffic inside the 3 NM radar minimum, stretches that change the FAF or add more than 20 NM,
  speeds outside 140-250 kt, and approach clearances that break wake spacing.
- Wake minima: ICAO legacy values (H-H 4, H-M 5, H-L 6, M-L 5 NM, otherwise 3 NM). Unverified against Doc 4444 / JO 7110.126.

## Hands off

To `SAN` Tower at 9 NM on the localizer.

## Lessons

See `lessons/`.
