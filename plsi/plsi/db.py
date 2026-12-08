"""The vault: one local SQLite file. Nothing in it ever leaves this machine."""
import os, sqlite3, json, time

HOME = os.environ.get("PLSI_HOME", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles(
  id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, dob TEXT, sex TEXT, maintenance_kcal REAL, notes TEXT);
CREATE TABLE IF NOT EXISTS labs(
  id INTEGER PRIMARY KEY, profile INTEGER NOT NULL, day TEXT NOT NULL, marker TEXT NOT NULL,
  value REAL NOT NULL, unit TEXT, raw_name TEXT, raw_value TEXT, raw_unit TEXT,
  source TEXT, status TEXT DEFAULT 'ok', note TEXT, added INTEGER,
  UNIQUE(profile, day, marker, source));
CREATE INDEX IF NOT EXISTS labs_pm ON labs(profile, marker, day);
CREATE TABLE IF NOT EXISTS daily(
  profile INTEGER NOT NULL, day TEXT NOT NULL, metric TEXT NOT NULL, value REAL NOT NULL, source TEXT NOT NULL,
  PRIMARY KEY(profile, day, metric, source));
CREATE INDEX IF NOT EXISTS daily_pm ON daily(profile, metric, day);
CREATE TABLE IF NOT EXISTS experiments(
  id INTEGER PRIMARY KEY, profile INTEGER NOT NULL, name TEXT NOT NULL, hypothesis TEXT,
  metric TEXT NOT NULL, direction TEXT NOT NULL, start TEXT NOT NULL, end TEXT, baseline_days INTEGER DEFAULT 28,
  registered INTEGER, result TEXT, analyzed INTEGER);
CREATE TABLE IF NOT EXISTS forecasts(
  id INTEGER PRIMARY KEY, profile INTEGER NOT NULL, target TEXT NOT NULL, made TEXT NOT NULL, for_day TEXT NOT NULL,
  predicted REAL, lo REAL, hi REAL, basis TEXT, actual REAL, actual_day TEXT, inside INTEGER,
  UNIQUE(profile, target, made));
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY, profile INTEGER, name TEXT, kind TEXT, sha TEXT, rows INTEGER, added INTEGER, log TEXT,
  UNIQUE(profile, sha));
"""


def connect(path=None):
    path = path or os.path.join(HOME, "vault.sqlite")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    made = c.execute("SELECT sql FROM sqlite_master WHERE name='files'").fetchone()[0]
    if "sha TEXT UNIQUE" in made:          # older vaults refused a file one profile had already imported for another
        c.executescript("ALTER TABLE files RENAME TO files_old;" + SCHEMA +
                        "INSERT INTO files(id,profile,name,kind,sha,rows,added,log) SELECT id,profile,name,kind,sha,rows,added,log FROM files_old; DROP TABLE files_old;")
    return c


def profile(c, name="Me", create=True, **fields):
    r = c.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
    if not r and create:
        c.execute("INSERT INTO profiles(name) VALUES(?)", (name,)); c.commit()
        r = c.execute("SELECT * FROM profiles WHERE name=?", (name,)).fetchone()
    if r and fields:
        ok = {k: v for k, v in fields.items() if k in ("dob", "sex", "maintenance_kcal", "notes") and v is not None}
        if ok:
            c.execute(f"UPDATE profiles SET {', '.join(k + '=?' for k in ok)} WHERE id=?", (*ok.values(), r["id"])); c.commit()
            r = c.execute("SELECT * FROM profiles WHERE id=?", (r["id"],)).fetchone()
    return r


def put_lab(c, pid, day, marker, value, unit, source, raw_name=None, raw_value=None, raw_unit=None, status="ok", note=None):
    c.execute("""INSERT INTO labs(profile,day,marker,value,unit,raw_name,raw_value,raw_unit,source,status,note,added)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(profile,day,marker,source) DO UPDATE SET value=excluded.value, unit=excluded.unit,
                 raw_name=excluded.raw_name, raw_value=excluded.raw_value, raw_unit=excluded.raw_unit,
                 status=excluded.status, note=excluded.note""",
              (pid, day, marker, value, unit, raw_name, raw_value, raw_unit, source, status, note, int(time.time())))


def put_daily(c, pid, rows, source):
    """rows: iterable of (day, metric, value)."""
    c.executemany("INSERT OR REPLACE INTO daily(profile,day,metric,value,source) VALUES(?,?,?,?,?)",
                  [(pid, d, m, float(v), source) for d, m, v in rows if v is not None])


# When two sources report the same metric for the same day, the first one listed here wins.
SOURCE_ORDER = ["apple", "oura", "whoop", "garmin", "fitbit", "csv", "forkcast", "manual"]


def series(c, pid, metric, start=None, end=None):
    """One value per day for a metric: the preferred source's value."""
    q = "SELECT day, value, source FROM daily WHERE profile=? AND metric=?"
    a = [pid, metric]
    if start: q += " AND day>=?"; a.append(start)
    if end: q += " AND day<=?"; a.append(end)
    best = {}
    rank = lambda s: next((i for i, p in enumerate(SOURCE_ORDER) if s.startswith(p)), 99)
    for r in c.execute(q + " ORDER BY day", a):
        if r["day"] not in best or rank(r["source"]) < rank(best[r["day"]][1]):
            best[r["day"]] = (r["value"], r["source"])
    return [(d, v[0]) for d, v in sorted(best.items())]


def lab_series(c, pid, marker):
    """One value per draw day (status ok), newest source last wins."""
    out = {}
    for r in c.execute("SELECT day, value FROM labs WHERE profile=? AND marker=? AND status='ok' ORDER BY day, added", (pid, marker)):
        out[r["day"]] = r["value"]
    return sorted(out.items())
