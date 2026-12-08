"""Drop files in data/inbox/<profile>/ (or upload them in the app): each is recognised, imported and moved to
data/processed/. The same file is never imported twice."""
import os, hashlib, shutil, time, json
from .. import db
from . import labs, apple, wearable_csv


def kind_of(path):
    low = path.lower()
    if low.endswith(".zip") or low.endswith(".xml"): return "apple"
    if low.endswith(".pdf"): return "lab_pdf"
    if low.endswith((".csv", ".tsv", ".txt")):
        head = open(path, errors="ignore").read(4000).lower()
        first = head.splitlines()[0] if head.splitlines() else ""
        lab_words = sum(w in head for w in ("glucose", "albumin", "creatinine", "cholesterol", "hemoglobin", "wbc", "crp", "a1c", "tsh", "ldl"))
        wear_words = sum(w in first for w in ("steps", "sleep", "hrv", "heart rate", "readiness", "strain", "recovery", "calories"))
        return "lab_csv" if lab_words >= 2 and lab_words >= wear_words else "wearable_csv" if wear_words else "lab_csv"
    return "unknown"


def import_file(c, pid, path, day=None, kind=None):
    if os.path.getsize(path) < 50_000_000:
        with open(path, "rb") as fh: sha = hashlib.sha256(fh.read()).hexdigest()
    else:                                   # a multi-gigabyte Apple export: name and size identify it well enough
        sha = hashlib.sha256((os.path.basename(path) + str(os.path.getsize(path))).encode()).hexdigest()
    name = os.path.basename(path)
    if c.execute("SELECT 1 FROM files WHERE sha=? AND profile=?", (sha, pid)).fetchone():
        return {"file": name, "skipped": "already imported"}
    kind = kind or kind_of(path); src = f"{kind}:{name}"
    if kind == "apple": r = apple.ingest(c, pid, path)
    elif kind == "lab_pdf": r = labs.from_pdf(c, pid, path, src, day)
    elif kind == "lab_csv": r = labs.from_csv(c, pid, open(path, errors="ignore").read(), src)
    elif kind == "wearable_csv":
        text = open(path, errors="ignore").read(); r = wearable_csv.ingest(c, pid, text, wearable_csv.guess_source(text))
    else: r = {"rows": 0, "error": "file type not recognised (use .pdf, .csv, export.zip or export.xml)"}
    r["file"], r["kind"] = name, kind
    if r.get("rows"):
        c.execute("INSERT OR IGNORE INTO files(profile,name,kind,sha,rows,added,log) VALUES(?,?,?,?,?,?,?)",
                  (pid, name, kind, sha, r["rows"], int(time.time()), json.dumps(r, default=list))); c.commit()
    return r


def sweep(c, prof):
    """Import everything waiting in this profile's inbox."""
    box = os.path.join(db.HOME, "inbox", prof["name"]); done = os.path.join(db.HOME, "processed", prof["name"])
    os.makedirs(box, exist_ok=True); os.makedirs(done, exist_ok=True); out = []
    for name in sorted(os.listdir(box)):
        p = os.path.join(box, name)
        if not os.path.isfile(p) or name.startswith("."): continue
        r = import_file(c, prof["id"], p); out.append(r)
        if r.get("rows") or r.get("skipped"):
            shutil.move(p, os.path.join(done, f"{int(time.time())}-{name}"))
    return out
