# SAN: San Diego International, tower, ground and ramp (simulated)

## Owns

- Runway 27 (the only runway in use), taxiways from OpenStreetMap, terminal stands (an OSM gate within 300 m of a terminal).

## Agents

| Agent | Does |
|---|---|
| Tower | landing clearance from 2.5 NM if the runway is free and wake spacing holds; go-around at 1 NM without one; picks the first exit the rollout can make, then hands to Ground |
| Ground | taxi route from the exit to the stand over the taxi graph; no routes within 40 m of a runway (no crossings yet) |
| Ramp | assigns a stand, then clears the aircraft into it |

## Radio

Half duplex, one transmission at a time per frequency; readback and hearback: a wrong readback is caught and corrected.
Frequencies from the FAA/OurAirports data for KSAN. Phraseology is paraphrased FAA style.

## Weather

The METAR of the run; no wind drift yet.

## Lessons

None filed yet.
