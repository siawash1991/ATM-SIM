"""Text adapter (v0.6): a controller brain that reads the traffic as text and answers in text, so a language model can enter
ATM-Bench. Same action space (the 19 manoeuvre classes of B2), same primitives and the same safety shield as B2: the model only
picks *what* to do per flight; the probe can refuse it, and B1's resolver fixes any conflict still predicted. The validator stays on.

Once per probe cycle (12 s) `describe()` writes one prompt with every flight that has something going on (one line each,
key=value notes from the same sensors B2's network sees); the model replies one line per flight, `CALLSIGN ACTION`;
`parse()` reads it. Flights not named keep their clearance.

Models
  RuleModel   scripted, reads only the prompt text. Entrant T0: the text baseline, and the round-trip check of the adapter.
  Chat        any OpenAI-compatible /v1/chat/completions server (Ollama, LM Studio, vLLM, hosted APIs). Entrant LM, set up by
              ATMSIM_LM_URL (e.g. http://localhost:11434/v1), ATMSIM_LM_MODEL, ATMSIM_LM_KEY (optional), ATMSIM_LM_EVERY
              (ask every k-th cycle, default 5). Replies are cached in runs/lm_cache.jsonl (ATMSIM_LM_CACHE), keyed by model
              and prompt, so a run replays without the model.

  python3 -m atmsim.bench --entrant LM=atmsim.textbrain:LMBrain --only B2 T0 LM

ponytail: one prompt per cycle for the whole sim (fine for ZLA / WEST, too long for CONUS); per-sector prompts when needed."""
import hashlib, json, os, re, urllib.request
from pathlib import Path
from .b2 import B2, CLASSES, SAY

SYSTEM = ("You are an en-route air traffic controller. Every 12 s you get the flights that need attention, one per line, with "
          "key=value notes. Altitudes in ft, speeds in kt, rem = NM to the hand-off point. vs = climb/desc/level. "
          "slot_spare = seconds an arrival must lose to meet its slot, beyond_speed = seconds speed alone cannot absorb, "
          "meter_kt = the speed that meets the slot, conflict = another flight it loses separation with in that many seconds "
          "on present clearances, sua_ahead = its route runs into active restricted airspace.\n"
          "Actions:\n" + "\n".join(f"{c}: {SAY[c]}" for c in CLASSES[1:]) +
          "\nReply with one line per flight you act on, exactly `CALLSIGN ACTION`, nothing else. Flights you do not name keep "
          "their clearance. Every action is checked by a conflict probe and may be refused; a safety system resolves conflicts left over.")


def describe(br, sim, act, obs, conf):
    """Prompt text for this cycle: one line per flight with something going on."""
    lines = []
    for f in act:
        own, _ = obs[f.cs]
        n = []
        if own[23] and (own[27] or own[25] > 0 or abs(own[24]) >= 0.05):          # an arrival off its slot by 30 s or more
            n += [f"slot_spare={round(own[24] * 600)}s", f"beyond_speed={round(own[25] * 600)}s",
                  f"meter_kt={round(own[26] * f.cruise) or 'normal'}", f"speed_change={'yes' if own[27] else 'no'}"]
        cf = sorted((t, b) for (a, b), t in conf.items() if a == f.cs)
        n += [f"conflict={b}@{t}s" for t, b in cf]
        if own[29]: n.append("sua_ahead")
        if own[30]: n.append("fast_for_descent")
        if f.hold: n.append(f"holding efc={round(max(0, f.efc - sim.t))}s")
        if abs(f.want - f.cleared) >= 1: n.append(f"want={round(f.want)} want_clear={'yes' if own[33] else 'no'}")
        if not n: continue
        vs = "climb" if f.vs() > 0 else "desc" if f.vs() < 0 else "level"
        lines.append(f"{f.cs} {f.actype} {'arr' if f.arr else 'dep'} alt={round(f.alt)} cleared={round(f.cleared)} vs={vs} "
                     f"gs={round(f.gs)} spd={round(f.spd_cmd) or 'normal'} rem={round(f.remaining())}"
                     f"{' stretched' if f.cs in br.stretched else ''} | " + " ".join(n))
    return f"t={round(sim.t)}s, {len(act)} flights active, {len(lines)} need attention:\n" + "\n".join(lines) if lines else ""


LINE = re.compile(r"^[\s*\-`>\d.)]*([A-Z0-9+]{2,10})\W+([A-Z_0-9]+)\W*$")

def parse(reply, known):
    """`CALLSIGN ACTION` lines -> ({cs: class}, bad lines). Unknown callsigns, unknown actions and repeats count as bad."""
    picks, bad = {}, 0
    for ln in reply.upper().splitlines():
        if not ln.strip(): continue
        m = LINE.match(ln)
        if m and m[1] in known and m[2] in CLASSES and m[1] not in picks: picks[m[1]] = m[2]
        else: bad += 1
    return picks, bad


class RuleModel:
    """Scripted text model: reads only the prompt (no simulator access), first matching rule per flight."""
    name = "rules"
    def __call__(self, system, prompt):
        out = []
        for ln in prompt.splitlines()[1:]:
            cs, kv = ln.split()[0], dict(w.split("=", 1) if "=" in w else (w, "") for w in ln.split())
            conflict = any(w.startswith("conflict=") for w in ln.split())
            c = ("DIRECT" if "sua_ahead" in kv else
                 "LEVEL_OFF" if conflict and kv["vs"] != "level" else
                 "ALT_WANT" if kv.get("want_clear") == "yes" and not conflict else
                 "SPD_250" if "fast_for_descent" in kv else
                 ("STRETCH" if int(kv["rem"]) > 80 and "stretched" not in kv else "HOLD") if int(kv.get("beyond_speed", "0s")[:-1]) > 60 else
                 "SPD_METER" if kv.get("speed_change") == "yes" else None)
            if c: out.append(f"{cs} {c}")
        return "\n".join(out)


class Chat:
    """OpenAI-compatible chat client (stdlib), temperature 0, with a reply cache on disk."""
    def __init__(self, url, model, key=None, cache=None, timeout=300):
        self.url, self.name, self.key, self.timeout = url.rstrip("/") + "/chat/completions", model, key, timeout
        self.cache = Path(cache or os.environ.get("ATMSIM_LM_CACHE") or Path(__file__).parent.parent / "runs" / "lm_cache.jsonl")
        self.mem = {}
        if self.cache.exists():
            for ln in self.cache.read_text().splitlines():
                try: r = json.loads(ln); self.mem[r["k"]] = r["reply"]
                except (ValueError, KeyError): pass                      # a line cut by a parallel writer

    def __call__(self, system, prompt):
        k = hashlib.sha256(f"{self.name}\n{system}\n{prompt}".encode()).hexdigest()
        if k in self.mem: return self.mem[k]
        body = json.dumps({"model": self.name, "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
        req = urllib.request.Request(self.url, body.encode(), {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        with urllib.request.urlopen(req, timeout=self.timeout) as r: reply = json.load(r)["choices"][0]["message"]["content"] or ""
        self.mem[k] = reply
        self.cache.parent.mkdir(exist_ok=True)
        with self.cache.open("a") as fh: fh.write(json.dumps({"k": k, "model": self.name, "reply": reply}) + "\n")
        return reply


class TextBrain(B2):
    """B2 with the network replaced by a text model. Default model: RuleModel (entrant T0)."""
    def __init__(self, model=None, every=1, shield=True):
        self.model = model or RuleModel()
        super().__init__(shield=shield, net=self.model)                 # B2's net slot is never used: choose() is replaced
        self.every, self.cycle, self.picks = every, 0, {}
        self.b2.update(prompts=0, prompt_chars=0, picks=0, bad_lines=0)

    def ask(self, sim, act, obs, conf, tick):
        self.cycle += 1; self.picks = {}
        if (self.cycle - 1) % self.every: return
        text = describe(self, sim, act, obs, conf)
        if not text: return
        self.picks, bad = parse(self.model(SYSTEM, text), {f.cs for f in act})
        self.b2["prompts"] += 1; self.b2["prompt_chars"] += len(text); self.b2["picks"] += len(self.picks); self.b2["bad_lines"] += bad

    def choose(self, f, own, nb): return self.picks.get(f.cs, "NONE")


class LMBrain(TextBrain):
    """TextBrain on a language model behind an OpenAI-compatible server, set up from the environment (see module doc)."""
    def __init__(self):
        url, model = os.environ.get("ATMSIM_LM_URL"), os.environ.get("ATMSIM_LM_MODEL")
        if not (url and model): raise SystemExit("set ATMSIM_LM_URL and ATMSIM_LM_MODEL (see atmsim/textbrain.py)")
        super().__init__(Chat(url, model, os.environ.get("ATMSIM_LM_KEY")), every=int(os.environ.get("ATMSIM_LM_EVERY", "5")))
