#!/usr/bin/env python3
"""Build data/usda/branded.db from the USDA FoodData Central Branded Foods CSV zip (free, no key).

    python3 -I tools/build_branded.py          # downloads the 450 MB zip if missing, then builds

Reads straight out of the zip (nothing is unpacked). One row per barcode: when a product has been
re-submitted several times, only the newest is kept. Values are per 100 g (or per 100 ml for drinks).

    branded(fdc_id, description, brand, gtin, category, serving_g, serving_unit, serving_text,
            kcal, protein, carbs, fat, fiber, sugar, sodium)
    branded_fts   full-text over description + brand
"""
import csv
import io
import os
import sqlite3
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)      # our own micros.py (python -I does not add it)
import micros  # noqa: E402
RAW = os.path.join(ROOT, "data", "usda", "raw", "branded")
ZIP = os.path.join(RAW, "branded.zip")
DB = os.path.join(ROOT, "data", "usda", "branded.db")
URL = "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_branded_food_csv_2026-10-29.zip"
ROLES = {"kcal": [1008, 2047, 2048], "protein": [1003], "fat": [1004, 1085], "carbs": [1005, 1050],
         "fiber": [1079], "sugar": [2000, 1063], "sodium": [1093]}
ORDER = ["kcal", "protein", "carbs", "fat", "fiber", "sugar", "sodium"]
# plus whatever vitamins and minerals the label carried (often just calcium, iron, potassium, vitamin D,
# saturated fat and cholesterol). Vitamin A given only in IU is left unknown: the IU-to-RAE factor
# differs six-fold between retinol and carotene, and a label does not say which.
MROLES = [r for r in micros.SOURCE]
ROLES.update({r: [i for i in ids if i >= 1000] for r, ids in micros.SOURCE.items()})
ORDER += MROLES
N = len(ORDER)
WANT = {str(i): (ORDER.index(role), rank) for role, ids in ROLES.items() for rank, i in enumerate(ids)}
csv.field_size_limit(1 << 26)


def rows(z, name):
    full = next(i.filename for i in z.infolist() if i.filename.split("/")[-1] == name)
    with z.open(full) as f:
        r = csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace", newline=""))
        head = next(r)
        yield head
        yield from r


def fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def main():
    os.makedirs(RAW, exist_ok=True)
    if not os.path.exists(ZIP):
        print("downloading", URL)
        urllib.request.urlretrieve(URL, ZIP)
    t0 = time.time()
    z = zipfile.ZipFile(ZIP)

    # 1. product rows: newest per barcode
    it = rows(z, "branded_food.csv")
    h = {c: i for i, c in enumerate(next(it))}
    keep = {}   # gtin -> (date, fdc_id)
    info = {}   # fdc_id -> tuple
    n = 0
    for r in it:
        n += 1
        if len(r) < len(h):
            continue
        fid, gtin = r[h["fdc_id"]], r[h["gtin_upc"]].strip().lstrip("0")
        key = gtin or "id" + fid
        stamp = (r[h["available_date"]] or r[h["modified_date"]] or "", int(fid))
        if key in keep and keep[key][0] >= stamp:
            continue
        if key in keep:
            info.pop(keep[key][1], None)
        keep[key] = (stamp, fid)
        brand = r[h["brand_name"]].strip() or r[h["brand_owner"]].strip()
        owner = r[h["brand_owner"]].strip()
        if owner and owner.lower() not in brand.lower() and len(brand) < 40:
            brand = (brand + " · " + owner) if brand else owner
        info[fid] = (brand[:80], gtin, r[h["branded_food_category"]].strip()[:60], fnum(r[h["serving_size"]]),
                     r[h["serving_size_unit"]].strip().lower()[:6], r[h["household_serving_fulltext"]].strip()[:60])
    print(f"branded_food.csv: {n:,} rows -> {len(info):,} current products  ({time.time() - t0:.0f}s)")

    # 2. names
    it = rows(z, "food.csv")
    h = {c: i for i, c in enumerate(next(it))}
    desc = {}
    for r in it:
        if r[0] in info:
            desc[r[0]] = r[h["description"]].strip()[:160]
    print(f"food.csv: {len(desc):,} names  ({time.time() - t0:.0f}s)")

    # 3. nutrients (the big one)
    it = rows(z, "food_nutrient.csv")
    next(it)
    nut = {}
    n = 0
    for r in it:
        n += 1
        w = WANT.get(r[2])
        if not w or r[1] not in info:
            continue
        a = fnum(r[3])
        if a is None:
            continue
        cur = nut.get(r[1])
        if cur is None:
            cur = nut[r[1]] = [None] * (2 * N)   # values, then their ranks
        slot, rank = w
        if cur[slot] is None or rank < cur[slot + N]:
            cur[slot], cur[slot + N] = a, rank
        if n % 5_000_000 == 0:
            print(f"  food_nutrient.csv: {n:,} rows  ({time.time() - t0:.0f}s)")
    print(f"food_nutrient.csv: {n:,} rows  ({time.time() - t0:.0f}s)")

    # 4. write
    tmp = DB + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    db.executescript("""
        PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
        CREATE TABLE branded(fdc_id INTEGER PRIMARY KEY, description TEXT, brand TEXT, gtin TEXT, category TEXT,
            serving_g REAL, serving_unit TEXT, serving_text TEXT,
            kcal REAL, protein REAL, carbs REAL, fat REAL, fiber REAL, sugar REAL, sodium REAL, %s);
        CREATE VIRTUAL TABLE branded_fts USING fts5(description, brand, content='branded', content_rowid='fdc_id',
            tokenize='porter unicode61 remove_diacritics 2');
    """ % ", ".join(k + " REAL" for k in micros.KEYS))
    out = []
    for fid, (brand, gtin, cat, ssize, sunit, stext) in info.items():
        v = nut.get(fid)
        d = desc.get(fid)
        if not v or not d:
            continue
        kcal, p, c, f = v[0], v[1], v[2], v[3]
        if kcal is None and None not in (p, c, f):
            kcal = 4 * p + 4 * c + 9 * f
        if kcal is None or kcal > 950:
            continue
        m = micros.from_roles({role: v[7 + i] for i, role in enumerate(MROLES)})
        out.append((int(fid), d, brand, gtin, cat, ssize, sunit, stext, round(kcal, 1), p or 0, c or 0, f or 0, v[4], v[5], v[6])
                   + tuple(m[k] for k in micros.KEYS))
    db.executemany("INSERT INTO branded VALUES(%s)" % ",".join("?" * (15 + len(micros.KEYS))), out)
    db.execute("INSERT INTO branded_fts(rowid, description, brand) SELECT fdc_id, description, brand FROM branded")
    db.execute("CREATE INDEX branded_gtin ON branded(gtin)")
    db.execute("INSERT INTO branded_fts(branded_fts) VALUES('optimize')")
    db.commit()
    db.close()
    os.replace(tmp, DB)
    print(f"wrote {DB}: {len(out):,} products, {os.path.getsize(DB) / 1e6:.0f} MB  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
