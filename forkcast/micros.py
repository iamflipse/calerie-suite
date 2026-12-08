"""The key micronutrients: what they are, where USDA keeps them, and the daily targets.

One place, used by the database builds, the matching pipeline, the label reader and the app.
Amounts are per 100 g in the food tables and per item / per day everywhere else.
"""
import re

# key, label, unit, kind ("goal" = reach it, "limit" = stay under), group
MICROS = [
    ("vit_a", "Vitamin A", "µg", "goal", "Vitamins"),
    ("vit_c", "Vitamin C", "mg", "goal", "Vitamins"),
    ("vit_d", "Vitamin D", "µg", "goal", "Vitamins"),
    ("vit_e", "Vitamin E", "mg", "goal", "Vitamins"),
    ("vit_k", "Vitamin K", "µg", "goal", "Vitamins"),
    ("b12", "Vitamin B12", "µg", "goal", "Vitamins"),
    ("folate", "Folate", "µg", "goal", "Vitamins"),
    ("iron", "Iron", "mg", "goal", "Minerals"),
    ("calcium", "Calcium", "mg", "goal", "Minerals"),
    ("magnesium", "Magnesium", "mg", "goal", "Minerals"),
    ("potassium", "Potassium", "mg", "goal", "Minerals"),
    ("zinc", "Zinc", "mg", "goal", "Minerals"),
    ("omega3", "Omega-3", "g", "goal", "Fats"),
    ("satfat", "Saturated fat", "g", "limit", "Fats"),
    ("chol", "Cholesterol", "mg", "limit", "Fats"),
]
KEYS = [m[0] for m in MICROS]
INFO = {m[0]: {"key": m[0], "label": m[1], "unit": m[2], "kind": m[3], "group": m[4]} for m in MICROS}
DECIMALS = {"µg": 1, "mg": 1, "g": 2}

# Where each one lives in FoodData Central: nutrient ids (Foundation, SR Legacy, Branded) and the old
# nutrient numbers (FNDDS), best first. Vitamin A is RAE, folate is DFE (total folate when DFE is absent,
# which is the same thing for unfortified food).
SOURCE = {
    "vit_a": [1106, 320], "vit_c": [1162, 401], "vit_d": [1114, 328], "vit_e": [1109, 323], "vit_k": [1185, 430],
    "b12": [1178, 418], "folate": [1190, 435, 1177, 417], "iron": [1089, 303], "calcium": [1087, 301],
    "magnesium": [1090, 304], "potassium": [1092, 306], "zinc": [1095, 309], "satfat": [1258, 606],
    "chol": [1253, 601],
    # omega-3 is put together from these: EPA + DHA + ALA (plain 18:3 when ALA is not listed separately)
    "_epa": [1278, 629], "_dha": [1272, 621], "_ala": [1404, 851], "_c183": [1270, 619],
    "_vit_d_iu": [1110, 324],     # older rows give vitamin D only in IU; 1 IU = 0.025 µg
}


def omega3(v):
    """EPA + DHA + ALA from a {role: amount} dict; None when none of them is known."""
    ala = v.get("_ala") if v.get("_ala") is not None else v.get("_c183")
    parts = [v.get("_epa"), v.get("_dha"), ala]
    return None if all(p is None for p in parts) else round(sum(p or 0 for p in parts), 3)


def from_roles(v):
    """{role: amount per 100 g} -> {key: amount or None} for the 15 keys."""
    out = {k: v.get(k) for k in KEYS if k != "omega3"}
    if out["vit_d"] is None and v.get("_vit_d_iu") is not None:
        out["vit_d"] = round(v["_vit_d_iu"] * 0.025, 2)
    out["omega3"] = omega3(v)
    return out


def targets(sex="male", age=35, kcal=2000):
    """Daily targets from the NIH Dietary Reference Intakes: the RDA, or the Adequate Intake (AI) where
    there is no RDA (vitamin K, potassium, omega-3 as ALA). Saturated fat and cholesterol are limits:
    under 10% of calories, and under 300 mg."""
    age = float(age or 35)

    def pick(m, f):
        return m if sex == "male" else f if sex == "female" else round((m + f) / 2, 1)
    teen, older, senior = age < 19, age >= 51, age > 70
    return {
        "vit_a": pick(900, 700),
        "vit_c": pick(75 if teen else 90, 65 if teen else 75),
        "vit_d": 20 if senior else 15,
        "vit_e": 15,
        "vit_k": pick(75 if teen else 120, 75 if teen else 90),
        "b12": 2.4,
        "folate": 400,
        "iron": pick(11 if teen else 8, 15 if teen else 8 if older else 18),
        "calcium": 1300 if teen else pick(1200 if senior else 1000, 1200 if older else 1000),
        "magnesium": pick(410 if teen else 400 if age < 31 else 420, 360 if teen else 310 if age < 31 else 320),
        "potassium": pick(3000 if teen else 3400, 2300 if teen else 2600),
        "zinc": pick(11, 9 if teen else 8),
        "omega3": pick(1.6, 1.1),
        "satfat": round(float(kcal or 2000) * 0.10 / 9),
        "chol": 300,
    }


# ---------------------------------------------------------------- reading labels
# What "% Daily Value" means on a US label. The current values (labels since 2020) and the older ones
# (labels that still print "Calories from Fat"). Used to turn a bare percentage into an amount.
DV_NEW = {"vit_a": 900, "vit_c": 90, "vit_d": 20, "vit_e": 15, "vit_k": 120, "b12": 2.4, "folate": 400, "iron": 18,
          "calcium": 1300, "magnesium": 420, "potassium": 4700, "zinc": 11, "satfat": 20, "chol": 300}
DV_OLD = {"vit_a": 1500, "vit_c": 60, "vit_d": 10, "vit_e": 20, "vit_k": 80, "b12": 6, "folate": 400, "iron": 18,
          "calcium": 1000, "magnesium": 400, "potassium": 3500, "zinc": 15, "satfat": 20, "chol": 300}
_NAMES = [
    ("vit_a", r"vitamin\s*a\b|retinol|beta.?carotene"), ("vit_c", r"vitamin\s*c\b|ascorb"),
    ("vit_d", r"vitamin\s*d\d?\b|cholecalciferol"), ("vit_e", r"vitamin\s*e\b|tocopher"),
    ("vit_k", r"vitamin\s*k\d?\b|phylloquinone|menaquinone"), ("b12", r"b[\s-]*12|cobalamin"),
    ("folate", r"folate|folic|folacin"), ("iron", r"\biron\b"), ("calcium", r"calcium"), ("magnesium", r"magnesium"),
    ("potassium", r"potassium"), ("zinc", r"\bzinc\b"), ("satfat", r"saturated"), ("chol", r"cholesterol"),
    ("omega3", r"omega.?3|\bepa\b|\bdha\b|\bala\b|eicosapentaenoic|docosahexaenoic|linolenic|fish oil"),
]
_TO_BASE = {"g": 1e6, "mg": 1e3, "mcg": 1, "µg": 1, "ug": 1, "μg": 1}       # everything in micrograms
_PER_UNIT = {"µg": 1, "mg": 1e3, "g": 1e6}
_IU = {"vit_a": 0.3, "vit_d": 0.025, "vit_e": 0.67}                           # IU -> µg, µg, mg


def name_to_key(name):
    # "Pantothenic acid (as calcium d-pantothenate)" is not calcium: only the part before any bracket counts
    low = re.sub(r"\(.*?\)|\(.*$|\bas\b.*$|\bfrom\b.*$", " ", str(name or "").lower())
    for key, pat in _NAMES:
        if re.search(pat, low):
            return key
    return None


def amount_in_unit(key, amount, unit):
    """Convert a printed amount ("400 IU", "0.6 mcg", "2 mg") into our unit for that nutrient. None if it cannot be."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return None
    if amount < 0:
        return None
    u = str(unit or "").lower().replace(".", "").strip()
    if u.startswith("iu"):
        return round(amount * _IU[key], 2) if key in _IU else None
    u = u.split()[0] if u else ""
    if u not in _TO_BASE:
        return None
    return round(amount * _TO_BASE[u] / _PER_UNIT[INFO[key]["unit"]], 3)


def read_printed(rows, old_label=False):
    """rows: [{"name", "amount", "unit", "percent_dv"}] as read off a label -> ({key: amount}, notes).

    An amount with a unit wins. A bare percentage is turned into an amount with the label's Daily Values,
    and a note says so. Omega-3 lines (EPA, DHA, ALA, or a total) are added up, without double counting a total."""
    out, notes, o3_total, o3_parts, guessed = {}, [], None, 0.0, []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        key = name_to_key(r.get("name"))
        if not key:
            continue
        val = amount_in_unit(key, r.get("amount"), r.get("unit")) if r.get("amount") not in (None, "", 0, 0.0) else None
        if val is None:
            try:
                pct = float(r.get("percent_dv") or 0)
            except (TypeError, ValueError):
                pct = 0
            dv = (DV_OLD if old_label else DV_NEW).get(key)
            if pct > 0 and dv:
                val = round(pct / 100.0 * dv, 2)
                guessed.append(INFO[key]["label"])
            elif r.get("amount") in (0, 0.0) or pct == 0 and r.get("percent_dv") is not None:
                val = 0.0
        if val is None:
            continue
        if key == "omega3":
            if re.search(r"omega", str(r.get("name")).lower()):
                o3_total = max(o3_total or 0, val)
            else:
                o3_parts += val
        elif key not in out:
            out[key] = val
    if o3_total is not None or o3_parts:
        out["omega3"] = round(max(o3_total or 0, o3_parts), 3)
    if guessed:
        notes.append("Worked out from % Daily Value" + (" (old-style label)" if old_label else "") + ": " + ", ".join(guessed) + ".")
    return out, notes


def clean(d, hi=1e6):
    """Sanitise a {key: amount} dict coming from the app or a file: only our keys, numbers or None."""
    if not isinstance(d, dict):
        return None
    out = {}
    for k in KEYS:
        v = d.get(k)
        if v is None or v == "":
            out[k] = None
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            out[k] = None
            continue
        out[k] = None if v != v or v < 0 else round(min(v, hi), 3)
    return out if any(v is not None for v in out.values()) else None
