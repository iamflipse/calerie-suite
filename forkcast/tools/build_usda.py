#!/usr/bin/env python3
"""Build data/usda/usda.db from the USDA FoodData Central bulk CSVs (free, no key).

    python3 -I tools/build_usda.py            # download if missing, then build
    python3 -I tools/build_usda.py --no-download

Datasets: Foundation Foods, SR Legacy, FNDDS survey foods. About 13,000 foods.
Tables:
    food(fdc_id, description, dataset, category, kcal, protein, carbs, fat, fiber, sugar, sodium)   per 100 g
    portion(fdc_id, label, grams)                                                                  household servings
    food_fts                                                                                       full-text over description
"""
import csv
import os
import sqlite3
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)      # our own micros.py (python -I does not add it)
import micros  # noqa: E402
RAW = os.path.join(ROOT, "data", "usda", "raw")
DB = os.path.join(ROOT, "data", "usda", "usda.db")
BASE = "https://fdc.nal.usda.gov/fdc-datasets/"
# The 2026-10-29 Foundation zip shipped without food.csv / food_nutrient.csv, so the April one is used.
SETS = [
    ("foundation", "FoodData_Central_foundation_food_csv_2026-04-30", "foundation_food"),
    ("sr", "FoodData_Central_sr_legacy_food_csv_2018-04", "sr_legacy_food"),
    ("fndds", "FoodData_Central_survey_food_csv_2024-10-31", "survey_fndds_food"),
]
# nutrient role -> accepted ids, best first. Foundation/SR use nutrient ids, FNDDS uses the old numbers.
ROLES = {
    "kcal": [1008, 208, 2048, 958, 2047, 957],
    "kj": [1062, 268],
    "protein": [1003, 203],
    "fat": [1004, 204, 1085, 298],
    "carbs": [1005, 205, 1050],
    "fiber": [1079, 291],
    "sugar": [2000, 269, 1063],
    "sodium": [1093, 307],
}
ROLES.update(micros.SOURCE)   # the 15 key micronutrients (see micros.py)
WANT = {i: (role, rank) for role, ids in ROLES.items() for rank, i in enumerate(ids)}
MICRO_COLS = ", ".join(k + " REAL" for k in micros.KEYS)


def fetch(name):
    d = os.path.join(RAW, name)
    if os.path.exists(os.path.join(d, "food.csv")):
        return d
    os.makedirs(d, exist_ok=True)
    z = d + ".zip"
    if not os.path.exists(z):
        print("downloading", name)
        urllib.request.urlretrieve(BASE + name + ".zip", z)
    real = os.path.realpath(d)
    with zipfile.ZipFile(z) as zf:
        for i in zf.infolist():  # flatten; never write outside our folder
            t = os.path.realpath(os.path.join(real, os.path.basename(i.filename)))
            if i.is_dir() or not i.filename.endswith(".csv") or not t.startswith(real + os.sep):
                continue
            with open(t, "wb") as f:
                f.write(zf.read(i))
    return d


def rows(d, name):
    p = os.path.join(d, name)
    if not os.path.exists(p):
        return
    with open(p, newline="", encoding="utf-8", errors="replace") as f:
        yield from csv.DictReader(f)


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def build(download=True):
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    tmp = DB + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""
        CREATE TABLE food(fdc_id INTEGER PRIMARY KEY, description TEXT, dataset TEXT, category TEXT,
            kcal REAL, protein REAL, carbs REAL, fat REAL, fiber REAL, sugar REAL, sodium REAL, %s);
        -- every nutrient USDA lists for a food (per 100 g), for the "show all" view
        CREATE TABLE nutrient(id INTEGER PRIMARY KEY, name TEXT, unit TEXT, rank REAL);
        CREATE TABLE food_nutrient(fdc_id INTEGER, nid INTEGER, amount REAL, PRIMARY KEY(fdc_id, nid)) WITHOUT ROWID;
        CREATE TABLE portion(fdc_id INTEGER, label TEXT, grams REAL);
        CREATE INDEX portion_fdc ON portion(fdc_id);
        CREATE VIRTUAL TABLE food_fts USING fts5(description, tokenize='porter unicode61 remove_diacritics 2');
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
    """ % MICRO_COLS)
    nutrients = {}
    for key, name, dtype in SETS:
        d = fetch(name) if download else os.path.join(RAW, name)
        cats = {r["id"]: r["description"] for r in rows(d, "food_category.csv")}
        cats.update({r["wweia_food_category"]: r["wweia_food_category_description"]
                     for r in rows(d, "wweia_food_category.csv")})
        units = {r["id"]: r["name"] for r in rows(d, "measure_unit.csv")}
        foods = {}
        for r in rows(d, "food.csv"):
            if r["data_type"] == dtype:
                foods[r["fdc_id"]] = {"desc": r["description"].strip(), "cat": cats.get(r["food_category_id"], "")}
        # FNDDS refers to nutrients by their old number, the others by id: normalise to the id
        by_nbr = {}
        for r in rows(d, "nutrient.csv"):
            nutrients[int(r["id"])] = (r["name"], r["unit_name"].lower().replace("ug", "µg"), fnum(r.get("rank")) or 99999)
            by_nbr[r["nutrient_nbr"]] = int(r["id"])
        best = {}  # fdc_id -> role -> (rank, amount)
        every = []
        for r in rows(d, "food_nutrient.csv"):
            if r["fdc_id"] not in foods:
                continue
            a = fnum(r["amount"])
            if a is None:
                continue
            raw_id = r["nutrient_id"].split(".")[0]
            nid = by_nbr.get(raw_id) if key == "fndds" else int(raw_id)
            if nid:
                every.append((int(r["fdc_id"]), nid, a))
            try:
                w = WANT.get(int(raw_id))
            except ValueError:
                continue
            if not w:
                continue
            cur = best.setdefault(r["fdc_id"], {})
            if w[0] not in cur or w[1] < cur[w[0]][0]:
                cur[w[0]] = (w[1], a)
        n = 0
        kept = set()
        for fid, f in foods.items():
            v = {k: x[1] for k, x in best.get(fid, {}).items()}
            p, c, fat = v.get("protein"), v.get("carbs"), v.get("fat")
            kcal = v.get("kcal")
            if kcal is None and v.get("kj") is not None:
                kcal = v["kj"] / 4.184
            if kcal is None and None not in (p, c, fat):
                kcal = 4 * p + 4 * c + 9 * fat
            if kcal is None:
                continue  # nothing usable
            m = micros.from_roles(v)
            db.execute("INSERT INTO food VALUES(%s)" % ",".join("?" * (11 + len(micros.KEYS))),
                       (int(fid), f["desc"], key, f["cat"], round(kcal, 1), p or 0, c or 0, fat or 0,
                        v.get("fiber"), v.get("sugar"), v.get("sodium")) + tuple(m[k] for k in micros.KEYS))
            db.execute("INSERT INTO food_fts(rowid, description) VALUES(?,?)", (int(fid), f["desc"]))
            kept.add(fid)
            n += 1
        db.executemany("INSERT OR REPLACE INTO food_nutrient VALUES(?,?,?)", (e for e in every if str(e[0]) in kept))
        np = 0
        seen = set()
        for r in rows(d, "food_portion.csv"):
            if r["fdc_id"] not in kept:
                continue
            g = fnum(r["gram_weight"])
            if not g or g <= 0:
                continue
            amount = fnum(r["amount"])
            amt = "" if amount is None else ("%g" % amount)
            desc, mod = r["portion_description"].strip(), r["modifier"].strip()
            unit = units.get(r["measure_unit_id"], "")
            if unit == "undetermined":
                unit = ""
            if key == "fndds":
                label = desc
                if not label or label.lower().startswith(("quantity not specified", "guideline amount")):
                    continue
            else:
                label = " ".join(x for x in (amt, unit, mod or desc) if x)
            label = label.strip()[:60]
            if not label or (r["fdc_id"], label) in seen:
                continue
            seen.add((r["fdc_id"], label))
            db.execute("INSERT INTO portion VALUES(?,?,?)", (int(r["fdc_id"]), label, round(g, 1)))
            np += 1
        db.execute("INSERT INTO meta VALUES(?,?)", (key, f"{name}: {n} foods, {np} portions"))
        print(f"{key:10s} {n:6d} foods  {np:6d} portions   ({name})")
    db.executemany("INSERT INTO nutrient VALUES(?,?,?,?)", [(i, n, u, rk) for i, (n, u, rk) in nutrients.items()])
    db.commit()
    db.execute("INSERT INTO food_fts(food_fts) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(tmp, DB)
    print("wrote", DB, round(os.path.getsize(DB) / 1e6, 1), "MB")


if __name__ == "__main__":
    build(download="--no-download" not in sys.argv)
