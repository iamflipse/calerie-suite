"""The brief: what changed, in plain words. The findings section is written by code from the numbers. An optional
closing note comes from the local model, is labelled as such, and is dropped if it contains a number that is not
in the findings."""
import os, json
from datetime import date
from . import db, llm, analyze, markers as mk

f = lambda v, d=1: "n/a" if v is None else f"{v:,.{d}f}"


def findings(s):
    """-> list of (section, [lines]). Every line is a statement the numbers support."""
    out = []; ck = s["clock"]; cov = s["coverage"]
    lines = [f"{cov['draws']} blood draws ({cov['first_draw']} to {cov['last_draw']}), {cov['markers']} markers."] if cov["draws"] else ["No blood work yet."]
    if cov["daily_metrics"]: lines.append(f"{cov['daily_metrics']} daily measures from trackers ({cov['daily_from']} to {cov['daily_to']}).")
    lines += s["checks"]; out.append(("Data", lines))

    lines = []
    if ck["points"]:
        p = ck["points"][-1]; word = "younger" if p["delta"] < 0 else "older"
        lines.append(f"Latest biological age (PhenoAge, {p['day']}): {f(p['phenoage'])} at a calendar age of {f(p['age'])}: {f(abs(p['delta']))} years {word} than the calendar.")
        if len(ck["points"]) > 1:
            q = ck["points"][-2]; d = p["delta"] - q["delta"]
            lines.append(f"Since the previous draw ({q['day']}) the gap moved {f(abs(d))} years {'in the younger direction' if d < 0 else 'in the older direction'}.")
        tr = ck.get("trend") or {}
        if tr.get("enough"):
            if tr["lo"] <= 0 <= tr["hi"]: lines.append(f"Across all {tr['n']} draws the gap has no clear straight-line trend ({f(tr['slope'], 2)} years per year, 95% interval {f(tr['lo'], 2)} to {f(tr['hi'], 2)}).")
            else: lines.append(f"Across all {tr['n']} draws the gap is moving {f(abs(tr['slope']), 2)} years per year {'younger' if tr['slope'] < 0 else 'older'} (95% interval {f(tr['lo'], 2)} to {f(tr['hi'], 2)}).")
        top = [x for x in ck.get("sensitivity", []) if x["years"] < -0.3][:3]
        if top: lines.append("The markers this estimate is most sensitive to right now: " + "; ".join(f"{mk.M[x['marker']][0]} ({x['change']} would move it {f(x['years'])} years)" for x in top) + ". This is arithmetic on the formula, not a prediction of what changing them would do to health.")
        lines.append("PhenoAge is a population estimate built from nine routine markers. One draw can swing a year or two from a cold or a hard workout; the trend over several draws means more than any single number.")
    elif ck["missing"]:
        lines.append("Biological age not computed. Missing: " + ", ".join(mk.M[m][0] if m in mk.M else m for m in ck["missing"]) + ".")
    if lines: out.append(("Biological age", lines))

    lines = []
    for b in s["blood"]:
        if b["flag"] != "in range": lines.append(f"{b['label']}: {f(b['latest'], 2)} {b['unit']} on {b['latest_day']} is {b['flag']} against a typical range of {b['ref'][0]:g} to {b['ref'][1]:g}.")
    for b in s["blood"]:
        if b["word"] in ("improving", "worsening", "moving away from mid-range"):
            t = b["trend"]; lines.append(f"{b['label']} is {b['word']}: {f(t['first'], 2)} to {f(t['last'], 2)} {b['unit']} over {t['n']} draws ({f(t['slope'], 2)} per year, 95% interval {f(t['lo'], 2)} to {f(t['hi'], 2)}).")
    steady = [b["label"] for b in s["blood"] if b["word"] == "steady" and b["flag"] == "in range"]
    if steady: lines.append(f"In range with no clear trend: {', '.join(steady)}.")
    few = [b["label"] for b in s["blood"] if b["word"] == "too few draws"]
    if few: lines.append(f"Fewer than three draws, so no trend yet: {', '.join(few)}.")
    if lines: out.append(("Blood markers", lines))

    lines = []
    for b in s["body"]:
        if b.get("stale"): continue
        if b.get("word") in ("improving", "worsening", "changed"):
            c = b["change"]; lines.append(f"{b['label']} {b['word']}: last 30 days average {f(b['recent_mean'], b['decimals'])} {b['unit']}, against {f(b['prior_mean'], b['decimals'])} over the 90 days before (change {f(c['difference'], max(1, b['decimals']))}, 95% interval {f(c['lo'], max(1, b['decimals']))} to {f(c['hi'], max(1, b['decimals']))}).")
    same = [f"{b['label']} {f(b['recent_mean'], b['decimals'])} {b['unit']}" for b in s["body"] if b.get("word") == "steady"]
    if same: lines.append("No clear change in the last 30 days: " + "; ".join(same) + ".")
    for o in s["daily_order"]:
        if o["measured"] and o["pct"] is not None: lines.append(f"{o['step']} ({o['rule']}): met on {o['hit']} of the last {o['days']} days.")
    cal = s["calories"]
    if cal:
        if cal.get("pct_below") is not None:
            lines.append(f"Calories: averaging {f(cal['intake_30d'], 0)} a day against a maintenance of {f(cal['maintenance'], 0)}, which is {f(abs(cal['pct_below']), 0)}% {'below' if cal['pct_below'] >= 0 else 'above'}. In the CALERIE trial people averaged about 12% below.")
        else: lines.append(f"Calories: averaging {f(cal['intake_30d'], 0)} a day. Set maintenance calories in the profile to compare with the CALERIE trial's 12%.")
        if cal.get("caveat"): lines.append("Note: " + cal["caveat"] + ".")
    if lines: out.append(("Body and habits", lines))

    lines = []
    for e in s["experiments"]:
        r = e["result"]
        if r["verdict"] in ("not enough data",): lines.append(f"{e['name']}: {r['verdict']} ({r['why']}).")
        else: lines.append(f"{e['name']} ({e['label']}, hoped to go {e['direction']}): {r['verdict']}. Baseline {f(r['baseline_mean'], 1)}, during {f(r['intervention_mean'], 1)}, change {f(r['difference'], 2)} (95% interval {f(r['lo'], 2)} to {f(r['hi'], 2)}). One person, no blinding: a result here is a lead, not proof.")
    if lines: out.append(("Experiments", lines))

    d = s.get("discoveries")
    if d and d["tested"]:
        lines = [f"Checked {d['tested']} possible 'yesterday's habit, today's reading' links. {len(d['confirmed'])} held up in both halves of the data."]
        for t in d["confirmed"]:
            a, b = analyze.METRICS.get(t["driver"], (t["driver"],))[0], analyze.METRICS.get(t["outcome"], (t["outcome"],))[0]
            lines.append(f"More {a.lower()} one day goes with {'higher' if t['rho_test'] > 0 else 'lower'} {b.lower()} the next (correlation {f(t['rho_train'], 2)} in the first part of the data, {f(t['rho_test'], 2)} in the held-back part). A link in your own data is not proof of cause.")
        out.append(("Patterns", lines))

    fc = s["forecasts"]; lines = []
    if fc["scored"]:
        lines.append(f"Track record: before each past draw PLSI projected the next value from the earlier ones. {sum(r['inside'] for r in fc['scored'])} of {len(fc['scored'])} actual values landed inside the projected range ({fc['hit_rate']}%; a well-calibrated range would catch about 95%).")
    for r in fc["open"][:6]:
        name = "Biological-age gap" if r["target"] == "phenoage_delta" else mk.M[r["target"]][0]
        lines.append(f"Next draw, if nothing changes: {name} about {f(r['predicted'], 2)} (range {f(r['lo'], 2)} to {f(r['hi'], 2)}) around {r['for_day']}.")
    if lines: out.append(("Projections", lines))
    return out


def render(s, sections, note=None):
    md = [f"# PLSI brief: {s['profile']['name']}", f"*{date.today().isoformat()}. Computed on this machine from your own data. Not medical advice.*", ""]
    for title, lines in sections:
        md.append(f"## {title}"); md += [f"- {l}" for l in lines]; md.append("")
    if note:
        md += ["## In plain words", "*Written by the local model from the findings above. Every number in it was checked against them.*", "", note, ""]
    return "\n".join(md)


def build(c, prof, s=None, use_model=True, save=True):
    s = s or analyze.summary(c, prof); sections = findings(s); note = None; dropped = None
    facts = "\n".join(f"[{t}] {l}" for t, ls in sections for l in ls)
    if use_model and llm.available() and (s["coverage"]["draws"] or s["coverage"]["daily_metrics"]):
        note = llm.chat("You are a careful health analyst writing for the person whose data this is. In at most 150 words, say the three things most "
                        "worth their attention and what looks fine. Use ONLY the findings given. Do not add numbers, causes, diagnoses or advice to "
                        "take any drug or supplement. Where the findings call something inconclusive or a lead, keep that wording. Plain sentences, no lists.",
                        facts, max_tokens=320)
        if note:
            bad = llm.check_numbers(note, facts)
            if bad: dropped, note = f"The model's note was dropped because it contained numbers not in the findings: {bad[:5]}", None
    md = render(s, sections, note)
    if save:
        d = os.path.join(db.HOME, "briefs", prof["name"]); os.makedirs(d, exist_ok=True)
        open(os.path.join(d, f"{date.today().isoformat()}.md"), "w").write(md)
    return {"markdown": md, "sections": sections, "note": note, "dropped": dropped}
