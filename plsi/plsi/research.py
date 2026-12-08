"""Autoresearch: a loop that runs without anyone asking. Each run it picks the topics the numbers raise, writes
down what the numbers say, pulls evidence from the library, lets a Proposer and a Skeptic argue over it, and files
a dated note. Topics accumulate as Markdown under data/research/<profile>/, one file per topic."""
import os, json
from datetime import date
from . import db, analyze, evidence, markers as mk

f = lambda v, d=2: "n/a" if v is None else f"{v:,.{d}f}"


def topics(s, limit=6):
    """What is worth looking into, most pressing first. Chosen by rule from the findings, not by the model."""
    out = []
    ck = s["clock"]
    if ck["points"]:
        p = ck["points"][-1]; out.append(("phenoage", "Biological age (PhenoAge)", f"latest {f(p['phenoage'], 1)} at age {f(p['age'], 1)}, gap {f(p['delta'], 1)} years", 2 if p["delta"] > 0 else 0.5))
    for b in s["blood"]:
        score = (2 if b["flag"] != "in range" else 0) + (2 if b["word"] in ("worsening", "moving away from mid-range") else 0)
        if score: out.append((b["key"], b["label"], f"latest {f(b['latest'])} {b['unit']} ({b['flag']}, {b['word']}) over {b['n']} draws", score))
    for b in s["body"]:
        if b.get("word") == "worsening": out.append((b["key"], b["label"], f"last 30 days {f(b['recent_mean'], 1)} {b['unit']} against {f(b['prior_mean'], 1)} before", 1.5))
    for t in (s.get("discoveries") or {}).get("confirmed", []):
        out.append((t["outcome"], analyze.METRICS.get(t["outcome"], (t["outcome"],))[0], f"linked in your data to the previous day's {t['driver']} (correlation {f(t['rho_test'])})", 1))
    seen = set(); uniq = []
    for t in sorted(out, key=lambda x: -x[3]):
        if t[0] not in seen: seen.add(t[0]); uniq.append(t)
    return uniq[:limit]


def run(c, prof, s=None, limit=5):
    s = s or analyze.summary(c, prof); folder = os.path.join(db.HOME, "research", prof["name"]); os.makedirs(folder, exist_ok=True)
    today = date.today().isoformat(); done = []
    for key, label, facts, _score in topics(s, limit):
        note = evidence.desk(key, label, facts)
        path = os.path.join(folder, f"{key}.md"); new = not os.path.exists(path)
        with open(path, "a") as fh:
            if new: fh.write(f"# {label}\n\nA running research file. Newest entry last. Numbers are computed from your data; passages are quoted from your library; "
                             f"the Proposer and Skeptic are the local model and may only discuss the passages.\n")
            fh.write(f"\n## {today}\n\n**Your numbers:** {facts}.\n\n")
            if note["passages"]:
                fh.write(f"**From your library** (search: `{note['query']}`):\n\n")
                for i, p in enumerate(note["passages"]):
                    fh.write(f"{i + 1}. *{p['source']}* ({p['notebook']}; {p['kind']} evidence)\n   > {p['text'][:420]}\n")
                if note["proposer"]: fh.write(f"\n**Proposer:** {note['proposer']}\n")
                if note["skeptic"]: fh.write(f"\n**Skeptic:** {note['skeptic']}\n")
                if not note["proposer"]: fh.write("\n*(No local model was running, so there is no Proposer or Skeptic for this entry.)*\n")
            else:
                fh.write("*Nothing relevant found in the library for this topic.*\n")
        done.append({"topic": key, "label": label, "facts": facts, "passages": len(note["passages"]), "argued": bool(note["proposer"]), "file": path})
    json.dump({"day": today, "topics": done}, open(os.path.join(folder, "_last_run.json"), "w"), indent=1)
    return done
