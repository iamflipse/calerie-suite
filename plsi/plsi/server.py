"""The app. Listens on 127.0.0.1 only; reach it over Tailscale. Health data stays on this machine."""
import os, json, time, shutil, threading
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Body
from fastapi.responses import FileResponse, JSONResponse
from . import db, analyze, brief, research, llm, markers as mk, demo
from .ingest import inbox, forkcast

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = FastAPI(title="PLSI")
_cache = {}; _lock = threading.Lock()


def _prof(c, name):
    p = db.profile(c, name, create=False)
    if not p: raise HTTPException(404, f"no profile named {name}")
    return p


def _summary(c, prof, fresh=False):
    key = prof["id"]
    if not prof["name"].startswith("Demo"):
        try: forkcast.ingest(c, key)
        except Exception: pass
    stamp = (c.execute("SELECT COALESCE(MAX(added),0) FROM labs WHERE profile=?", (key,)).fetchone()[0],
             c.execute("SELECT COUNT(*), COALESCE(ROUND(SUM(value),2),0) FROM daily WHERE profile=?", (key,)).fetchone()[:],
             c.execute("SELECT COUNT(*), COALESCE(MAX(registered),0) FROM experiments WHERE profile=?", (key,)).fetchone()[:],
             tuple(prof), c.execute("SELECT COUNT(*) FROM labs WHERE profile=? AND status='ok'", (key,)).fetchone()[0])
    with _lock:
        if not fresh and key in _cache and _cache[key][0] == stamp: return _cache[key][1]
    s = analyze.summary(c, prof)
    with _lock: _cache[key] = (stamp, s)
    return s


@app.get("/")
def index(): return FileResponse(os.path.join(ROOT, "web", "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/profiles")
def profiles():
    c = db.connect()
    return {"profiles": [dict(r) for r in c.execute("SELECT * FROM profiles ORDER BY name LIKE 'Demo%', name")], "model": {"running": llm.available(), "name": llm.MODEL},
            "markers": {k: {"label": v[0], "unit": v[1]} for k, v in mk.M.items()}, "metrics": {k: {"label": v[0], "unit": v[1]} for k, v in analyze.METRICS.items()}}


@app.post("/api/profile")
def save_profile(b: dict = Body(...)):
    name = (b.get("name") or "").strip()
    if not name: raise HTTPException(400, "a name is needed")
    c = db.connect(); p = db.profile(c, name, dob=b.get("dob") or None, sex=b.get("sex") or None,
                                     maintenance_kcal=float(b["maintenance_kcal"]) if b.get("maintenance_kcal") else None)
    return dict(p)


@app.get("/api/summary")
def summary(profile: str):
    c = db.connect(); return JSONResponse(json.loads(json.dumps(_summary(c, _prof(c, profile)), default=str)))


@app.post("/api/upload")
async def upload(profile: str = Form(...), day: str = Form(""), file: UploadFile = File(...)):
    c = db.connect(); prof = _prof(c, profile)
    box = os.path.join(db.HOME, "inbox", prof["name"]); done = os.path.join(db.HOME, "processed", prof["name"])
    os.makedirs(box, exist_ok=True); os.makedirs(done, exist_ok=True)
    name = os.path.basename(file.filename or "upload").replace("/", "_"); path = os.path.join(box, name)
    with open(path, "wb") as out: shutil.copyfileobj(file.file, out, 1 << 20)
    r = inbox.import_file(c, prof["id"], path, day=day or None)
    if r.get("rows") or r.get("skipped"): shutil.move(path, os.path.join(done, f"{int(time.time())}-{name}"))
    return json.loads(json.dumps(r, default=list))


@app.post("/api/forkcast")
def pull_forkcast(profile: str):
    c = db.connect(); return forkcast.ingest(c, _prof(c, profile)["id"])


@app.get("/api/data")
def data(profile: str):
    c = db.connect(); p = _prof(c, profile)
    return {"files": [dict(r) for r in c.execute("SELECT name, kind, rows, added FROM files WHERE profile=? ORDER BY added DESC", (p["id"],))],
            "review": [dict(r) for r in c.execute("SELECT id, day, marker, value, unit, raw_name, raw_value, raw_unit, source, note FROM labs WHERE profile=? AND status='review' ORDER BY day", (p["id"],))],
            "labs": [dict(r) for r in c.execute("SELECT id, day, marker, value, unit, raw_name, source FROM labs WHERE profile=? AND status='ok' ORDER BY day DESC, marker", (p["id"],))]}


@app.patch("/api/lab/{lab_id}")
def fix_lab(lab_id: int, b: dict = Body(...)):
    c = db.connect()
    r = c.execute("SELECT * FROM labs WHERE id=?", (lab_id,)).fetchone()
    if not r: raise HTTPException(404, "no such value")
    value = float(b.get("value", r["value"]))
    if not mk.plausible(r["marker"], value): raise HTTPException(400, f"{value:g} is outside the plausible range for {mk.M[r['marker']][0]}")
    c.execute("UPDATE labs SET value=?, status='ok', note='corrected by hand' WHERE id=?", (value, lab_id)); c.commit(); return {"ok": True}


@app.delete("/api/lab/{lab_id}")
def drop_lab(lab_id: int):
    c = db.connect(); c.execute("DELETE FROM labs WHERE id=?", (lab_id,)); c.commit(); return {"ok": True}


@app.post("/api/experiment")
def add_experiment(b: dict = Body(...)):
    c = db.connect(); p = _prof(c, b.get("profile", ""))
    for k in ("name", "metric", "direction", "start"):
        if not b.get(k): raise HTTPException(400, f"{k} is needed")
    if b["direction"] not in ("up", "down"): raise HTTPException(400, "direction is up or down")
    c.execute("INSERT INTO experiments(profile,name,hypothesis,metric,direction,start,end,baseline_days,registered) VALUES(?,?,?,?,?,?,?,?,?)",
              (p["id"], b["name"], b.get("hypothesis"), b["metric"], b["direction"], b["start"], b.get("end") or None, int(b.get("baseline_days") or 28), int(time.time())))
    c.commit(); return {"ok": True}


@app.delete("/api/experiment/{exp_id}")
def drop_experiment(exp_id: int):
    c = db.connect(); c.execute("DELETE FROM experiments WHERE id=?", (exp_id,)); c.commit(); return {"ok": True}


@app.get("/api/brief")
def get_brief(profile: str):
    c = db.connect(); p = _prof(c, profile); d = os.path.join(db.HOME, "briefs", p["name"])
    saved = sorted(os.listdir(d)) if os.path.isdir(d) else []
    if saved: return {"markdown": open(os.path.join(d, saved[-1])).read(), "saved": saved[-1][:-3], "history": [x[:-3] for x in saved]}
    return {"markdown": brief.build(c, p, _summary(c, p), use_model=False, save=False)["markdown"], "saved": None, "history": []}


@app.post("/api/brief")
def make_brief(profile: str, model: bool = True):
    c = db.connect(); p = _prof(c, profile); r = brief.build(c, p, _summary(c, p, fresh=True), use_model=model)
    return {"markdown": r["markdown"], "dropped": r["dropped"]}


@app.get("/api/research")
def get_research(profile: str):
    c = db.connect(); p = _prof(c, profile); d = os.path.join(db.HOME, "research", p["name"]); out = []
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n.endswith(".md"): out.append({"topic": n[:-3], "markdown": open(os.path.join(d, n)).read(), "updated": int(os.path.getmtime(os.path.join(d, n)))})
    last = os.path.join(d, "_last_run.json")
    return {"topics": sorted(out, key=lambda x: -x["updated"]), "last_run": json.load(open(last)) if os.path.exists(last) else None,
            "would_study": [{"topic": t[0], "label": t[1], "facts": t[2]} for t in research.topics(_summary(c, p))]}


@app.post("/api/research/run")
def run_research(profile: str):
    c = db.connect(); p = _prof(c, profile); return {"done": research.run(c, p, _summary(c, p))}


@app.post("/api/ask")
def ask(b: dict = Body(...)):
    c = db.connect(); p = _prof(c, b.get("profile", "")); q = (b.get("question") or "").strip()
    if not q: raise HTTPException(400, "ask a question")
    if not llm.available(): return {"answer": None, "why": "No local model is running, so questions cannot be answered. The Overview and Brief need no model."}
    s = _summary(c, p); facts = "\n".join(f"[{t}] {l}" for t, ls in brief.findings(s) for l in ls)
    for bl in s["blood"]: facts += f"\n[{bl['label']} history, {bl['unit']}] " + ", ".join(f"{d}: {v:g}" for d, v in bl["series"])
    for bd in s["body"]: facts += f"\n[{bd['label']} monthly averages, {bd['unit']}] " + ", ".join(f"{d[:7]}: {v:.1f}" for d, v in bd["weekly"][::4][-18:])
    a = llm.chat("You answer questions about one person's own health data. Use ONLY the facts given. If the facts do not answer the question, say so. "
                 "Do not diagnose, and do not tell them to start or stop any drug or supplement. Keep inconclusive results inconclusive. At most 160 words, plain sentences.",
                 f"Facts:\n{facts}\n\nQuestion: {q}", max_tokens=380)
    if not a: return {"answer": None, "why": "The local model did not answer in time."}
    bad = llm.check_numbers(a, facts + " " + q)
    return {"answer": a, "unverified_numbers": bad[:8]}


@app.post("/api/demo")
def load_demo(): return demo.load()


@app.delete("/api/demo")
def drop_demo(): return {"removed": demo.remove(db.connect())}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PLSI_PORT", "8097")), log_level="warning")
