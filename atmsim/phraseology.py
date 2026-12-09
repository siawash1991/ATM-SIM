"""Typed instruction -> radio text (FAA-flavoured). The typed Instr is the source of truth; text is rendered.
ponytail: phraseology is paraphrased from common FAA/ICAO usage, not copied from 7110.65; verify before claiming compliance."""
ROLE = {"APP": "Approach", "TWR": "Tower", "GND": "Ground", "RMP": "Ramp"}

def _wind(p): return "wind calm" if not p["wind_kt"] else f"wind {p['wind_dir']:03d} at {p['wind_kt']}"

def render(i, call):
    p, t = i.p, i.type
    return {
        "RADAR_CONTACT": lambda: f"{call}, {ROLE[i.role]}, radar contact, altimeter {p['altimeter']}.",
        "DESCEND": lambda: f"{call}, descend and maintain {p['alt']}.",
        "CLIMB": lambda: f"{call}, climb and maintain {p['alt']}, traffic.",
        "SPEED": lambda: f"{call}, {p['dir']} speed to {p['kt']}.",
        "CLEARED_ILS": lambda: f"{call}, cleared ILS runway {p['rwy']} approach.",
        "CONTACT": lambda: f"{call}, contact {ROLE[p['to']]}{' ' + p['freq'] if p.get('freq') else ''}.",
        "CONTINUE": lambda: f"{call}, continue approach.",
        "CLEARED_TO_LAND": lambda: f"{call}, {_wind(p)}, runway {p['rwy']}, cleared to land. Vacate {p['side']} at {p['exit_name']}.",
        "GO_AROUND": lambda: f"{call}, go around, fly runway heading, climb and maintain 3000, contact Approach.",
        "TAXI": lambda: f"{call}, taxi to stand {p['ref']} via {', '.join(p['names'])}.",
        "PARK": lambda: f"{call}, continue to stand {p['ref']}, follow the marshaller.",
        "STRETCH": lambda: f"{call}, extend downwind, I'll call your base." if p["kind"] == "downwind" else f"{call}, turn heading {p['hdg']:03d} for sequencing.",
        "RESEQUENCE": lambda: f"{call}, turn {p['turn']} heading {p['hdg']:03d}, vectors for resequencing, expect ILS runway {p['rwy']}.",
    }[t]()

def readback(i, call):
    p, t = i.p, i.type
    return {
        "DESCEND": lambda: f"Descend and maintain {p['alt']}, {call}.",
        "CLIMB": lambda: f"Climb and maintain {p['alt']}, {call}.",
        "SPEED": lambda: f"Speed {p['kt']}, {call}.",
        "CLEARED_ILS": lambda: f"Cleared ILS runway {p['rwy']}, {call}.",
        "CONTACT": lambda: f"{ROLE[p['to']]}{' ' + p['freq'] if p.get('freq') else ''}, {call}.",
        "CONTINUE": lambda: f"Continuing approach, {call}.",
        "CLEARED_TO_LAND": lambda: f"Cleared to land runway {p['rwy']}, vacate {p['side']} at {p['exit_name']}, {call}.",
        "GO_AROUND": lambda: f"Going around, runway heading, 3000, {call}.",
        "TAXI": lambda: f"Taxi to stand {p['ref']} via {', '.join(p['names'])}, {call}.",
        "PARK": lambda: f"Stand {p['ref']}, {call}.",
        "STRETCH": lambda: f"Extend downwind, {call}." if p["kind"] == "downwind" else f"Heading {p['hdg']:03d}, {call}.",
        "RESEQUENCE": lambda: f"{p['turn'].capitalize()} heading {p['hdg']:03d}, vectors for resequencing, {call}.",
    }[t]()

def checkin(to, call, **k):
    return {
        "APP": lambda: f"Approach, {call}, {k.get('alt')} descending, information Alpha." if not k.get("ga") else f"Approach, {call}, going around.",
        "TWR": lambda: f"Tower, {call}, ILS runway {k['rwy']}, {k['mile']} mile final.",
        "GND": lambda: f"Ground, {call}, clear of runway {k['rwy']}.",
        "RMP": lambda: f"Ramp, {call}, approaching stand {k['ref']}.",
    }[to]()
