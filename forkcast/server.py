#!/usr/bin/env python3
"""Forkcast: a private, single-user calorie tracker. Everything stays on this machine.

Run:  python3 server.py   (binds 127.0.0.1 only; reach it through `tailscale serve`)
"""
import base64
import contextvars
import csv
import io
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import uuid
import zipfile
from collections import deque
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import uvicorn
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

import healthpush
import micros
import nutrition
import profiles
import usda
import vision

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("CAL_DATA") or os.path.join(ROOT, "data")   # CAL_DATA: a throwaway folder for tests
STATIC = os.path.join(ROOT, "static")
ARCHIVE = os.path.join(DATA, "removed")    # removed profiles are moved here, not destroyed
HOST = os.environ.get("CAL_HOST", "127.0.0.1")
PORT = int(os.environ.get("CAL_PORT", "8096"))
os.makedirs(DATA, exist_ok=True)
profiles.init(DATA)
NUTS = nutrition.NUTS
COOKIE = "fc_token"

# ---------------------------------------------------------------- whose request is this
# Every person has their own folder and their own database (see profiles.py). The profile a request
# belongs to is set once, by the gate below, from the device's token; everything that touches data
# goes through me(), db(), photos_dir() and body_dir(), so it can only reach that one profile.
CUR = contextvars.ContextVar("profile", default=None)


def me():
    p = CUR.get()
    if p is None:
        raise HTTPException(401, "Choose who is using Forkcast")
    return p


@contextmanager
def as_profile(pid):
    """Run a block against another profile's data. Used only by the family features, each of which
    checks first what that person has agreed to share (see shared_flags)."""
    token = CUR.set(pid)
    try:
        yield
    finally:
        CUR.reset(token)


def photos_dir():
    return os.path.join(profiles.folder(me()), "photos")      # meal and label photos


def body_dir():
    return os.path.join(profiles.folder(me()), "body")        # progress photos

_cfg = {}
if os.path.exists(os.path.join(DATA, "config.json")):
    with open(os.path.join(DATA, "config.json")) as _f:
        _cfg = json.load(_f)
AI = vision.get_adapter(_cfg)


class AIQueue:
    """The vision model takes one job at a time (the GPU is shared with other work). Requests wait
    here in the order they arrived, and each can ask how many are ahead of it."""

    def __init__(self):
        self.cv = threading.Condition()
        self.waiting = deque()
        self.running = None

    def run(self, ticket, fn):
        with self.cv:
            self.waiting.append(ticket)
            while self.waiting[0] != ticket or self.running is not None:
                self.cv.wait()
            self.waiting.popleft()
            self.running = ticket
        try:
            return fn()
        finally:
            with self.cv:
                self.running = None
                self.cv.notify_all()

    def ahead(self, ticket):
        """How many jobs are in front of this one: 0 = it is running now, None = not known here."""
        with self.cv:
            if self.running == ticket:
                return 0
            if ticket in self.waiting:
                return list(self.waiting).index(ticket) + (1 if self.running is not None else 0)
            return None

    def idle(self):
        with self.cv:
            return self.running is None and not self.waiting


AIQ = AIQueue()

# ---------------------------------------------------------------- database
_local = threading.local()
_ready, _ready_lock = set(), threading.Lock()


def db():
    """The signed-in profile's own database."""
    pid = me()
    conns = _local.__dict__.setdefault("conns", {})
    c = conns.get(pid)
    if c is None:
        for sub in ("photos", "body"):
            os.makedirs(os.path.join(profiles.folder(pid), sub), exist_ok=True)
        c = sqlite3.connect(os.path.join(profiles.folder(pid), "cal.db"), timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        conns[pid] = c
        with _ready_lock:
            if pid not in _ready:
                init_db(c)
                _ready.add(pid)
    return c


def init_db(c):
    c.executescript("""
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS meals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, ts INTEGER NOT NULL,
            name TEXT, source TEXT, photo TEXT, servings REAL DEFAULT 1, items TEXT,
            kcal REAL, protein REAL, carbs REAL, fat REAL, health INTEGER, saved INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS meals_day ON meals(day);
        CREATE TABLE IF NOT EXISTS weights(day TEXT PRIMARY KEY, kg REAL NOT NULL, ts INTEGER);
        CREATE TABLE IF NOT EXISTS water(day TEXT PRIMARY KEY, ml INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS exercises(
            id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, ts INTEGER NOT NULL, name TEXT, kind TEXT,
            intensity TEXT, minutes REAL, met REAL, kcal REAL NOT NULL, source TEXT);
        CREATE INDEX IF NOT EXISTS exercises_day ON exercises(day);
        CREATE TABLE IF NOT EXISTS steps(day TEXT PRIMARY KEY, steps INTEGER NOT NULL, active_kcal REAL, source TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS custom_foods(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, brand TEXT, serving_label TEXT, grams REAL,
            kcal REAL, protein REAL, carbs REAL, fat REAL, fiber REAL, sugar REAL, sodium REAL,
            source TEXT, photo TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS body_photos(
            id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, photo TEXT NOT NULL, note TEXT, ts INTEGER);
        -- supplements: amounts per daily dose; "daily" ones count every day from start_day unless unticked
        CREATE TABLE IF NOT EXISTS supplements(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, brand TEXT, serving_label TEXT, micro TEXT,
            other TEXT, daily INTEGER DEFAULT 1, start_day TEXT, photo TEXT, ts INTEGER);
        CREATE TABLE IF NOT EXISTS supplement_log(day TEXT NOT NULL, supp_id INTEGER NOT NULL, taken INTEGER NOT NULL,
            PRIMARY KEY(day, supp_id));
    """)
    c.executescript("""
        -- reactions family members leave on a meal or a day
        CREATE TABLE IF NOT EXISTS cheers(
            id INTEGER PRIMARY KEY AUTOINCREMENT, from_pid INTEGER NOT NULL, from_name TEXT, kind TEXT NOT NULL,
            meal_id INTEGER, day TEXT NOT NULL, emoji TEXT, note TEXT, ts INTEGER, seen INTEGER DEFAULT 0);
    """)
    if "shared_by" not in {r["name"] for r in c.execute("PRAGMA table_info(meals)")}:
        c.execute("ALTER TABLE meals ADD COLUMN shared_by TEXT")      # profile name when logged as a family meal
    if "micro" not in {r["name"] for r in c.execute("PRAGMA table_info(custom_foods)")}:
        c.execute("ALTER TABLE custom_foods ADD COLUMN micro TEXT")     # vitamins and minerals per serving, JSON
    have = {r["name"] for r in c.execute("PRAGMA table_info(meals)")}
    for col in ("fiber", "sugar", "sodium"):       # added after the first version
        if col not in have:
            c.execute(f"ALTER TABLE meals ADD COLUMN {col} REAL DEFAULT 0")
    c.commit()


DEFAULT_PROFILE = {
    "onboarded": False, "name": "", "sex": "male", "age": 35, "height_cm": 175, "weight_kg": 80,
    "activity": "light", "goal": "lose", "target_weight_kg": 75, "pace_kg_week": 0.5,
    "units": {"weight": "lb", "height": "ft"}, "theme": "system",
    "targets": {"kcal": 2000, "protein": 150, "carbs": 200, "fat": 65, "fiber": 28, "sugar": 50, "sodium": 2300},
    "diet": "balanced",                         # how the calories are shared out: see DIETS in nutrition.py
    "custom_targets": False, "water_goal_ml": 2000, "steps_goal": 10000,
    "add_burned": False,                        # exercise and step calories raise the day's budget
    "rollover": False, "rollover_cap": 200,     # carry yesterday's unused calories forward, up to the cap
    "reminders": {
        "meals": [{"id": "breakfast", "label": "Breakfast", "time": "08:00", "on": False},
                  {"id": "lunch", "label": "Lunch", "time": "12:30", "on": False},
                  {"id": "dinner", "label": "Dinner", "time": "18:30", "on": False}],
        "water": {"on": False, "every_h": 2, "from": "09:00", "to": "20:00"},
        "weigh": {"on": False, "time": "07:30", "days": [1]},   # 0 = Sunday; empty list = every day
        "supps": {"on": False, "time": "08:00"},
    },
    # vitamin and mineral targets: worked out from age and sex unless custom_micro is set
    "micro_targets": {}, "custom_micro": False,
    # what the rest of the family may see. Meals, vitamins and weight stay private until switched on.
    "share": {"meals": False, "calories": True, "activity": True, "streak": True, "micros": False, "weight": False},
    "allow_family_meals": True,     # others may log a shared dinner onto this profile
    "notify_cheers": False,         # phone notification when someone cheers
}
SHARE_KEYS = tuple(DEFAULT_PROFILE["share"])


def micro_targets(p):
    base = micros.targets(p.get("sex"), p.get("age"), p["targets"]["kcal"])
    base["satfat"] = round(p["targets"]["kcal"] * nutrition.satfat_share(p.get("diet")) / 9)    # 10% of calories; 8% on Mediterranean
    t = p.get("micro_targets")
    if not p.get("custom_micro") or not isinstance(t, dict):
        return base
    return {k: nutrition._num(t.get(k), base[k], 0, 1e6) for k in micros.KEYS}


def _diet_fields(p):
    """What follows from the diet style. Worked out fresh every time, never trusted from what was stored."""
    d = nutrition.DIETS[p["diet"]]
    p["diet_label"], p["net_carbs"] = d["label"], p["diet"] == "keto"
    p["carbs_limit"] = bool(d.get("carbs_limit"))             # carbs are a ceiling to stay under (carnivore)
    p["track_only"] = list(nutrition.track_only(p["diet"]))   # shown as amounts: no goal, no limit, no warning


def get_profile():
    r = db().execute("SELECT v FROM kv WHERE k='profile'").fetchone()
    p = json.loads(json.dumps(DEFAULT_PROFILE))
    if r:
        saved = json.loads(r["v"])
        for k, v in saved.items():
            if isinstance(v, dict) and isinstance(p.get(k), dict):
                p[k].update(v)
            else:
                p[k] = v
    p["diet"] = nutrition.diet_key(p.get("diet"))
    _diet_fields(p)
    p["micro_targets"] = micro_targets(p)
    who = profiles.get(me())
    if who:
        p.update(id=who["id"], name=who["name"], color=who["color"], has_pin=who["has_pin"], initial=who["initial"])
    return p


def save_profile(p):
    db().execute("INSERT INTO kv(k,v) VALUES('profile',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                 (json.dumps(p),))
    db().commit()


def valid_day(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "bad date")


def shift(day, n):
    return (datetime.strptime(day, "%Y-%m-%d") + timedelta(days=n)).strftime("%Y-%m-%d")


def meal_row(r):
    d = dict(r)
    d["items"] = json.loads(d["items"] or "[]")
    d["saved"] = bool(d["saved"])
    for k in ("fiber", "sugar", "sodium"):
        d[k] = d.get(k) or 0
    return d


# ---------------------------------------------------------------- app
app = FastAPI(title="Forkcast", docs_url=None, redoc_url=None, openapi_url=None)


# reachable without a signed-in device. The health push carries its own per-profile token instead.
_OPEN = {"/api/profiles", "/api/profiles/select", "/api/health/push"}


@app.middleware("http")
async def gate(request, call_next):
    """Work out which profile this device is signed in as, and refuse data requests from one that is not."""
    path = request.url.path
    pid = profiles.resolve(request.cookies.get(COOKIE))
    if pid is None and path.startswith(("/api/", "/photos/", "/body/", "/family/")) and path not in _OPEN:
        return JSONResponse({"detail": "Choose who is using Forkcast"}, status_code=401, headers={"Cache-Control": "no-store"})
    token = CUR.set(pid)
    try:
        resp = await call_next(request)
    finally:
        CUR.reset(token)
    p = path
    if p.startswith("/api/") or p in ("/", "/sw.js", "/manifest.webmanifest") or p.endswith((".js", ".css", ".html")):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/api/profile")
def api_profile():
    return get_profile()


@app.put("/api/profile")
def api_profile_put(body: dict = Body(...)):
    p = get_profile()
    for k in ("name", "sex", "age", "height_cm", "weight_kg", "activity", "goal", "target_weight_kg",
              "pace_kg_week", "theme", "custom_targets", "onboarded", "water_goal_ml", "steps_goal",
              "add_burned", "rollover", "rollover_cap"):
        if k in body:
            p[k] = body[k]
    for k in ("allow_family_meals", "notify_cheers"):
        if k in body:
            p[k] = bool(body[k])
    if "diet" in body:
        p["diet"] = nutrition.diet_key(body["diet"])
        _diet_fields(p)
    if isinstance(body.get("share"), dict):
        p["share"] = {k: bool(body["share"].get(k, p["share"].get(k))) for k in SHARE_KEYS}
    for k in ("units", "targets", "reminders"):
        if isinstance(body.get(k), dict):
            p[k].update(body[k])
    if isinstance(body.get("micro_targets"), dict):     # typed in by hand: keep them until he resets
        p["micro_targets"] = {k: nutrition._num(body["micro_targets"].get(k), p["micro_targets"][k], 0, 1e6) for k in micros.KEYS}
        p["custom_micro"] = True
    if body.get("reset_micro"):
        p["custom_micro"] = False
    p["rollover_cap"] = int(nutrition._num(p.get("rollover_cap"), 200, 0, 2000))
    p["steps_goal"] = int(nutrition._num(p.get("steps_goal"), 10000, 500, 100000))
    for k in NUTS:
        p["targets"][k] = int(nutrition._num(p["targets"].get(k), 0, 0, 20000))
    if body.get("recalculate") or not p.get("custom_targets"):
        plan = nutrition.compute_plan(p)
        if body.get("recalculate") or "targets" not in body:
            p["targets"] = {k: plan[k] for k in NUTS}
            p["custom_targets"] = False
        else:   # targets were sent but not marked custom (onboarding): fill in the ones that were left out
            for k in NUTS:
                if k not in body["targets"]:
                    p["targets"][k] = plan[k]
    p["micro_targets"] = micro_targets(p)
    save_profile(p)
    # keep the weight log in step with onboarding / profile edits
    if "weight_kg" in body and body.get("log_weight_day"):
        day = valid_day(body["log_weight_day"])
        db().execute("INSERT INTO weights(day,kg,ts) VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET kg=excluded.kg",
                     (day, float(p["weight_kg"]), int(time.time() * 1000)))
        db().commit()
    return p


@app.post("/api/plan")
def api_plan(body: dict = Body(...)):
    """Preview targets for a set of answers without saving."""
    return nutrition.compute_plan(body)


@app.post("/api/plan/styles")
def api_plan_styles(body: dict = Body(default={})):
    """Every diet style worked out for the same answers (the signed-in person's own when none are sent),
    so the picker can show the grams before anything is saved."""
    p = get_profile()
    who = {k: body.get(k, p.get(k)) for k in ("sex", "age", "height_cm", "weight_kg", "activity", "goal", "target_weight_kg", "pace_kg_week")}
    return {"current": p["diet"], "custom_targets": bool(p.get("custom_targets")), "targets": p["targets"], "styles": nutrition.diet_styles(who)}


def day_totals(day):
    r = db().execute("SELECT COALESCE(SUM(kcal),0) kcal, COALESCE(SUM(protein),0) protein, "
                     "COALESCE(SUM(carbs),0) carbs, COALESCE(SUM(fat),0) fat, COALESCE(SUM(fiber),0) fiber, "
                     "COALESCE(SUM(sugar),0) sugar, COALESCE(SUM(sodium),0) sodium, COUNT(*) meals "
                     "FROM meals WHERE day=?", (day,)).fetchone()
    t = {k: round(r[k], 0 if k in ("kcal", "sodium") else 1) for k in NUTS}
    t["meals"] = r["meals"]
    return t


def day_steps(day, p):
    r = db().execute("SELECT steps, active_kcal, source FROM steps WHERE day=?", (day,)).fetchone()
    steps = r["steps"] if r else 0
    sync = _kv("health_sync")       # when a phone last sent steps by itself, and how
    return {"steps": steps, "kcal": nutrition.steps_kcal(steps, p["height_cm"], p["weight_kg"]),
            "active_kcal": round(r["active_kcal"]) if r and r["active_kcal"] else None,
            "source": r["source"] if r else None, "goal": p.get("steps_goal", 10000),
            "synced": sync, "stale": bool(sync and time.time() * 1000 - sync["ts"] > 24 * 3600 * 1000)}


def _kv(key, value=None):
    """Small per-profile notes kept next to the profile settings."""
    if value is None:
        r = db().execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return json.loads(r["v"]) if r else None
    db().execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, json.dumps(value)))
    db().commit()


def carbs_counted(totals, p):
    """The carbs that count against the target: all of them, or net carbs (minus fibre) on keto."""
    c = totals.get("carbs") or 0
    return max(0.0, c - (totals.get("fiber") or 0)) if p.get("net_carbs") else c


def carbs_text(totals, p):
    """Carbs as a ceiling (carnivore), in words for the home-screen widget: "6g of 20 max" or "5g over".
    Empty for every other style, where the widget works out "left" by itself."""
    if not p.get("carbs_limit"):
        return ""
    v, t = int(round(carbs_counted(totals, p))), int(p["targets"]["carbs"])
    return f"{v - t}g over" if v > t else f"{v}g of {t} max"


def day_budget(day, p, steps=None):
    """How many calories the day allows: the target, plus burned calories and rollover if switched on."""
    base = p["targets"]["kcal"]
    ex = db().execute("SELECT COALESCE(SUM(kcal),0) k FROM exercises WHERE day=?", (day,)).fetchone()["k"]
    st = (steps or day_steps(day, p))["kcal"]
    roll = 0
    if p.get("rollover"):
        y = day_totals(shift(day, -1))
        if y["meals"]:   # an unlogged day gives nothing to carry over
            roll = int(max(0, min(p.get("rollover_cap", 200), base - y["kcal"])))
    added = int(round(ex + st)) if p.get("add_burned") else 0
    return {"base": base, "exercise": int(round(ex)), "steps_kcal": st, "burned": int(round(ex + st)),
            "added_burned": added, "rollover": roll, "total": base + added + roll}


@app.get("/api/day")
def api_day(date: str):
    day = valid_day(date)
    p = get_profile()
    meals = [meal_row(r) for r in db().execute("SELECT * FROM meals WHERE day=? ORDER BY ts DESC, id DESC", (day,))]
    w = db().execute("SELECT ml FROM water WHERE day=?", (day,)).fetchone()
    wt = db().execute("SELECT kg FROM weights WHERE day=?", (day,)).fetchone()
    steps = day_steps(day, p)
    return {"day": day, "meals": meals, "totals": day_totals(day), "water_ml": w["ml"] if w else 0,
            "weight_kg": wt["kg"] if wt else None, "streak": streak(day),
            "exercises": [dict(r) for r in db().execute("SELECT * FROM exercises WHERE day=? ORDER BY ts DESC, id DESC", (day,))],
            "steps": steps, "budget": day_budget(day, p, steps), "micro": _micro_summary(day, p),
            "cheers": cheers_on(day), "cheers_unseen": db().execute("SELECT count(*) c FROM cheers WHERE seen=0").fetchone()["c"]}


def _micro_summary(day, p):
    """How the 15 key nutrients stand today, for the home screen: counts of ok / low / over / unknown."""
    out = {"ok": 0, "low": 0, "over": 0, "unknown": 0}
    for n in day_micros(day, p["micro_targets"], track=p["track_only"])["nutrients"]:
        if n["status"] in out:          # a track-only nutrient is neither on track nor over
            out[n["status"]] += 1
    return out


@app.get("/api/range")
def api_range(start: str, end: str):
    a, b = valid_day(start), valid_day(end)
    out = {}
    for r in db().execute("SELECT day, SUM(kcal) kcal, SUM(protein) protein, SUM(carbs) carbs, SUM(fat) fat, "
                          "COUNT(*) meals FROM meals WHERE day BETWEEN ? AND ? GROUP BY day", (a, b)):
        out[r["day"]] = {"kcal": round(r["kcal"]), "protein": round(r["protein"], 1),
                         "carbs": round(r["carbs"], 1), "fat": round(r["fat"], 1), "meals": r["meals"]}
    return {"days": out}


def streak(today):
    days = {r["day"] for r in db().execute("SELECT DISTINCT day FROM meals")}
    if not days:
        return {"current": 0, "best": 0, "logged_days": 0}
    d = datetime.strptime(today, "%Y-%m-%d").date()
    if d.isoformat() not in days:   # today not logged yet does not break the streak
        d -= timedelta(days=1)
    cur = 0
    while d.isoformat() in days:
        cur += 1
        d -= timedelta(days=1)
    best = run = 0
    prev = None
    for s in sorted(days):
        x = datetime.strptime(s, "%Y-%m-%d").date()
        run = run + 1 if prev and (x - prev).days == 1 else 1
        best = max(best, run)
        prev = x
    return {"current": cur, "best": max(best, cur), "logged_days": len(days)}


@app.get("/api/widget")
def api_widget(date: str):
    """Everything the Android home-screen widget shows, in one small answer."""
    day = valid_day(date)
    p = get_profile()
    t, b, tg = day_totals(day), day_budget(day, p), p["targets"]
    return {"day": day, "kcal_left": int(b["total"] - t["kcal"]), "eaten": int(t["kcal"]), "budget": b["total"],
            "protein_left": int(round(tg["protein"] - t["protein"])), "carbs_left": int(round(tg["carbs"] - carbs_counted(t, p))),
            "carbs_text": carbs_text(t, p),
            "fat_left": int(round(tg["fat"] - t["fat"])), "steps": day_steps(day, p)["steps"],
            "streak": streak(day)["current"], "onboarded": bool(p.get("onboarded")), "profile": me(),
            # for the phone: cheers it has not shown yet (only when he asked for notifications)
            "notify": [{"id": c["id"], "text": cheer_text(c)} for c in cheer_rows("seen=0 ORDER BY id DESC LIMIT 5")]
            if p.get("notify_cheers") else []}


# ---------------------------------------------------------------- meals
def _save_meal(body, meal_id=None, shared_by=None):
    items = [nutrition.clean_item(i) for i in (body.get("items") or []) if isinstance(i, dict)][:40]
    if not items:
        raise HTTPException(400, "a meal needs at least one item")
    servings = nutrition._num(body.get("servings"), 1, 0.05, 50)
    t = nutrition.totals(items, servings)
    day = valid_day(body.get("day"))
    ts = int(nutrition._num(body.get("ts"), time.time() * 1000, 0, 4e12))
    name = (str(body.get("name") or "").strip() or ", ".join(i["name"] for i in items[:3]))[:80]
    photo = body.get("photo")
    if photo and not re.fullmatch(r"[0-9a-f]{32}\.jpg", str(photo)):
        photo = None
    health = int(nutrition._num(body.get("health"), 0, 0, 10)) or None
    vals = (day, ts, name, str(body.get("source") or "manual")[:12], photo, servings, json.dumps(items),
            t["kcal"], t["protein"], t["carbs"], t["fat"], t["fiber"], t["sugar"], t["sodium"],
            health, 1 if body.get("saved") else 0)
    c = db()
    if meal_id is None:
        cur = c.execute("INSERT INTO meals(day,ts,name,source,photo,servings,items,kcal,protein,carbs,fat,fiber,sugar,"
                        "sodium,health,saved,shared_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals + (shared_by,))
        meal_id = cur.lastrowid
    else:
        n = c.execute("UPDATE meals SET day=?,ts=?,name=?,source=?,photo=?,servings=?,items=?,kcal=?,protein=?,"
                      "carbs=?,fat=?,fiber=?,sugar=?,sodium=?,health=?,saved=? WHERE id=?", vals + (meal_id,)).rowcount
        if not n:
            raise HTTPException(404, "no such meal")
    c.commit()
    return meal_row(c.execute("SELECT * FROM meals WHERE id=?", (meal_id,)).fetchone())


@app.post("/api/meals")
def api_meal_add(body: dict = Body(...)):
    return _save_meal(body)


@app.put("/api/meals/{meal_id}")
def api_meal_put(meal_id: int, body: dict = Body(...)):
    return _save_meal(body, meal_id)


def _photo_in_use(photo):
    return (db().execute("SELECT 1 FROM meals WHERE photo=?", (photo,)).fetchone()
            or db().execute("SELECT 1 FROM custom_foods WHERE photo=?", (photo,)).fetchone()
            or db().execute("SELECT 1 FROM supplements WHERE photo=?", (photo,)).fetchone())


def _drop_photo(photo):
    if photo and not _photo_in_use(photo):
        for f in (photo, photo.replace(".jpg", "_t.jpg")):
            try:
                os.remove(os.path.join(photos_dir(), f))
            except OSError:
                pass


@app.delete("/api/meals/{meal_id}")
def api_meal_del(meal_id: int):
    r = db().execute("SELECT photo FROM meals WHERE id=?", (meal_id,)).fetchone()
    db().execute("DELETE FROM meals WHERE id=?", (meal_id,))
    db().commit()
    if r:
        _drop_photo(r["photo"])
    return {"ok": True}


@app.post("/api/meals/{meal_id}/relog")
def api_meal_relog(meal_id: int, body: dict = Body(...)):
    """One-tap "log it again": copy a past meal onto a day."""
    r = db().execute("SELECT * FROM meals WHERE id=?", (meal_id,)).fetchone()
    if not r:
        raise HTTPException(404, "no such meal")
    m = meal_row(r)
    return _save_meal({"day": body.get("day"), "ts": body.get("ts"), "name": m["name"], "source": m["source"],
                       "photo": m["photo"], "servings": m["servings"], "items": m["items"], "health": m["health"]})


@app.get("/api/saved")
def api_saved():
    return {"meals": [meal_row(r) for r in db().execute("SELECT * FROM meals WHERE saved=1 ORDER BY ts DESC LIMIT 60")]}


@app.get("/api/recent")
def api_recent():
    """Distinct recent meals, for quick re-logging."""
    seen, out = set(), []
    for r in db().execute("SELECT * FROM meals ORDER BY ts DESC LIMIT 200"):
        k = (r["name"] or "").lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(meal_row(r))
        if len(out) >= 20:
            break
    return {"meals": out}


# ---------------------------------------------------------------- AI
def _read_image(data_url):
    m = re.match(r"data:image/[a-zA-Z0-9.+-]+;base64,(.+)", data_url or "", re.S)
    if not m:
        raise HTTPException(400, "send the photo as a data: URL")
    try:
        raw = base64.b64decode(m.group(1))
        if len(raw) > 25 * 1024 * 1024:
            raise ValueError("too big")
        return ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:
        raise HTTPException(400, "could not read that image")


def _store_photo(data_url, folder=None, side=1280):
    folder = folder or photos_dir()
    im = _read_image(data_url)
    im.thumbnail((side, side))
    name = uuid.uuid4().hex + ".jpg"
    im.save(os.path.join(folder, name), "JPEG", quality=85)
    t = im.copy()
    t.thumbnail((360, 360))
    t.save(os.path.join(folder, name.replace(".jpg", "_t.jpg")), "JPEG", quality=80)
    return name


def _model_jpeg(name, side=1024):
    """What the model sees: 1024 px is enough to tell foods apart and keeps it quick."""
    im = Image.open(os.path.join(photos_dir(), name))
    im.thumbnail((side, side))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def _with_model(fn, ticket=None):
    """Run one model job in its turn; turn model trouble into a clear message for the phone.
    ticket: an id the phone made up, so it can ask /api/ai/queue how long the line is."""
    ticket = str(ticket or uuid.uuid4().hex)[:40]
    ctx = contextvars.copy_context()      # the job reads the caller's profile whichever thread it runs on

    def job():
        try:
            return ctx.run(fn)
        except vision.AIError as e:
            raise HTTPException(502, f"The food model is not answering: {e}")
        except ValueError as e:
            raise HTTPException(502, f"The model gave an answer I could not use: {e}")
    return AIQ.run(ticket, job)


@app.get("/api/ai/queue")
def api_ai_queue(ticket: str = ""):
    """ahead: jobs in front of this ticket (0 = being worked on now, null = not in the line)."""
    return {"ahead": AIQ.ahead(ticket[:40])}


def _analyze(fn, ticket=None):
    t = time.time()
    res = _with_model(lambda: nutrition.normalize_analysis(fn(), AI.choose), ticket)
    res["model"] = AI.model
    res["ms"] = int((time.time() - t) * 1000)
    return res


def _stored(photo):
    if not re.fullmatch(r"[0-9a-f]{32}\.jpg", str(photo)) or not os.path.exists(os.path.join(photos_dir(), photo)):
        raise HTTPException(404, "photo not found")
    return photo


@app.post("/api/analyze/photo")
def api_analyze_photo(body: dict = Body(...)):
    """body: {image: data URL} for a new photo, or {photo: stored name, hint: "..."} to re-check one."""
    photo = _stored(body["photo"]) if body.get("photo") else _store_photo(body.get("image"))
    hint = str(body.get("hint") or "").strip() or None
    res = _analyze(lambda: AI.analyze_photo(_model_jpeg(photo), hint), body.get("ticket"))
    res["photo"] = photo
    if not res["items"]:
        res["empty"] = True
    return res


@app.post("/api/analyze/text")
def api_analyze_text(body: dict = Body(...)):
    text = str(body.get("text") or "").strip()
    if len(text) < 2:
        raise HTTPException(400, "describe what you ate")
    res = _analyze(lambda: AI.analyze_text(text), body.get("ticket"))
    if not res["items"]:
        res["empty"] = True
    return res


@app.post("/api/analyze/label")
def api_analyze_label(body: dict = Body(...)):
    """Read a Nutrition Facts label. Returns per-serving values for the phone to show and edit."""
    photo = _stored(body["photo"]) if body.get("photo") else _store_photo(body.get("image"), side=1600)
    t = time.time()
    raw = _with_model(lambda: AI.analyze_label(_model_jpeg(photo, 1400)), body.get("ticket"))   # small print needs more pixels
    if isinstance(raw, dict) and raw.get("is_nutrition_label") is False:
        raise HTTPException(422, "I could not find a nutrition label in that photo.")
    try:
        res = nutrition.normalize_label(raw)
    except ValueError as e:
        raise HTTPException(422, f"I could not read that label ({e}). Try again closer and straight on.")
    res.update(photo=photo, model=AI.model, ms=int((time.time() - t) * 1000))
    return res


@app.post("/api/analyze/supplement")
def api_analyze_supplement(body: dict = Body(...)):
    """Read a Supplement Facts panel into amounts per serving, for the phone to show and edit."""
    photo = _stored(body["photo"]) if body.get("photo") else _store_photo(body.get("image"), side=1600)
    t = time.time()
    raw = _with_model(lambda: AI.analyze_supplement(_model_jpeg(photo, 1400)), body.get("ticket"))
    if isinstance(raw, dict) and raw.get("is_supplement_label") is False:
        raise HTTPException(422, "I could not find a Supplement Facts panel in that photo.")
    try:
        res = nutrition.normalize_supplement(raw)
    except ValueError as e:
        raise HTTPException(422, f"I could not read that panel ({e}). Try again closer and straight on.")
    res.update(photo=photo, model=AI.model, ms=int((time.time() - t) * 1000))
    return res


@app.post("/api/ai/warm")
def api_warm():
    """Called when the camera opens, so the model is in memory by the time the photo arrives."""
    def go():
        if AIQ.idle():                 # never make someone's photo wait behind a warm-up
            try:
                AIQ.run("warm-" + uuid.uuid4().hex, AI.warm)
            except Exception:
                pass
    threading.Thread(target=go, daemon=True).start()
    return {"ok": True}


@app.get("/api/ai/status")
def api_ai_status():
    s = AI.status()
    s["usda"] = usda.stats()
    return s


# ---------------------------------------------------------------- food lookup
def custom_row(r):
    d = dict(r)
    d["custom"] = True
    d["micro"] = json.loads(d["micro"]) if d.get("micro") else None
    return d


@app.get("/api/foods")
def api_foods(q: str = "", limit: int = 20):
    """Search for manual entry and for changing a match: my own foods, USDA generic, USDA branded."""
    q = q.strip()[:80]
    if not q:
        return {"q": q, "custom": [], "foods": [], "branded": []}
    like = "%" + q.lower().replace("%", "") + "%"
    custom = [custom_row(r) for r in db().execute(
        "SELECT * FROM custom_foods WHERE lower(name) LIKE ? OR lower(COALESCE(brand,'')) LIKE ? ORDER BY ts DESC LIMIT 8",
        (like, like))]
    return {"q": q, "custom": custom, "foods": usda.search(q, max(1, min(limit, 40))),
            "branded": usda.branded_search(q, 15)}


@app.get("/api/foods/{fdc_id}")
def api_food(fdc_id: int):
    f = usda.get_any(fdc_id)
    if not f:
        raise HTTPException(404, "not in the USDA tables")
    return f


@app.get("/api/custom-foods")
def api_custom_list():
    return {"foods": [custom_row(r) for r in db().execute("SELECT * FROM custom_foods ORDER BY ts DESC LIMIT 200")]}


@app.post("/api/custom-foods")
def api_custom_add(body: dict = Body(...)):
    """A reusable food with per-serving numbers (from a label scan or typed in). Same name + brand replaces."""
    name = str(body.get("name") or "").strip()[:60]
    if not name:
        raise HTTPException(400, "give it a name")
    brand = str(body.get("brand") or "").strip()[:40]
    n = lambda k, hi: nutrition._num(body.get(k), 0, 0, hi)
    photo = body.get("photo") if re.fullmatch(r"[0-9a-f]{32}\.jpg", str(body.get("photo") or "")) else None
    vals = (name, brand, str(body.get("serving_label") or "").strip()[:40], n("grams", 5000), round(n("kcal", 10000)),
            round(n("protein", 1000), 1), round(n("carbs", 1000), 1), round(n("fat", 1000), 1),
            nutrition._opt(body.get("fiber"), 500), nutrition._opt(body.get("sugar"), 1000),
            nutrition._opt(body.get("sodium"), 100000, 0), str(body.get("source") or "manual")[:12], photo,
            int(time.time() * 1000), json.dumps(micros.clean(body.get("micro"))) if micros.clean(body.get("micro")) else None)
    c = db()
    old = c.execute("SELECT id FROM custom_foods WHERE lower(name)=? AND lower(COALESCE(brand,''))=?",
                    (name.lower(), brand.lower())).fetchone()
    if old:
        c.execute("UPDATE custom_foods SET name=?,brand=?,serving_label=?,grams=?,kcal=?,protein=?,carbs=?,fat=?,"
                  "fiber=?,sugar=?,sodium=?,source=?,photo=?,ts=?,micro=? WHERE id=?", vals + (old["id"],))
        fid = old["id"]
    else:
        fid = c.execute("INSERT INTO custom_foods(name,brand,serving_label,grams,kcal,protein,carbs,fat,fiber,sugar,"
                        "sodium,source,photo,ts,micro) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals).lastrowid
    c.commit()
    return custom_row(c.execute("SELECT * FROM custom_foods WHERE id=?", (fid,)).fetchone())


@app.delete("/api/custom-foods/{food_id}")
def api_custom_del(food_id: int):
    r = db().execute("SELECT photo FROM custom_foods WHERE id=?", (food_id,)).fetchone()
    db().execute("DELETE FROM custom_foods WHERE id=?", (food_id,))
    db().commit()
    if r:
        _drop_photo(r["photo"])
    return {"ok": True}


@app.get("/api/barcode/{code}")
def api_barcode(code: str):
    """Packaged food by barcode: Open Food Facts first (free, no key), then the local USDA branded table."""
    if not re.fullmatch(r"\d{6,14}", code):
        raise HTTPException(400, "a barcode is 6 to 14 digits")
    url = ("https://world.openfoodfacts.org/api/v2/product/" + code +
           ".json?fields=product_name,brands,nutriments,serving_size,serving_quantity,quantity,image_small_url")
    problem = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "private-food-log/1.0"})
        with urllib.request.urlopen(req, timeout=12) as r:
            d = json.loads(r.read())
    except Exception:
        d, problem = {}, "Open Food Facts is not answering"
    p = d.get("product")
    n = (p or {}).get("nutriments") or {}

    def g(k):
        return nutrition._num(n.get(k + "_100g"), 0, 0, 1000)
    kcal = g("energy-kcal") or (g("energy") / 4.184 if n.get("energy_100g") else 0)
    if p and (kcal or g("proteins") or g("carbohydrates") or g("fat")):
        sq = nutrition._num(p.get("serving_quantity"), 0, 0, 2000)
        if not sq:  # "15 g", "1 bar (40 g)"
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*(g|ml)\b", str(p.get("serving_size") or ""), re.I)
            if m:
                sq = nutrition._num(m.group(1).replace(",", "."), 0, 0, 2000)
        name = " ".join(x for x in [(p.get("brands") or "").split(",")[0].strip(), (p.get("product_name") or "").strip()] if x)
        sodium = g("sodium") * 1000 if n.get("sodium_100g") is not None else (g("salt") * 400 if n.get("salt_100g") is not None else None)
        off = {"vit_a": "vitamin-a", "vit_c": "vitamin-c", "vit_d": "vitamin-d", "vit_e": "vitamin-e", "vit_k": "vitamin-k",
               "b12": "vitamin-b12", "folate": "folates", "iron": "iron", "calcium": "calcium", "magnesium": "magnesium",
               "potassium": "potassium", "zinc": "zinc", "omega3": "omega-3-fat", "satfat": "saturated-fat", "chol": "cholesterol"}
        per = {"µg": 1e6, "mg": 1e3, "g": 1}
        micro = {k: (None if n.get(o + "_100g") is None else round(nutrition._num(n.get(o + "_100g"), 0, 0, 100) * per[micros.INFO[k]["unit"]], 3))
                 for k, o in off.items()}
        return {"code": code, "name": name[:60] or "Packaged food", "dataset": "Open Food Facts",
                "kcal": round(kcal, 1), "protein": round(g("proteins"), 1),
                "carbs": round(g("carbohydrates"), 1), "fat": round(g("fat"), 1),
                "fiber": round(g("fiber"), 1) if n.get("fiber_100g") is not None else None,
                "sugar": round(g("sugars"), 1) if n.get("sugars_100g") is not None else None,
                "sodium": None if sodium is None else round(sodium), "micro": micros.clean(micro),
                "serving": p.get("serving_size") or "", "grams": sq or 100, "has_nutrition": True,
                # sold by volume: Open Food Facts then gives the numbers per 100 ml, so 1 ml counts as 1 g
                "liquid": bool(re.search(r"\d\s*(ml|cl|l|fl\.? ?oz)\b", f"{p.get('serving_size') or ''} {p.get('quantity') or ''}", re.I))}
    b = usda.branded_by_gtin(code)
    if b:
        return {"code": code, "name": (b["brand"] + " " + b["description"]).strip()[:60], "dataset": "USDA Branded",
                "kcal": b["kcal"], "protein": b["protein"], "carbs": b["carbs"], "fat": b["fat"],
                "fiber": b["fiber"], "sugar": b["sugar"], "sodium": b["sodium"], "micro": micros.clean(b.get("micro")),
                "serving": b.get("serving_text") or "", "grams": b.get("serving_g") or 100, "has_nutrition": True,
                "liquid": bool(b.get("liquid"))}
    if problem:
        raise HTTPException(502, problem + ", and the barcode is not in the USDA branded table either")
    raise HTTPException(404, "That barcode is not in Open Food Facts or the USDA branded table")


# ---------------------------------------------------------------- exercise and steps
@app.get("/api/exercise/types")
def api_exercise_types():
    return {"types": [{"key": k, "label": label, "mets": list(mets)} for k, label, mets in nutrition.EXERCISE],
            "intensity": list(nutrition.INTENSITY)}


@app.post("/api/exercise")
def api_exercise_add(body: dict = Body(...)):
    """Quick type + intensity + minutes (kcal = MET x body weight x hours), or a typed-in kcal figure."""
    day = valid_day(body.get("day"))
    p = get_profile()
    kind = str(body.get("kind") or "other")
    intensity = str(body.get("intensity") or "moderate")
    minutes = nutrition._num(body.get("minutes"), 0, 0, 1440)
    manual = body.get("kcal") not in (None, "")
    if manual:
        kcal, met = int(nutrition._num(body.get("kcal"), 0, 0, 10000)), None
    else:
        if minutes <= 0:
            raise HTTPException(400, "how many minutes?")
        kcal, met = nutrition.exercise_kcal(kind, intensity, minutes, p["weight_kg"])
    if kcal <= 0:
        raise HTTPException(400, "that burns nothing")
    name = str(body.get("name") or "").strip()[:40] or dict((k, l) for k, l, _ in nutrition.EXERCISE).get(kind, "Exercise")
    ts = int(nutrition._num(body.get("ts"), time.time() * 1000, 0, 4e12))
    cur = db().execute("INSERT INTO exercises(day,ts,name,kind,intensity,minutes,met,kcal,source) VALUES(?,?,?,?,?,?,?,?,?)",
                       (day, ts, name, kind, None if manual and not minutes else intensity, minutes or None, met, kcal,
                        str(body.get("source") or ("manual" if manual else "quick"))[:12]))
    db().commit()
    return dict(db().execute("SELECT * FROM exercises WHERE id=?", (cur.lastrowid,)).fetchone())


@app.delete("/api/exercise/{ex_id}")
def api_exercise_del(ex_id: int):
    db().execute("DELETE FROM exercises WHERE id=?", (ex_id,))
    db().commit()
    return {"ok": True}


@app.post("/api/exercise/parse")
def api_exercise_parse(body: dict = Body(...)):
    """"ran 5k then lifted for 20 minutes" -> activities with minutes, intensity and kcal. Nothing is saved."""
    text = str(body.get("text") or "").strip()
    if len(text) < 2:
        raise HTTPException(400, "describe what you did")
    w = get_profile()["weight_kg"]
    acts = _with_model(lambda: nutrition.normalize_exercises(AI.analyze_exercise(text), w), body.get("ticket"))
    if not acts:
        raise HTTPException(422, "I could not find an activity in that.")
    return {"activities": acts, "model": AI.model}


@app.post("/api/steps")
def api_steps(body: dict = Body(...)):
    """body: {day, steps, active_kcal?, source} or {days: [...]} from the phone's step reader."""
    rows = body.get("days") if isinstance(body.get("days"), list) else [body]
    c = db()
    n = 0
    for r in rows[:60]:
        if not isinstance(r, dict) or r.get("steps") in (None, ""):
            continue
        day = valid_day(r.get("day"))
        ak = r.get("active_kcal")
        c.execute("INSERT INTO steps(day,steps,active_kcal,source,ts) VALUES(?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
                  "steps=excluded.steps, active_kcal=excluded.active_kcal, source=excluded.source, ts=excluded.ts",
                  (day, int(nutrition._num(r.get("steps"), 0, 0, 200000)),
                   None if ak in (None, "") else nutrition._num(ak, 0, 0, 20000),
                   str(r.get("source") or body.get("source") or "manual")[:20], int(time.time() * 1000)))
        n += 1
    c.commit()
    src = str(body.get("source") or "")
    if n and src in ("healthconnect", "sensor"):
        _kv("health_sync", {"ts": int(time.time() * 1000), "source": src})
    return {"ok": True, "days": n}


# ---------------------------------------------------------------- Apple Health, pushed by an iPhone Shortcut
@app.get("/api/health")
def api_health():
    """My health-sync token (for the personal URL in Settings) and when something last arrived."""
    return {"token": profiles.health_token(me()), "last": _kv("health_sync")}


@app.post("/api/health/token")
def api_health_token_new():
    """Create the token, or replace it: the old URL stops working straight away."""
    return {"token": profiles.new_health_token(me())}


@app.delete("/api/health/token")
def api_health_token_del():
    profiles.revoke_health_token(me())
    return {"ok": True}


@app.post("/api/health/push")
async def api_health_push(request: Request):
    """Steps, active energy and (optionally) weight for the last few days, sent by the Shortcut.

    The token in the URL names the one profile this lands in. Pushing the same days again changes
    nothing: each day keeps the highest figure seen, so repeats never double count."""
    token = request.query_params.get("token") or request.headers.get("x-health-token") or ""
    pid = profiles.resolve_health(token)
    if pid is None:
        return JSONResponse({"ok": False, "message": "This link is not valid any more. Open Forkcast > Settings > Connect Apple Health for the current one."}, status_code=401)
    raw = await request.body()
    fields = healthpush.parse_body(request.headers.get("content-type", ""), raw[:200_000], dict(request.query_params))
    today = date.today().isoformat()
    got = healthpush.extract(fields, today)
    with as_profile(pid):
        c = db()
        lo, hi = shift(today, -31), shift(today, 1)
        saved = []
        for day in sorted(got["days"]):
            v = got["days"][day]
            if not (lo <= day <= hi):
                continue
            steps = int(nutrition._num(v.get("steps"), 0, 0, 200000))
            active = v.get("active")
            old = c.execute("SELECT steps, active_kcal FROM steps WHERE day=?", (day,)).fetchone()
            steps = max(steps, old["steps"] if old else 0)                      # the highest seen wins
            if active is not None or (old and old["active_kcal"] is not None):
                active = max(nutrition._num(active, 0, 0, 20000), (old["active_kcal"] or 0) if old else 0)
            c.execute("INSERT INTO steps(day,steps,active_kcal,source,ts) VALUES(?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
                      "steps=excluded.steps, active_kcal=excluded.active_kcal, source=excluded.source, ts=excluded.ts",
                      (day, steps, active, "apple_health", int(time.time() * 1000)))
            saved.append({"day": day, "steps": steps, "active_kcal": None if active is None else round(active)})
        c.commit()
        weight = None
        if got["weight"]:
            wd, kg = got["weight"]
            if lo <= wd <= hi and not c.execute("SELECT 1 FROM weights WHERE day=?", (wd,)).fetchone():   # a typed weigh-in wins
                api_weight({"day": wd, "kg": kg})
                weight = {"day": wd, "kg": kg}
        if not saved and not weight:
            return JSONResponse({"ok": False, "message": "No steps found in what was sent. Check the 'steps' and 'dates' fields in the shortcut.",
                                 "received": sorted(fields)[:12], "notes": got["notes"]}, status_code=400)
        _kv("health_sync", {"ts": int(time.time() * 1000), "source": "apple_health"})
        name = profiles.get(pid)["name"]
    t = next((x for x in saved if x["day"] == today), None)
    return {"ok": True, "saved": saved, "weight": weight, "notes": got["notes"],
            "message": f"Saved {len(saved)} day{'s' if len(saved) != 1 else ''} for {name}." + (f" Today: {t['steps']:,} steps." if t else "")}


# ---------------------------------------------------------------- supplements
def supp_row(r, day=None):
    d = dict(r)
    d["micro"] = json.loads(d["micro"]) if d.get("micro") else {}
    d["other"] = json.loads(d["other"]) if d.get("other") else []
    d["daily"] = bool(d["daily"])
    if day:
        log = db().execute("SELECT taken FROM supplement_log WHERE day=? AND supp_id=?", (day, d["id"])).fetchone()
        started = not d.get("start_day") or d["start_day"] <= day
        # a daily supplement counts every day from its start unless unticked; an occasional one only when ticked
        d["taken"] = bool(log["taken"]) if log else bool(d["daily"] and started)
    return d


def supplements(day=None):
    return [supp_row(r, day) for r in db().execute("SELECT * FROM supplements ORDER BY id")]


@app.get("/api/supplements")
def api_supps(date: str = ""):
    return {"supplements": supplements(valid_day(date) if date else None)}


def _save_supp(body, sid=None):
    name = str(body.get("name") or "").strip()[:60]
    if not name:
        raise HTTPException(400, "give it a name")
    micro = micros.clean(body.get("micro")) or {}
    other = [{"name": str(o.get("name"))[:50], "amount": nutrition._num(o.get("amount"), 0, 0, 1e7), "unit": str(o.get("unit") or "")[:8]}
             for o in (body.get("other") or []) if isinstance(o, dict) and o.get("name")][:60]
    photo = body.get("photo") if re.fullmatch(r"[0-9a-f]{32}\.jpg", str(body.get("photo") or "")) else None
    vals = (name, str(body.get("brand") or "").strip()[:40], str(body.get("serving_label") or "").strip()[:40],
            json.dumps({k: v for k, v in micro.items() if v is not None}), json.dumps(other),
            0 if body.get("daily") is False else 1)
    c = db()
    if sid is None:
        sid = c.execute("INSERT INTO supplements(name,brand,serving_label,micro,other,daily,start_day,photo,ts) VALUES(?,?,?,?,?,?,?,?,?)",
                        vals + (valid_day(body.get("start_day")) if body.get("start_day") else date.today().isoformat(),
                                photo, int(time.time() * 1000))).lastrowid
    elif not c.execute("UPDATE supplements SET name=?,brand=?,serving_label=?,micro=?,other=?,daily=? WHERE id=?", vals + (sid,)).rowcount:
        raise HTTPException(404, "no such supplement")
    c.commit()
    return supp_row(c.execute("SELECT * FROM supplements WHERE id=?", (sid,)).fetchone())


@app.post("/api/supplements")
def api_supp_add(body: dict = Body(...)):
    return _save_supp(body)


@app.put("/api/supplements/{sid}")
def api_supp_put(sid: int, body: dict = Body(...)):
    return _save_supp(body, sid)


@app.delete("/api/supplements/{sid}")
def api_supp_del(sid: int):
    r = db().execute("SELECT photo FROM supplements WHERE id=?", (sid,)).fetchone()
    db().execute("DELETE FROM supplements WHERE id=?", (sid,))
    db().execute("DELETE FROM supplement_log WHERE supp_id=?", (sid,))
    db().commit()
    if r:
        _drop_photo(r["photo"])
    return {"ok": True}


@app.post("/api/supplements/{sid}/taken")
def api_supp_taken(sid: int, body: dict = Body(...)):
    """Tick or untick a supplement for one day."""
    day = valid_day(body.get("day"))
    db().execute("INSERT INTO supplement_log(day,supp_id,taken) VALUES(?,?,?) ON CONFLICT(day,supp_id) DO UPDATE SET taken=excluded.taken",
                 (day, sid, 1 if body.get("taken") else 0))
    db().commit()
    return {"ok": True}


# ---------------------------------------------------------------- vitamins and minerals
def day_items(day):
    """Every food eaten on a day as (item, how many times it counts, its kcal)."""
    out = []
    for r in db().execute("SELECT items, servings FROM meals WHERE day=?", (day,)):
        for it in json.loads(r["items"] or "[]"):
            f = (it.get("qty") or 1) * (r["servings"] or 1)
            out.append((it, f, (it.get("kcal") or 0) * f))
    return out


def day_micros(day, targets, items=None, track=()):
    """Food and supplement totals for the key nutrients on one day, with how much of the day's food had data.

    `track` lists nutrients the person's diet style only tracks (saturated fat on keto): they keep their amount
    but have no target, no percentage, and the status "tracked" instead of ok / over.

    "known" / "of" count foods; "cover" is the share of the day's calories that came from foods with a value,
    which is the fairer test of whether a low total is real or just missing data."""
    items = day_items(day) if items is None else items
    kcal_all = sum(k for _, _, k in items) or 0
    supps = [s for s in supplements(day) if s["taken"]]
    rows = []
    for key in micros.KEYS:
        info, target = micros.INFO[key], targets[key]
        food, known, kcal_known = 0.0, 0, 0.0
        for it, f, k in items:
            v = (it.get("micro") or {}).get(key)
            if v is None:
                continue
            food += v * f
            known += 1
            kcal_known += k
        supp = sum(s["micro"].get(key) or 0 for s in supps)
        total = food + supp
        have = known > 0 or supp > 0
        pct = total / target if target else 0
        if not have:
            status = "unknown"
        elif info["kind"] == "limit":
            status = "over" if total > target else "ok"
        else:
            status = "ok" if pct >= 0.7 else "low"
        if key in track:
            rows.append({**info, "kind": "track", "target": None, "food": round(food, 3) if known else None, "supp": round(supp, 3),
                         "total": round(total, 3) if have else None, "pct": None, "known": known, "of": len(items),
                         "cover": round(kcal_known / kcal_all, 2) if kcal_all else 0, "status": "tracked" if have else "unknown"})
            continue
        rows.append({**info, "target": target, "food": round(food, 3) if known else None, "supp": round(supp, 3),
                     "total": round(total, 3) if have else None, "pct": round(pct, 3) if have else None,
                     "known": known, "of": len(items), "cover": round(kcal_known / kcal_all, 2) if kcal_all else 0,
                     "status": status})
    return {"day": day, "foods": len(items), "kcal": round(kcal_all), "nutrients": rows}


@app.get("/api/nutrients")
def api_nutrients(date: str):
    day = valid_day(date)
    p = get_profile()
    out = day_micros(day, p["micro_targets"], track=p["track_only"])
    out["track_note"], out["watch_note"] = nutrition.track_note(p["diet"]), nutrition.watch_note(p["diet"])
    out["supplements"] = supplements(day)
    out["custom_targets"] = bool(p.get("custom_micro"))
    return out


_KEY_IDS = {i for ids in micros.SOURCE.values() for i in ids} | {1008, 1003, 1004, 1005, 1079, 2000, 1093, 1062, 1051}


@app.get("/api/nutrients/all")
def api_nutrients_all(date: str):
    """Every other nutrient USDA lists for the day's foods (the generic tables only)."""
    day = valid_day(date)
    items = day_items(day)
    amounts = [(it["match"]["fdc_id"], (it.get("grams") or 0) * f) for it, f, _ in items
               if it.get("source") == "usda" and (it.get("match") or {}).get("fdc_id") and usda.in_generic(it["match"]["fdc_id"])]
    return {"day": day, "foods": len(items), "with_data": len(amounts),
            "nutrients": usda.all_nutrients(amounts, _KEY_IDS)}


# everyday foods to suggest: (how to say it, what to look up in USDA)
_COMMON = [("cooked spinach", "spinach cooked"), ("cooked kale", "kale cooked"), ("cooked broccoli", "broccoli cooked"),
           ("raw carrots", "carrots raw"), ("baked sweet potato", "sweet potato baked"), ("red bell pepper", "sweet red pepper raw"),
           ("tomatoes", "tomatoes raw"), ("orange", "orange raw"), ("strawberries", "strawberries raw"), ("kiwi", "kiwi fruit raw"),
           ("banana", "banana raw"), ("avocado", "avocado raw"), ("cantaloupe", "cantaloupe raw"), ("baked potato", "baked potato"),
           ("cooked mushrooms", "mushrooms cooked"), ("black beans", "black beans"), ("lentils", "lentils"), ("chickpeas", "chickpeas"),
           ("edamame", "edamame cooked"), ("tofu", "tofu"), ("almonds", "almonds"), ("walnuts", "walnuts"),
           ("pumpkin seeds", "pumpkin seeds"), ("sunflower seeds", "sunflower seeds"), ("chia seeds", "chia seeds"),
           ("ground flaxseed", "flaxseed"), ("peanut butter", "peanut butter"), ("cashews", "cashews"), ("oatmeal", "oatmeal"),
           ("cooked quinoa", "quinoa cooked"), ("brown rice", "brown rice cooked"), ("whole wheat bread", "whole wheat bread"),
           ("whole milk", "milk whole"), ("plain Greek yogurt", "greek yogurt plain"), ("cheddar cheese", "cheddar cheese"),
           ("cottage cheese", "cottage cheese"), ("boiled egg", "egg boiled"), ("grilled salmon", "salmon grilled"),
           ("canned sardines", "sardines canned"), ("canned tuna", "tuna canned"), ("cooked shrimp", "shrimp cooked"),
           ("cooked oysters", "oysters cooked"), ("beef steak", "beef steak"), ("cooked ground beef", "ground beef cooked"),
           ("grilled chicken breast", "chicken breast grilled"), ("pork chop", "pork chop"), ("olive oil", "olive oil"),
           ("dark chocolate", "dark chocolate"), ("orange juice", "orange juice"), ("soy milk", "soy milk"),
           ("white beans", "white beans"), ("cooked Swiss chard", "swiss chard cooked"), ("Brussels sprouts", "brussels sprouts cooked")]
_common_cache = []


def common_foods():
    """A shortlist of everyday foods with their USDA entry and usual serving, looked up once."""
    if not _common_cache:
        seen = set()
        for name, q in _COMMON:
            r = usda.search(q, 1)
            if not r or r[0]["fdc_id"] in seen or r[0]["score"] < 0.9:
                continue
            f = r[0]
            seen.add(f["fdc_id"])
            p = f["portions"][0] if f["portions"] else {"label": "100 g", "grams": 100}
            label, grams = p["label"], p["grams"]
            cup = next((x for x in f["portions"] if x["label"].lower().startswith("1 cup")), None)
            rich = f["kcal"] >= 250
            if label.lower().startswith("1 cup") and rich and f["kcal"] * grams / 100 > 350:
                label, grams = "1 oz", 28.35                            # nobody eats a cup of chia seeds
            elif cup and not rich and (grams < 60 or grams > 400):      # one sprout, a whole melon: say a cup
                label, grams = cup["label"], cup["grams"]
            elif rich and label == "100 g":
                label, grams = "1 oz", 28.35
            _common_cache.append({"fdc_id": f["fdc_id"], "name": name, "serving": _serving(label), "grams": grams, "micro": f["micro"]})
    return _common_cache


def _serving(label):
    """"1 cup, chopped" -> "1 cup chopped"; "1 small/regular fillet" -> "1 fillet"; "1 regular" -> "1"."""
    label = re.sub(r"\s*\(.*?\)", "", label).replace(", ", " ")
    label = re.sub(r"\b(small/regular|medium or regular|regular|small or thin/very thin)\s*", "", label)
    return re.sub(r"\s+", " ", label).strip()


_DROP_HEAD = {"fish", "nuts", "seeds", "beans", "spices", "peppers", "beverages", "snacks", "vegetables", "fruit"}
_SWAP_HEAD = {"cheese", "bread", "milk", "yogurt", "rice", "pasta", "oil", "juice", "potato", "egg", "soup", "cereal", "roll"}


def _friendly(name):
    """USDA word order to plain English: "fish, salmon, grilled" -> "grilled salmon"; "cheese, cheddar" -> "cheddar cheese"."""
    parts = [x.strip() for x in name.lower().split(",") if x.strip() and not re.match(r"(nfs|ns as to|raw$|all commercial)", x.strip())]
    parts = [p for p in parts if not re.search(r"skin|sauce|fat (eaten|added)|eaten", p)][:3] or parts[:1]
    if "french fries" in parts:
        return "french fries"
    if parts[0] != "milk":
        parts = [p for p in parts if p != "whole"] or parts
    parts[0] = parts[0].replace("soft drink", "").strip() or "soft drink"
    if parts[0] == "soft drink" and len(parts) > 1:
        parts = parts[1:]
    if len(parts) > 1 and parts[0] in _DROP_HEAD:
        parts = parts[1:]
    elif len(parts) > 1 and parts[0] in _SWAP_HEAD:
        parts = [parts[1] + " " + parts[0]] + parts[2:]
    cooked = [p for p in parts[1:] if re.fullmatch(r"(cooked|grilled|fried|baked|boiled|roasted|toasted|steamed)", p)]
    rest = [p for p in parts[1:] if p not in cooked]
    return " ".join(cooked[:1] + [parts[0]] + rest[:1])


def _serving_text(label, name):
    """"1 cup" + "cooked spinach" -> "1 cup cooked spinach"; "1 banana" + "banana" -> "1 banana"."""
    words = name.split()
    return label if any(w.rstrip("s") in label.lower() for w in words if len(w) > 3) else f"{label} {name}".strip()


def suggestions(key, target, logged):
    """Up to three foods rich in a nutrient: ones he has eaten before first, then everyday USDA foods."""
    out, used = [], set()
    for f in sorted(logged.values(), key=lambda f: -(f["amounts"].get(key) or 0)):
        amt = f["amounts"].get(key) or 0
        if amt / target < 0.15 or len(out) >= 2:      # worth suggesting only if a serving is a real help
            break
        out.append({"text": _serving_text(_serving(f["serving"]), _friendly(f["name"])), "amount": round(amt, 2),
                    "pct": round(amt / target, 2), "logged": True})
        used.update(_friendly(f["name"]).split())
    rest = []
    for f in common_foods():
        v = (f["micro"] or {}).get(key)
        if v is None or any(w in used for w in f["name"].split() if len(w) > 3):
            continue
        amt = v * f["grams"] / 100.0
        if amt / target >= 0.10:
            rest.append({"text": _serving_text(f["serving"], f["name"]), "amount": round(amt, 2), "pct": round(amt / target, 2), "logged": False})
    out += sorted(rest, key=lambda x: -x["pct"])[:3 - len(out)]
    return out


def logged_foods():
    """Foods he has logged before, with the amount of each nutrient in his usual serving of it."""
    foods = {}
    for r in db().execute("SELECT items, servings FROM meals ORDER BY ts DESC LIMIT 500"):
        for it in json.loads(r["items"] or "[]"):
            if not it.get("micro"):
                continue
            k = (it.get("match") or {}).get("fdc_id") or it["name"].lower()
            f = foods.setdefault(k, {"name": it["name"].lower(), "serving": it.get("portion") or f"{round(it.get('grams') or 0)} g",
                                     "n": 0, "sum": {}})
            f["n"] += 1
            for key, v in it["micro"].items():
                if v is not None:
                    f["sum"][key] = f["sum"].get(key, 0) + v * (it.get("qty") or 1)
    for f in foods.values():
        f["amounts"] = {k: v / f["n"] for k, v in f["sum"].items()}
    return foods


@app.get("/api/nutrients/week")
def api_nutrients_week(end: str):
    """The last 7 days: which nutrients ran low (or over their limit) on most days that had enough data."""
    end = valid_day(end)
    p = get_profile()
    targets = p["micro_targets"]
    days = [shift(end, -i) for i in range(6, -1, -1)]
    track = p["track_only"]
    per_day = [day_micros(d, targets, track=track) for d in days]
    logged = logged_foods()
    # where the limit nutrients came from this week
    contrib = {}
    for d in days:
        for it, f, _ in day_items(d):
            for key in ("satfat", "chol"):
                v = (it.get("micro") or {}).get(key)
                if v:
                    name = _friendly(it["name"])
                    contrib.setdefault(key, {}).setdefault(name, 0)
                    contrib[key][name] += v * f
    rows = []
    for i, key in enumerate(micros.KEYS):
        info, target = micros.INFO[key], targets[key]
        if key in track:        # shown as an average amount; never a gap, never over
            amounts = [dm["nutrients"][i]["total"] for dm in per_day
                       if (dm["foods"] >= 2 or dm["kcal"] >= 600) and dm["nutrients"][i]["cover"] >= 0.6 and dm["nutrients"][i]["total"] is not None]
            rows.append({**info, "kind": "track", "target": None, "days": [], "decent_days": len(amounts), "bad_days": 0, "state": "tracked",
                         "avg_pct": None, "avg_amount": round(sum(amounts) / len(amounts), 1) if amounts else None})
            continue
        cells, decent, bad, pcts = [], 0, 0, []
        for dm in per_day:
            n = dm["nutrients"][i]
            real_day = dm["foods"] >= 2 or dm["kcal"] >= 600           # a day he actually logged
            ok_data = real_day and (n["cover"] >= 0.6 or (n["supp"] or 0) >= 0.7 * target)
            cells.append({"day": dm["day"], "pct": n["pct"], "decent": ok_data, "status": n["status"]})
            if ok_data:
                decent += 1
                pcts.append(n["pct"] or 0)
                if (info["kind"] == "goal" and (n["pct"] or 0) < 0.7) or (info["kind"] == "limit" and (n["pct"] or 0) > 1):
                    bad += 1
        if decent < 2:
            state = "nodata"
        elif bad > decent / 2:
            state = "gap" if info["kind"] == "goal" else "over"
        else:
            state = "ok"
        row = {**info, "target": target, "days": cells, "decent_days": decent, "bad_days": bad, "state": state,
               "avg_pct": round(sum(pcts) / len(pcts), 2) if pcts else None}
        if state == "gap":
            row["suggestions"] = suggestions(key, target, logged)
        if state == "over":
            top = sorted(contrib.get(key, {}).items(), key=lambda x: -x[1])[:3]
            row["sources"] = [{"name": n, "amount": round(a, 1)} for n, a in top]
        rows.append(row)
    return {"days": days, "logged_days": sum(1 for dm in per_day if dm["foods"] >= 2 or dm["kcal"] >= 600), "rows": rows,
            "track_note": nutrition.track_note(p["diet"]), "watch_note": nutrition.watch_note(p["diet"])}


# ---------------------------------------------------------------- weight, water, progress
@app.post("/api/weight")
def api_weight(body: dict = Body(...)):
    day = valid_day(body.get("day"))
    kg = nutrition._num(body.get("kg"), 0, 20, 400)
    if not kg:
        raise HTTPException(400, "bad weight")
    if body.get("only_if_missing") and db().execute("SELECT 1 FROM weights WHERE day=?", (day,)).fetchone():
        return {"ok": True, "skipped": True}     # a weigh-in typed by hand wins over one read from the phone
    db().execute("INSERT INTO weights(day,kg,ts) VALUES(?,?,?) ON CONFLICT(day) DO UPDATE SET kg=excluded.kg, ts=excluded.ts",
                 (day, kg, int(time.time() * 1000)))
    db().commit()
    last = db().execute("SELECT day, kg FROM weights ORDER BY day DESC LIMIT 1").fetchone()
    p = get_profile()
    p["weight_kg"] = last["kg"]  # the newest weigh-in is the current weight
    save_profile(p)
    return {"ok": True, "weight_kg": last["kg"]}


@app.delete("/api/weight/{day}")
def api_weight_del(day: str):
    db().execute("DELETE FROM weights WHERE day=?", (valid_day(day),))
    db().commit()
    return {"ok": True}


@app.post("/api/water")
def api_water(body: dict = Body(...)):
    day = valid_day(body.get("day"))
    ml = int(nutrition._num(body.get("ml"), 0, 0, 20000))
    db().execute("INSERT INTO water(day,ml) VALUES(?,?) ON CONFLICT(day) DO UPDATE SET ml=excluded.ml", (day, ml))
    db().commit()
    return {"ok": True, "ml": ml}


def _weight_near(day, weights):
    """The weigh-in on or before a day (else the first one after it)."""
    best = None
    for w in weights:
        if w["day"] <= day:
            best = w
        elif best is None:
            return w["kg"]
    return best["kg"] if best else None


def body_photos():
    weights = [dict(r) for r in db().execute("SELECT day, kg FROM weights ORDER BY day")]
    out = []
    for r in db().execute("SELECT * FROM body_photos ORDER BY day DESC, id DESC"):
        d = dict(r)
        d["weight_kg"] = _weight_near(d["day"], weights)
        out.append(d)
    return out


@app.get("/api/body-photos")
def api_body_list():
    return {"photos": body_photos()}


@app.post("/api/body-photos")
def api_body_add(body: dict = Body(...)):
    day = valid_day(body.get("day"))
    name = _store_photo(body.get("image"), body_dir(), 1600)
    db().execute("INSERT INTO body_photos(day,photo,note,ts) VALUES(?,?,?,?)",
                 (day, name, str(body.get("note") or "").strip()[:80], int(time.time() * 1000)))
    db().commit()
    return {"ok": True, "photos": body_photos()}


@app.delete("/api/body-photos/{pid}")
def api_body_del(pid: int):
    r = db().execute("SELECT photo FROM body_photos WHERE id=?", (pid,)).fetchone()
    db().execute("DELETE FROM body_photos WHERE id=?", (pid,))
    db().commit()
    if r:
        for f in (r["photo"], r["photo"].replace(".jpg", "_t.jpg")):
            try:
                os.remove(os.path.join(body_dir(), f))
            except OSError:
                pass
    return {"ok": True}


@app.get("/api/progress")
def api_progress(today: str):
    t = valid_day(today)
    weights = [dict(r) for r in db().execute("SELECT day, kg FROM weights ORDER BY day")]
    days = [{"day": r["day"], "kcal": round(r["kcal"]), "protein": round(r["protein"], 1),
             "carbs": round(r["carbs"], 1), "fat": round(r["fat"], 1), "fiber": round(r["fiber"] or 0, 1),
             "sugar": round(r["sugar"] or 0, 1), "sodium": round(r["sodium"] or 0), "meals": r["meals"]}
            for r in db().execute("SELECT day, SUM(kcal) kcal, SUM(protein) protein, SUM(carbs) carbs, "
                                  "SUM(fat) fat, SUM(fiber) fiber, SUM(sugar) sugar, SUM(sodium) sodium, "
                                  "COUNT(*) meals FROM meals GROUP BY day ORDER BY day")]
    p = get_profile()
    steps = [{"day": r["day"], "steps": r["steps"]} for r in db().execute("SELECT day, steps FROM steps ORDER BY day")]
    burned = {r["day"]: round(r["k"]) for r in db().execute("SELECT day, SUM(kcal) k FROM exercises GROUP BY day")}
    return {"weights": weights, "days": days, "streak": streak(t), "profile": p, "steps": steps,
            "exercise": burned, "photos": body_photos()}


# ---------------------------------------------------------------- profiles: who is signed in on this device
def _sign_in(request, response, pid):
    token = profiles.issue_token(pid, request.headers.get("user-agent", ""))
    response.set_cookie(COOKIE, token, max_age=5 * 365 * 86400, httponly=True, samesite="lax", path="/",
                        secure=request.headers.get("x-forwarded-proto") == "https")


@app.get("/api/profiles")
def api_profiles():
    """Names, colours and whether each has a PIN: what the "Who's using this?" screen needs. Nothing else."""
    return {"profiles": profiles.all_profiles(), "colors": profiles.COLORS, "me": CUR.get()}


@app.post("/api/profiles")
def api_profile_create(request: Request, response: Response, body: dict = Body(...)):
    try:
        pid = profiles.create(body.get("name"), body.get("color"), body.get("pin"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    _sign_in(request, response, pid)
    with as_profile(pid):
        return get_profile()


@app.post("/api/profiles/select")
def api_profile_select(request: Request, response: Response, body: dict = Body(...)):
    """Sign this device in as a profile. Asks for the PIN if the profile has one."""
    who = profiles.get(int(nutrition._num(body.get("id"), 0, 0, 1e9)))
    if not who:
        raise HTTPException(404, "That profile is gone")
    try:
        ok = profiles.check_pin(who["id"], body.get("pin"))
    except PermissionError as e:
        raise HTTPException(429, str(e))
    if not ok:
        raise HTTPException(403, "Wrong PIN" if body.get("pin") else "This profile needs its PIN")
    profiles.revoke(request.cookies.get(COOKIE))      # this device stops being the previous person
    _sign_in(request, response, who["id"])
    return who


@app.post("/api/signout")
def api_signout(request: Request, response: Response):
    profiles.revoke(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def api_me():
    return profiles.get(me())


def _need_pin(body):
    try:
        if not profiles.check_pin(me(), body.get("current_pin")):
            raise HTTPException(403, "Wrong PIN")
    except PermissionError as e:
        raise HTTPException(429, str(e))


@app.put("/api/me")
def api_me_put(body: dict = Body(...)):
    """Rename, recolour, or set / change / remove the PIN (changing a PIN needs the current one)."""
    try:
        if "pin" in body:
            _need_pin(body)
            profiles.set_pin(me(), body.get("pin"))
        if "name" in body or "color" in body:
            profiles.update(me(), body.get("name"), body.get("color"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return profiles.get(me())


@app.get("/api/export.zip")
def api_export_zip():
    """Everything of mine in one file: the JSON plus each CSV."""
    return Response(_export_zip(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="forkcast-{date.today()}.zip"'})


def _export_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("forkcast.json", api_export_json().body)
        for kind in ("meals", "days", "exercise", "supplements", "weights"):
            z.writestr(f"{kind}.csv", api_export_csv(kind).body)
    return buf.getvalue()


@app.post("/api/me/remove")
def api_me_remove(request: Request, response: Response, body: dict = Body(...)):
    """Remove my profile. Needs my name typed out and my PIN (if I have one). The data is exported
    first and the whole folder is kept under data/removed/ rather than destroyed."""
    who = profiles.get(me())
    if str(body.get("confirm") or "").strip().lower() != who["name"].lower():
        raise HTTPException(400, "Type the profile's name to confirm")
    _need_pin(body)
    with open(os.path.join(profiles.folder(me()), "export.zip"), "wb") as f:
        f.write(_export_zip())
    for c in _local.__dict__.get("conns", {}).values():
        c.commit()
    dest = profiles.remove(me(), ARCHIVE)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True, "kept": os.path.basename(dest or "")}


# ---------------------------------------------------------------- family: what people chose to share
# Nothing here reads another person's data except through shared_view(), and that returns only the
# parts their sharing switches allow. A switch that is off means the data is not in the answer at all.
EMOJI = {"thumb": "👍", "heart": "❤️", "fire": "🔥"}


def cheer_rows(where="1=1 ORDER BY id DESC LIMIT 40", args=()):
    out = []
    for r in db().execute("SELECT * FROM cheers WHERE " + where, args):
        d = dict(r)
        m = db().execute("SELECT name FROM meals WHERE id=?", (d["meal_id"],)).fetchone() if d["meal_id"] else None
        d["meal"] = m["name"] if m else None
        out.append(d)
    return out


def cheers_on(day):
    return cheer_rows("day=? ORDER BY id", (day,))


def cheer_text(c):
    what = (c["meal"] or "meal") if c["kind"] == "meal" else "day"
    return f"{c['from_name']} cheered your {what} {EMOJI.get(c['emoji'], '')}".strip() + (f": {c['note']}" if c.get("note") else "")


def shared_view(owner, day, full=False):
    """What `owner` lets the family see of `day`. Each block is only present if its switch is on."""
    who = profiles.get(owner)
    if not who:
        raise HTTPException(404, "That profile is gone")
    with as_profile(owner):
        p = get_profile()
        sh = {k: bool(p["share"].get(k)) for k in SHARE_KEYS}
        out = {"id": who["id"], "name": who["name"], "color": who["color"], "initial": who["initial"], "day": day,
               "shares": sh, "onboarded": bool(p.get("onboarded")), "units": p["units"]}
        if not out["onboarded"]:
            return out
        if sh["calories"]:
            t, b = day_totals(day), day_budget(day, p)
            out["calories"] = {"eaten": t["kcal"], "budget": b["total"], "meals": t["meals"],
                               "diet": p["diet"], "diet_label": p["diet_label"], "net_carbs": p["net_carbs"], "carbs_limit": p["carbs_limit"],
                               "macros": {k: {"eaten": carbs_counted(t, p) if k == "carbs" else t[k], "target": p["targets"][k]}
                                          for k in ("protein", "carbs", "fat")}}
        if sh["activity"]:
            st = day_steps(day, p)
            ex = [dict(r) for r in db().execute("SELECT name, minutes, intensity, kcal, ts FROM exercises WHERE day=? ORDER BY ts", (day,))]
            out["activity"] = {"steps": st["steps"], "goal": st["goal"], "steps_kcal": st["kcal"],
                               "exercise_kcal": round(sum(e["kcal"] for e in ex)), "sessions": len(ex)}
            if full:
                out["activity"]["exercises"] = ex
        if sh["streak"]:
            out["streak"] = streak(day)["current"]
        if sh["meals"]:
            meals = [meal_row(r) for r in db().execute("SELECT * FROM meals WHERE day=? ORDER BY ts DESC, id DESC", (day,))]
            slim = lambda m: {"id": m["id"], "name": m["name"], "ts": m["ts"], "kcal": m["kcal"], "protein": m["protein"],
                              "carbs": m["carbs"], "fat": m["fat"], "photo": m["photo"], "servings": m["servings"]}
            if meals:
                out["last_meal"] = slim(meals[0])
            if full:
                out["meals"] = [{**slim(m), "items": [{"name": i["name"], "grams": i.get("grams"), "qty": i.get("qty", 1),
                                                         "portion": i.get("portion"), "kcal": i["kcal"]} for i in m["items"]]} for m in meals]
        if full:
            if sh["micros"]:
                out["micros"] = [{k: n[k] for k in ("key", "label", "unit", "kind", "target", "total", "pct", "status")}
                                 for n in day_micros(day, p["micro_targets"], track=p["track_only"])["nutrients"]]
            if sh["weight"]:
                ws = [dict(r) for r in db().execute("SELECT day, kg FROM weights ORDER BY day")]
                out["weight"] = {"current": ws[-1]["kg"] if ws else None, "start": ws[0]["kg"] if ws else None,
                                 "goal": None if p["goal"] == "maintain" else p["target_weight_kg"], "log": ws[-60:],
                                 "photos": [{"id": b["id"], "day": b["day"], "photo": b["photo"], "weight_kg": b["weight_kg"]} for b in body_photos()]}
            # cheers left on what is visible (a day cheer needs something of the day to be shared)
            vis = [c for c in cheers_on(day) if (c["kind"] == "meal" and sh["meals"]) or (c["kind"] == "day" and (sh["calories"] or sh["activity"] or sh["streak"]))]
            out["cheers"] = [{k: c[k] for k in ("from_pid", "from_name", "kind", "meal_id", "emoji", "note")} for c in vis]
    return out


def _on_target(day, p):
    """A day counts as "on target" when food was logged and calories landed between 85% and 105% of the budget."""
    t = day_totals(day)
    b = day_budget(day, p)["total"]
    return bool(t["meals"]) and 0.85 * b <= t["kcal"] <= 1.05 * b


@app.get("/api/family")
def api_family(date: str):
    """Today's card for each family member (only what they share), and a 7-day leaderboard."""
    day = valid_day(date)
    mine = me()
    people = [shared_view(w["id"], day) for w in profiles.all_profiles() if w["id"] != mine]
    days = [shift(day, -i) for i in range(6, -1, -1)]
    steps, target = [], []
    for w in profiles.all_profiles():
        with as_profile(w["id"]):
            p = get_profile()
            if not p.get("onboarded"):
                continue
            own = w["id"] == mine
            who = {"id": w["id"], "name": w["name"], "color": w["color"], "initial": w["initial"], "me": own}
            if own or p["share"].get("activity"):
                steps.append({**who, "value": sum(day_steps(d, p)["steps"] for d in days)})
            if own or p["share"].get("calories"):
                target.append({**who, "value": sum(1 for d in days if _on_target(d, p))})
    return {"day": day, "people": people,
            "leaderboard": {"steps": sorted(steps, key=lambda x: -x["value"]), "on_target": sorted(target, key=lambda x: -x["value"])},
            "inbox": [{**{k: c[k] for k in ("id", "from_pid", "from_name", "kind", "meal", "day", "emoji", "note", "ts", "seen")}, "text": cheer_text(c)}
                      for c in cheer_rows()],
            "unseen": db().execute("SELECT count(*) c FROM cheers WHERE seen=0").fetchone()["c"]}


@app.get("/api/family/{owner}/day")
def api_family_day(owner: int, date: str):
    """One person's day, read-only: just the parts they share."""
    if owner == me():
        raise HTTPException(400, "that is you")
    return shared_view(owner, valid_day(date), full=True)


def _owner_shares(owner, key):
    if not profiles.get(owner):
        raise HTTPException(404, "That profile is gone")
    with as_profile(owner):
        if not get_profile()["share"].get(key):
            raise HTTPException(403, "Not shared")


@app.get("/family/photo/{owner}/{name}")
def family_photo(owner: int, name: str):
    """A meal photo of someone who shares their meals. Only photos that belong to a logged meal."""
    _owner_shares(owner, "meals")
    with as_profile(owner):
        if not db().execute("SELECT 1 FROM meals WHERE photo=?", (name.replace("_t.jpg", ".jpg"),)).fetchone():
            raise HTTPException(404)
        return _jpeg(photos_dir(), name)


@app.get("/family/body/{owner}/{name}")
def family_body(owner: int, name: str):
    """A progress photo of someone who shares weight and progress photos."""
    _owner_shares(owner, "weight")
    with as_profile(owner):
        if not db().execute("SELECT 1 FROM body_photos WHERE photo=?", (name.replace("_t.jpg", ".jpg"),)).fetchone():
            raise HTTPException(404)
        return _jpeg(body_dir(), name)


@app.post("/api/family/{owner}/cheer")
def api_cheer(owner: int, body: dict = Body(...)):
    """Leave a reaction (and an optional short note) on someone's meal or day. One per person per thing;
    sending it again replaces it, and an empty emoji takes it back."""
    mine = me()
    if owner == mine:
        raise HTTPException(400, "that is you")
    kind = "meal" if body.get("kind") == "meal" else "day"
    emoji = str(body.get("emoji") or "")
    if emoji and emoji not in EMOJI:
        raise HTTPException(400, "unknown reaction")
    my_name = profiles.get(mine)["name"]
    if not profiles.get(owner):
        raise HTTPException(404, "That profile is gone")
    with as_profile(owner):
        sh = get_profile()["share"]
        if kind == "meal":
            if not sh.get("meals"):
                raise HTTPException(403, "Not shared")
            m = db().execute("SELECT id, day FROM meals WHERE id=?", (int(nutrition._num(body.get("meal_id"), 0, 0, 1e12)),)).fetchone()
            if not m:
                raise HTTPException(404, "no such meal")
            meal_id, day = m["id"], m["day"]
        else:
            if not (sh.get("calories") or sh.get("activity") or sh.get("streak")):
                raise HTTPException(403, "Not shared")
            meal_id, day = None, valid_day(body.get("day"))
        db().execute("DELETE FROM cheers WHERE from_pid=? AND kind=? AND day=? AND COALESCE(meal_id,0)=?", (mine, kind, day, meal_id or 0))
        if emoji:
            db().execute("INSERT INTO cheers(from_pid,from_name,kind,meal_id,day,emoji,note,ts) VALUES(?,?,?,?,?,?,?,?)",
                         (mine, my_name, kind, meal_id, day, emoji, str(body.get("note") or "").strip()[:80], int(time.time() * 1000)))
        db().commit()
    return {"ok": True}


@app.post("/api/cheers/seen")
def api_cheers_seen():
    db().execute("UPDATE cheers SET seen=1 WHERE seen=0")
    db().commit()
    return {"ok": True}


def _copy_photo(name, src_dir, dst_dir):
    """Give another profile its own copy of a photo, under a new name. Returns the new name or None."""
    if not name or not os.path.exists(os.path.join(src_dir, name)):
        return None
    new = uuid.uuid4().hex + ".jpg"
    for a, b in ((name, new), (name.replace(".jpg", "_t.jpg"), new.replace(".jpg", "_t.jpg"))):
        if os.path.exists(os.path.join(src_dir, a)):
            shutil.copyfile(os.path.join(src_dir, a), os.path.join(dst_dir, b))
    return new


@app.post("/api/family/{owner}/meals/{meal_id}/copy")
def api_family_copy(owner: int, meal_id: int, body: dict = Body(...)):
    """"Log this too": copy a meal someone shares into my own day, with my own portion."""
    mine = me()
    if owner == mine:
        raise HTTPException(400, "that is you")
    _owner_shares(owner, "meals")
    with as_profile(owner):
        r = db().execute("SELECT * FROM meals WHERE id=?", (meal_id,)).fetchone()
        if not r:
            raise HTTPException(404, "no such meal")
        m, src = meal_row(r), photos_dir()
    photo = _copy_photo(m["photo"], src, photos_dir())
    return _save_meal({"day": body.get("day"), "ts": body.get("ts"), "name": m["name"], "source": m["source"], "photo": photo,
                       "servings": body.get("servings") or m["servings"], "items": m["items"], "health": m["health"]},
                      shared_by="from " + profiles.get(owner)["name"])


@app.post("/api/family-meal")
def api_family_meal(body: dict = Body(...)):
    """One dinner, several people: log the meal I just saved onto other profiles too, each with their
    own number of servings. Only for people who allow family meals; it writes to their day, reads nothing."""
    mine = me()
    meal = body.get("meal") or {}
    my_name, src = profiles.get(mine)["name"], photos_dir()
    done = []
    for sh in (body.get("shares") or [])[:12]:
        pid = int(nutrition._num(sh.get("profile_id"), 0, 0, 1e9))
        who = profiles.get(pid)
        servings = nutrition._num(sh.get("servings"), 0, 0, 50)
        if not who or pid == mine or servings <= 0:
            continue
        with as_profile(pid):
            p = get_profile()
            if not p.get("allow_family_meals") or not p.get("onboarded"):
                done.append({"id": pid, "name": who["name"], "ok": False,
                             "why": "has not finished setting up" if not p.get("onboarded") else "does not accept family meals"})
                continue
            photo = _copy_photo(meal.get("photo"), src, photos_dir())
            saved = _save_meal({**meal, "photo": photo, "servings": servings, "saved": False}, shared_by=my_name)
            done.append({"id": pid, "name": who["name"], "ok": True, "kcal": saved["kcal"]})
    return {"results": done}


# ---------------------------------------------------------------- export / reset
def _all_meals():
    return [meal_row(r) for r in db().execute("SELECT * FROM meals ORDER BY ts")]


@app.get("/api/export.json")
def api_export_json():
    q = lambda sql: [dict(r) for r in db().execute(sql)]
    body = {"exported": datetime.now().isoformat(timespec="seconds"), "profile": get_profile(),
            "meals": _all_meals(),
            "weights": q("SELECT day, kg FROM weights ORDER BY day"),
            "water": q("SELECT day, ml FROM water ORDER BY day"),
            "exercises": q("SELECT * FROM exercises ORDER BY ts"),
            "steps": q("SELECT day, steps, active_kcal, source FROM steps ORDER BY day"),
            "custom_foods": q("SELECT * FROM custom_foods ORDER BY id"),
            "supplements": supplements(),
            "supplement_log": q("SELECT day, supp_id, taken FROM supplement_log ORDER BY day"),
            "progress_photos": q("SELECT day, photo, note FROM body_photos ORDER BY day")}
    return Response(json.dumps(body, indent=1), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="forkcast-{date.today()}.json"'})


@app.get("/api/export.csv")
def api_export_csv(kind: str = "meals"):
    buf = io.StringIO()
    w = csv.writer(buf)
    blank = lambda v, nd=1: "" if v is None else round(v, nd)
    mcols = [f"{k}_{micros.INFO[k]['unit'].replace('µ', 'u')}" for k in micros.KEYS]
    if kind == "weights":
        w.writerow(["date", "weight_kg", "weight_lb"])
        for r in db().execute("SELECT day, kg FROM weights ORDER BY day"):
            w.writerow([r["day"], round(r["kg"], 2), round(r["kg"] * 2.20462, 1)])
    elif kind == "exercise":
        w.writerow(["date", "time", "activity", "type", "intensity", "minutes", "met", "kcal", "entered_by"])
        for r in db().execute("SELECT * FROM exercises ORDER BY ts"):
            w.writerow([r["day"], datetime.fromtimestamp(r["ts"] / 1000).strftime("%H:%M"), r["name"], r["kind"],
                        r["intensity"] or "", blank(r["minutes"], 0), blank(r["met"]), round(r["kcal"]), r["source"]])
    elif kind == "supplements":
        w.writerow(["date", "supplement", "taken"] + mcols)
        supps = supplements()
        days = sorted({r["day"] for r in db().execute("SELECT day FROM meals UNION SELECT day FROM supplement_log")})
        for day in days:
            for sp in supplements(day):
                w.writerow([day, sp["name"], "yes" if sp["taken"] else "no"] + [blank(sp["micro"].get(k), 2) for k in micros.KEYS])
    elif kind == "days":
        w.writerow(["date", "meals", "kcal", "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg",
                    "water_ml", "steps", "steps_kcal", "exercise_kcal"] + mcols + ["supplements_" + c for c in mcols])
        p = get_profile()
        water = {r["day"]: r["ml"] for r in db().execute("SELECT day, ml FROM water")}
        steps = {r["day"]: r["steps"] for r in db().execute("SELECT day, steps FROM steps")}
        ex = {r["day"]: r["k"] for r in db().execute("SELECT day, SUM(kcal) k FROM exercises GROUP BY day")}
        meals = {r["day"]: r for r in db().execute(
            "SELECT day, COUNT(*) n, SUM(kcal) k, SUM(protein) p, SUM(carbs) c, SUM(fat) f, SUM(fiber) fi, "
            "SUM(sugar) su, SUM(sodium) so FROM meals GROUP BY day")}
        for day in sorted(set(meals) | set(steps) | set(ex) | set(water)):
            r = meals.get(day)
            st = steps.get(day, 0)
            dm = day_micros(day, p["micro_targets"])["nutrients"]
            w.writerow([day, r["n"] if r else 0] +
                       ([round(r["k"]), round(r["p"], 1), round(r["c"], 1), round(r["f"], 1), round(r["fi"] or 0, 1),
                         round(r["su"] or 0, 1), round(r["so"] or 0)] if r else [0] * 7) +
                       [water.get(day, 0), st, nutrition.steps_kcal(st, p["height_cm"], p["weight_kg"]),
                        round(ex.get(day, 0))] +
                       # food totals (blank = no food that day had a value), then what supplements added
                       [blank(n["food"], 2) for n in dm] + [blank(n["supp"] or None, 2) for n in dm])
    else:
        kind = "meals"
        w.writerow(["date", "time", "meal", "logged_by", "servings", "item", "brand", "grams", "count", "kcal",
                    "protein_g", "carbs_g", "fat_g", "fiber_g", "sugar_g", "sodium_mg", "numbers_from", "matched_entry"] + mcols)
        for m in _all_meals():
            tm = datetime.fromtimestamp(m["ts"] / 1000).strftime("%H:%M")
            for i in m["items"]:
                s = m["servings"] * i.get("qty", 1)
                ex3 = [blank(None if i.get(k) is None else i[k] * s, 0 if k == "sodium" else 1) for k in ("fiber", "sugar", "sodium")]
                w.writerow([m["day"], tm, m["name"], m["source"], m["servings"], i["name"], i.get("brand", ""),
                            i.get("grams"), i.get("qty", 1), round(i["kcal"] * s), round(i["protein"] * s, 1),
                            round(i["carbs"] * s, 1), round(i["fat"] * s, 1)] + ex3 +
                           [i.get("source", ""), (i.get("match") or {}).get("description", "")] +
                           [blank(None if (i.get("micro") or {}).get(k) is None else i["micro"][k] * s, 2) for k in micros.KEYS])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="forkcast-{kind}-{date.today()}.csv"'})


@app.post("/api/reset")
def api_reset(body: dict = Body(...)):
    if body.get("confirm") != "DELETE":
        raise HTTPException(400, "confirmation missing")
    c = db()
    for t in ("meals", "weights", "water", "kv", "exercises", "steps", "custom_foods", "body_photos", "supplements", "supplement_log"):
        c.execute(f"DELETE FROM {t}")
    c.commit()
    for t in ("cheers",):
        c.execute(f"DELETE FROM {t}")
    c.commit()
    for folder in (photos_dir(), body_dir()):
        for f in os.listdir(folder):
            os.remove(os.path.join(folder, f))
    return {"ok": True}


# ---------------------------------------------------------------- files
def _jpeg(folder, name):
    if not re.fullmatch(r"[0-9a-f]{32}(_t)?\.jpg", name):
        raise HTTPException(404)
    p = os.path.join(folder, name)
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/photos/{name}")
def photo(name: str):
    return _jpeg(photos_dir(), name)


@app.get("/body/{name}")
def body_photo(name: str):
    return _jpeg(body_dir(), name)


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"), media_type="text/html")


@app.get("/sw.js")
def sw():
    return FileResponse(os.path.join(STATIC, "sw.js"), media_type="application/javascript")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(os.path.join(STATIC, "manifest.webmanifest"), media_type="application/manifest+json")


@app.get("/static/Cal.apk")
def apk():
    p = os.path.join(STATIC, "Cal.apk")
    if not os.path.exists(p):
        raise HTTPException(404, "the Android app has not been built yet")
    return FileResponse(p, media_type="application/vnd.android.package-archive", filename="Forkcast.apk",
                        headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def cleanup_orphan_photos():
    """Photos that were analysed but never logged (older than a day)."""
    used = {r["photo"] for r in db().execute("SELECT photo FROM meals WHERE photo IS NOT NULL")}
    used |= {r["photo"] for r in db().execute("SELECT photo FROM custom_foods WHERE photo IS NOT NULL")}
    used |= {r["photo"] for r in db().execute("SELECT photo FROM supplements WHERE photo IS NOT NULL")}
    cutoff = time.time() - 86400
    for f in os.listdir(photos_dir()):
        base = f.replace("_t.jpg", ".jpg")
        p = os.path.join(photos_dir(), f)
        if base not in used and os.path.getmtime(p) < cutoff:
            os.remove(p)


def migrate_legacy():
    """Before profiles existed there was one database, data/cal.db. Turn it into the default profile "Me":
    his meals, steps, weigh-ins, settings and photos move into data/profiles/<id>/ as they are."""
    old = os.path.join(DATA, "cal.db")
    if profiles.all_profiles() or not os.path.exists(old):
        return
    src = sqlite3.connect(old)
    keep = sqlite3.connect(os.path.join(DATA, "cal.db.bak-before-family"))   # untouched copy, in case
    src.backup(keep)
    keep.close()
    pid = profiles.create("Me")
    dst = sqlite3.connect(os.path.join(profiles.folder(pid), "cal.db"))
    src.backup(dst)
    dst.close()
    src.close()
    for sub in ("photos", "body"):
        d = os.path.join(DATA, sub)
        if os.path.isdir(d):
            for f in os.listdir(d):
                shutil.move(os.path.join(d, f), os.path.join(profiles.folder(pid), sub, f))
            os.rmdir(d)
    for ext in ("", "-wal", "-shm"):
        if os.path.exists(old + ext):
            os.replace(old + ext, old + ".moved-to-profile-%d%s" % (pid, ext))
    print(f"migrated the single-user data into profile {pid} (Me)", flush=True)


def migrate_diet():
    """Profiles from before diet styles existed are Balanced: that is the split they already had, so only the
    label is written and their targets are left exactly as they are."""
    r = db().execute("SELECT v FROM kv WHERE k='profile'").fetchone()
    if r:
        saved = json.loads(r["v"])
        if "diet" not in saved:
            saved["diet"] = "balanced"
            db().execute("UPDATE kv SET v=? WHERE k='profile'", (json.dumps(saved),))
            db().commit()


def startup():
    migrate_legacy()
    for p in profiles.all_profiles():
        with as_profile(p["id"]):
            db()
            migrate_diet()
            cleanup_orphan_photos()


if __name__ == "__main__":
    startup()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info", access_log=False)
