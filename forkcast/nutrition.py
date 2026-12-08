"""Daily targets (Mifflin-St Jeor) and validation of what the food model returns."""
import math
import re

import micros
import usda

ACTIVITY = {  # multiplier on resting burn
    "sedentary": 1.2,   # desk job, little exercise
    "light": 1.375,     # 1-3 workouts a week
    "moderate": 1.55,   # 3-5 workouts a week
    "very": 1.725,      # 6-7 workouts a week
    "athlete": 1.9,     # hard training or physical job
}
KCAL_PER_KG = 7700  # energy in a kilo of body weight

# ---------------------------------------------------------------- diet styles
# How the day's calories are shared between protein, carbs and fat. The calories themselves never change with
# the style. Protein always starts from the body-weight rule (1.6 g per kg, 2.0 when losing, 1.8 when gaining).
#   balanced       fat 27% of calories, carbs get the rest (what Forkcast always did)
#   low_carb       carbs 22% of calories and never more than 130 g; fat gets the rest
#   keto           net carbs 5% of calories, kept between 20 and 30 g; protein at most 30%; fat gets the rest (~70%)
#   mediterranean  fat 38% of calories (mostly unsaturated: saturated-fat limit 8% instead of 10%); protein at most 25%;
#                  carbs the rest (~40%); fibre goal 16 g per 1000 kcal instead of 14
#   high_carb      carbs 57% of calories; protein at most 22%; fat gets the rest (~21%)
#   high_protein   protein 0.6 g per kg more than the rule, at most 40% of calories; fat 25%; carbs the rest
#   carnivore      protein 2.4 g per kg, kept between 30% and 35% of calories (never over 3 g per kg); carbs are a
#                  ceiling of 20 g, not something to reach; fat gets the rest (~65%); no fibre goal, no sugar limit
#
# Flags a style can carry:
#   carbs_limit  carbs are a limit to stay under ("keep under 20g"), never "g left"
#   track_only   nutrients that are still counted and shown as an amount, but have no goal or limit, are never
#                "low" or "over", and are never amber or red (macro extras and vitamins-page nutrients alike)
#   track_note   a line for the vitamins page explaining the track-only nutrients
#   watch_note   a line for the vitamins page about what this way of eating tends to run low on
DIETS = {
    "balanced": {"label": "Balanced", "blurb": "A bit of everything: moderate carbs, moderate fat."},
    "low_carb": {"label": "Low-carb", "blurb": "Less bread, pasta, rice and sweets. More from fat and protein."},
    "keto": {"label": "Keto", "blurb": "Very few carbs, most calories from fat. Counts net carbs (carbs minus fibre).",
             # track only: still counted and shown as an amount, but with no limit, never "over", never amber or red
             "track_only": ("satfat", "chol"),
             "track_note": "On keto most calories come from fat, meat and eggs, so saturated fat and cholesterol are shown but not warned about."},
    "mediterranean": {"label": "Mediterranean", "blurb": "Olive oil, fish, nuts, vegetables and whole grains."},
    "high_carb": {"label": "High-carb", "blurb": "For endurance: running, cycling and long training days."},
    "high_protein": {"label": "High-protein", "blurb": "Extra protein to build or keep muscle."},
    "carnivore": {"label": "Carnivore", "blurb": "Meat, fish, eggs and some dairy. Almost no carbs.",
                  "carbs_limit": True,
                  "track_only": ("satfat", "chol", "fiber", "sugar"),
                  "watch_note": "Carnivore days are often low in vitamin C, folate and potassium. Worth keeping an eye on."},
}


def diet_key(v):
    return v if v in DIETS else "balanced"


def track_only(diet):
    """Nutrients this style only tracks: shown as an amount, never judged against a limit."""
    return tuple(DIETS[diet_key(diet)].get("track_only", ()))


def track_note(diet):
    return DIETS[diet_key(diet)].get("track_note", "")


def watch_note(diet):
    return DIETS[diet_key(diet)].get("watch_note", "")


def satfat_share(diet):
    """Saturated-fat limit as a share of calories."""
    return 0.08 if diet_key(diet) == "mediterranean" else 0.10



def compute_plan(p):
    """p: sex, age, height_cm, weight_kg, activity, goal, target_weight_kg, pace_kg_week."""
    sex = p.get("sex", "male")
    w = _num(p.get("weight_kg"), 75, 30, 300)
    h = _num(p.get("height_cm"), 175, 120, 230)
    age = _num(p.get("age"), 35, 13, 100)
    goal = p.get("goal", "maintain")
    pace = _num(p.get("pace_kg_week"), 0.5, 0.1, 1.5)
    target = _num(p.get("target_weight_kg"), w, 30, 300)

    bmr = 10 * w + 6.25 * h - 5 * age + (5 if sex == "male" else -161 if sex == "female" else -78)
    tdee = bmr * ACTIVITY.get(p.get("activity"), 1.375)
    delta = pace * KCAL_PER_KG / 7
    floor = 1500 if sex == "male" else 1200
    if goal == "lose":
        kcal = max(floor, tdee - delta)
    elif goal == "gain":
        kcal = tdee + delta
    else:
        kcal = tdee
    kcal = int(round(kcal / 10.0) * 10)

    # protein by body weight (use target weight when losing so it is not inflated); the diet style shares out the rest
    diet = diet_key(p.get("diet"))
    per_kg = {"lose": 2.0, "gain": 1.8}.get(goal, 1.6)
    ref_w = min(w, target) if goal == "lose" else w
    protein = min(per_kg * ref_w, kcal * 0.35 / 4)
    rest = lambda *grams_kcal: max(0.0, kcal - sum(grams_kcal))
    fiber, sugar = 14 * kcal / 1000.0, kcal * 0.10 / 4      # fibre is a goal to reach, sugar a limit
    if diet == "low_carb":
        carbs = min(130.0, kcal * 0.22 / 4)
        fat = rest(protein * 4, carbs * 4) / 9
        sugar = kcal * 0.06 / 4
    elif diet == "keto":
        protein = min(protein, kcal * 0.30 / 4)
        carbs = max(20.0, min(30.0, kcal * 0.05 / 4))       # net carbs: carbs minus fibre
        fat = rest(protein * 4, carbs * 4) / 9
        sugar = carbs * 0.4
    elif diet == "mediterranean":
        protein = min(protein, kcal * 0.25 / 4)
        fat = kcal * 0.38 / 9
        carbs = rest(protein * 4, fat * 9) / 4
        fiber = 16 * kcal / 1000.0
    elif diet == "high_carb":
        protein = min(protein, kcal * 0.22 / 4)
        carbs = kcal * 0.57 / 4
        fat = rest(protein * 4, carbs * 4) / 9
    elif diet == "high_protein":
        protein = min((per_kg + 0.6) * ref_w, kcal * 0.40 / 4)
        fat = kcal * 0.25 / 9
        carbs = rest(protein * 4, fat * 9) / 4
    elif diet == "carnivore":
        protein = min(max(2.4 * ref_w, kcal * 0.30 / 4), kcal * 0.35 / 4, 3.0 * w)
        carbs = 20.0                                        # a ceiling to stay under, not a number to reach
        fat = rest(protein * 4, carbs * 4) / 9
        fiber = sugar = 0.0                                 # no fibre goal and no sugar limit: amounts only
    else:                                                   # balanced: fat 27%, rest carbs
        fat = kcal * 0.27 / 9
        carbs = rest(protein * 4, fat * 9) / 4

    real_delta = abs(tdee - kcal)
    weeks = None
    if goal != "maintain" and real_delta > 20 and abs(w - target) > 0.05:
        weeks = abs(w - target) / (real_delta * 7 / KCAL_PER_KG)
    return {
        "bmr": int(round(bmr)), "tdee": int(round(tdee)),
        "kcal": kcal, "protein": int(round(protein)), "carbs": int(round(carbs)), "fat": int(round(fat)),
        # fibre: 14 g per 1000 kcal (a floor to reach). sugar: under 10% of calories. sodium: under 2300 mg.
        "fiber": int(round(fiber)), "sugar": int(round(sugar)), "sodium": 2300,
        "diet": diet, "diet_label": DIETS[diet]["label"], "net_carbs": diet == "keto",
        "carbs_limit": bool(DIETS[diet].get("carbs_limit")), "track_only": list(track_only(diet)),
        "share": {"protein": int(round(protein * 400 / kcal)), "carbs": int(round(carbs * 400 / kcal)), "fat": int(round(fat * 900 / kcal))},
        "weeks_to_goal": None if weeks is None else round(weeks, 1),
        "kg_per_week": round(real_delta * 7 / KCAL_PER_KG, 2) if goal != "maintain" else 0,
        "at_floor": goal == "lose" and kcal <= floor,
        "bmi": round(w / (h / 100) ** 2, 1),
    }


def diet_styles(p):
    """Every style worked out for the same person: what the picker shows before anything is saved."""
    out = []
    for key, d in DIETS.items():
        plan = compute_plan({**p, "diet": key})
        out.append({"key": key, "label": d["label"], "blurb": d["blurb"], "net_carbs": plan["net_carbs"], "share": plan["share"],
                    "carbs_limit": plan["carbs_limit"], "track_only": plan["track_only"],
                    **{k: plan[k] for k in ("kcal", "protein", "carbs", "fat", "fiber", "sugar", "sodium")}})
    return out


def _num(v, default, lo, hi):
    try:
        v = float(v)
        if math.isnan(v) or math.isinf(v):
            return default
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


NUTS = ("kcal", "protein", "carbs", "fat", "fiber", "sugar", "sodium")   # sodium in mg, the rest in g
_EXTRA = ("fiber", "sugar", "sodium")                                    # may be unknown (None)
_ALCOHOL = re.compile(r"\b(beer|lager|ale|wine|vodka|whisk|rum|gin|tequila|cocktail|cider|champagne|sake|liquor)", re.I)
_NOT_FOOD = {"healthscore", "dish", "items", "confidence", "plate", "fork", "knife", "spoon", "napkin", "table"}
OFFER = 0.92   # below this an entry only shares a word with the food ("burger sauce" -> "Sauce, NFS")
GOOD = 1.0     # USDA match score we accept without a second opinion from the model
CLEAR = 1.2    # at or above this (and well ahead of the runner-up) we do not ask the model at all
KEEP = 1.05    # score at which we keep the top match even if the model says "none". The small model's
               # own per-100 g numbers are wrong more often than a decent USDA match is.


def _ai_estimate(it, name, notes):
    """The model's own per-100 g numbers, sanity-checked. Fibre, sugar and sodium are unknown here."""
    p = _num(it.get("protein_per_100g"), 0, 0, 100)
    c = _num(it.get("carbs_per_100g"), 0, 0, 100)
    f = _num(it.get("fat_per_100g"), 0, 0, 100)
    k = _num(it.get("kcal_per_100g"), 0, 0, 900)
    if p + c + f > 100:  # impossible: more than 100 g of macros in 100 g of food
        s = 100 / (p + c + f)
        p, c, f = p * s, c * s, f * s
        notes.append(f"{name}: AI macros scaled down to fit 100 g")
    est = 4 * p + 4 * c + 9 * f
    if not _ALCOHOL.search(name):
        if k <= 0 and est > 0:
            k = est
        elif est > 0 and abs(k - est) / max(est, 20) > 0.3:
            notes.append(f"{name}: AI calories ({k:.0f}/100 g) did not match its macros, using {est:.0f}")
            k = est
    return {"kcal": k, "protein": p, "carbs": c, "fat": f, "fiber": None, "sugar": None, "sodium": None}


def _apply(item, per100):
    """Set an item's nutrients from per-100 g values and its grams."""
    m = item["grams"] / 100.0
    item["kcal"] = round((per100.get("kcal") or 0) * m)
    for k in ("protein", "carbs", "fat"):
        item[k] = round((per100.get(k) or 0) * m, 1)
    for k in _EXTRA:
        v = per100.get(k)
        item[k] = None if v is None else round(v * m, 0 if k == "sodium" else 1)
    # the 15 key micronutrients, where the entry has them (None = unknown, never zero)
    mi = per100.get("micro")
    item["micro"] = {k: (None if mi.get(k) is None else round(mi[k] * m, 3)) for k in micros.KEYS} if mi else None


def _match_ref(c):
    return {"fdc_id": c["fdc_id"], "description": c["description"], "dataset": c["dataset"],
            "brand": c.get("brand") or "", "liquid": bool(c.get("liquid")), "g_per_ml": c.get("g_per_ml"),
            "kcal": c["kcal"], "protein": c["protein"], "carbs": c["carbs"], "fat": c["fat"],
            "fiber": c.get("fiber"), "sugar": c.get("sugar"), "sodium": c.get("sodium"), "micro": c.get("micro")}


def normalize_analysis(raw, chooser=None):
    """Validate the model's JSON, then ground each food in the local USDA database.

    The model supplies *what* and *how much* (name, brand, cooking method, grams). Calories, macros,
    fibre, sugar and sodium come from the matched USDA entry x grams. When the model names a brand
    or chain, branded and restaurant entries are searched too. Only when there is no good match do
    we fall back to the model's own numbers, and the item is marked source="ai".

    chooser: optional callable(list of {"name","method","options"}) -> list of 1-based picks,
             used to let the LLM settle matches the fuzzy search is unsure about.

    Returns {"name", "health_score", "items": [...], "notes": [...]}; each item is
    {name, brand, method, portion, grams, qty, kcal, protein, carbs, fat, fiber, sugar, sodium, confidence,
     source ("usda"|"ai"), match (the USDA entry or None), alts (other candidates),
     ai ({kcal, protein, carbs, fat}: the model's own estimate for the same grams)}.
    Raises ValueError when the shape is unusable.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        raise ValueError("model output has no items list")
    notes, items, seen = [], [], set()
    for it in raw["items"][:20]:
        if not isinstance(it, dict):
            continue
        name = re.sub(r"[\s_]+", " ", str(it.get("name") or "")).strip().strip(".").lower()[:60]
        if not name or name.replace(" ", "") in _NOT_FOOD:
            continue
        method = re.sub(r"\s+", " ", str(it.get("cooking_method") or "")).strip().lower()[:24]
        if method in ("none", "n/a", "na", "unknown", "not applicable", "null"):
            method = ""
        brand = re.sub(r"[\s_]+", " ", str(it.get("brand") or "")).strip()[:40]
        if brand.lower() in ("none", "n/a", "na", "unknown", "generic", "null", "homemade", "no brand", "unbranded"):
            brand = ""
        grams = _num(it.get("grams"), 0, 0, 3000)
        if grams <= 0:
            notes.append(f"{name}: no weight given, assumed 100 g")
            grams = 100
        elif grams < 1:   # a pinch of pepper is not worth a line
            continue
        if (name, method) in seen:  # the model sometimes repeats itself
            continue
        seen.add((name, method))
        item = {"name": name, "brand": brand, "method": method, "portion": str(it.get("portion") or "").strip()[:40],
                "grams": round(grams), "qty": 1,
                "confidence": round(_num(it.get("confidence"), 0.5, 0, 1), 2)}
        ai100 = _ai_estimate(it, name, notes)
        _apply(item, ai100)
        item["ai"] = {k: item[k] for k in ("kcal", "protein", "carbs", "fat")}
        item["_ai100"] = ai100
        # only entries that are at least a plausible match are offered to the picker
        item["_cands"] = [c for c in usda.candidates(name, method, k=6, brand=brand) if c["score"] >= OFFER]
        items.append(item)

    # Let the LLM settle the ones the fuzzy search is not sure about.
    ask = []
    for i, item in enumerate(items):
        c = item["_cands"]
        if c and (c[0]["score"] < CLEAR or (len(c) > 1 and c[0]["score"] - c[1]["score"] < 0.04)):
            ask.append(i)
    picks = {}
    if chooser and ask:
        try:
            res = chooser([{"name": (items[i]["brand"] + " " + items[i]["name"]).strip(), "method": items[i]["method"],
                            "options": [(c["brand"] + ": " if c.get("brand") else "") + c["description"]
                                        for c in items[i]["_cands"]]} for i in ask])
            picks = {i: p for i, p in zip(ask, res) if p is not None}
        except Exception as e:  # the pick step is optional; fall back to the fuzzy ranking
            notes.append(f"USDA pick step skipped ({e})")

    for i, item in enumerate(items):
        c = item.pop("_cands")
        ai100 = item.pop("_ai100")
        chosen = None
        if c:
            p = picks.get(i)
            if p:                                   # the model picked an entry
                chosen = c[p - 1]
            elif p == 0:                            # the model says none fits: believe it only for shaky matches
                chosen = c[0] if c[0]["score"] >= KEEP else None
            else:                                   # not asked, or no answer
                chosen = c[0] if c[0]["score"] >= GOOD else None
        if chosen:
            item["liquid"], item["g_per_ml"] = bool(chosen.get("liquid")), chosen.get("g_per_ml")
        else:
            item["liquid"], item["g_per_ml"] = usda.liquid_info(item["name"])
        if item["liquid"]:
            _drink_weight(item, notes)
        if chosen:
            # A packaged or chain item has a known serving weight; trust it over a guess from the photo.
            if item["brand"] and chosen.get("serving_g"):
                _snap_to_serving(item, chosen)
            _apply(item, chosen)
            item["source"] = "usda"
            item["match"] = _match_ref(chosen)
        else:
            _apply(item, ai100)
            item["source"] = "ai"
            item["match"] = None
            item["confidence"] = min(item["confidence"], 0.5)
            notes.append(f"{item['name']}: no good USDA match, using the AI estimate")
        item["ai"] = {k: (int(round(ai100[k] * item["grams"] / 100.0)) if k == "kcal" else round(ai100[k] * item["grams"] / 100.0, 1))
                      for k in ("kcal", "protein", "carbs", "fat")}   # the model's guess, for the weight we settled on
        item["_chain"] = bool(chosen and item["brand"] and chosen.get("serving_g"))   # matched a chain or packaged product
        item["alts"] = [_match_ref(x) for x in c if not chosen or x["fdc_id"] != chosen["fdc_id"]][:4]

    dish = re.sub(r"[\s_]+", " ", str(raw.get("dish") or "")).strip()[:60]
    if not dish and items:
        dish = ", ".join(i["name"] for i in items[:3])
    items = _collapse_chain_item(dish, items, notes)
    for i in items:
        i.pop("_chain", None)
    hs = int(_num(raw.get("health_score"), 0, 0, 10)) or None
    return {"name": dish[:1].upper() + dish[1:], "health_score": hs, "items": items, "notes": notes}


def _collapse_chain_item(dish, items, notes):
    """The model sometimes lists a Big Mac as bun, patty, cheese, sauce. If the dish as a whole is a
    known chain or branded product, one entry for it (with its real serving weight) is better."""
    brands = {i["brand"].lower() for i in items if i["brand"]}
    if len(items) < 2 or len(brands) != 1 or sum(1 for i in items if i["brand"]) < 0.6 * len(items):
        return items
    brand = next(i["brand"] for i in items if i["brand"])
    c = usda.candidates(dish, None, k=5, brand=brand)
    if not c or c[0]["score"] < 1.35 or not c[0].get("serving_g"):
        return items
    top = c[0]
    # Only ingredients get combined. If the product itself is already one of the items ("big mac" next to
    # "fries"), or several items are chain products in their own right, this is a meal, not one product.
    if any(i["match"] and i["match"]["fdc_id"] == top["fdc_id"] for i in items) or sum(1 for i in items if i.get("_chain")) >= 2:
        return items
    one = {"name": dish.lower(), "brand": brand, "method": "", "portion": top.get("serving_text") or "1 serving",
           "grams": round(top["serving_g"]), "qty": 1,
           "confidence": round(sum(i["confidence"] for i in items) / len(items), 2),
           "liquid": bool(top.get("liquid")), "g_per_ml": top.get("g_per_ml"),
           "ai": {k: (int(round(sum(i["ai"][k] for i in items))) if k == "kcal" else round(sum(i["ai"][k] for i in items), 1))
                  for k in ("kcal", "protein", "carbs", "fat")}}
    _apply(one, top)
    one["source"], one["match"] = "usda", _match_ref(top)
    one["alts"] = [_match_ref(x) for x in c[1:5]]
    notes.append(f"{len(items)} parts were combined into one {brand} item")
    return [one]


# what people say when they pour a drink, in ml
_VOLUMES = (("ml", 1), ("milliliter", 1), ("millilitre", 1), ("cl", 10), ("dl", 100), ("liter", 1000), ("litre", 1000),
            ("l", 1000), ("fl oz", 29.57), ("fluid ounce", 29.57), ("oz", 29.57), ("ounce", 29.57), ("cup", 240),
            ("glass", 250), ("mug", 300), ("can", 355), ("bottle", 500), ("pint", 473), ("shot", 44), ("carton", 240),
            ("tablespoon", 15), ("tbsp", 15), ("teaspoon", 5), ("tsp", 5), ("bowl", 350), ("small", 240),
            ("medium", 350), ("large", 470))
_FRACTION = {"half": 0.5, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "quarter": 0.25}


def _drink_weight(item, notes):
    """Drinks are poured by volume, so work the weight out from what was said ("1 glass", "250 ml", "8 fl oz")
    times the drink's density (milk 1.03 g per ml, most drinks about 1). The model's own gram figure for a
    drink is kept only when it roughly agrees or no volume was mentioned."""
    text = item["portion"].lower()
    m = re.match(r"^\s*(\d+(?:\.\d+)?|\d+/\d+|half|a|an|one|two|three|quarter)?\s*(?:of an?\s+|an?\s+|x\s+)?(.*)$", text)
    num, rest = m.group(1), m.group(2)
    if num is None:
        count = 1.0
    elif "/" in num:
        a, b = num.split("/")
        count = float(a) / max(1.0, float(b))
    else:
        count = _FRACTION.get(num) or float(num)
    ml = None
    for word, each in _VOLUMES:
        if re.match(r"^(small |medium |large |tall |big |full )?" + word + r"(s|es)?\b", rest):
            ml = count * each
            break
    density = item.get("g_per_ml") or 1.0
    if ml and 5 <= ml <= 3000:
        grams = ml * density
        if abs(grams - item["grams"]) / grams > 0.25:
            notes.append(f"{item['name']}: {item['portion']} is about {ml:.0f} ml, so {grams:.0f} g (the model said {item['grams']} g)")
            item["grams"] = round(grams)
    elif item["grams"] < 30 and not re.search(r"spoon|tbsp|tsp|splash|dash|shot", text):
        item["grams"] = round(240 * density)      # a drink of a few grams is a slip: assume a cup
        notes.append(f"{item['name']}: no believable amount given, assumed 1 cup")


_SIZES = ("small", "medium", "large", "regular", "kid", "jr", "junior", "double", "grand", "tall", "venti")


def _snap_to_serving(item, chosen):
    """Replace a guessed weight with the product's real serving weight when they plausibly agree."""
    sg, grams = chosen["serving_g"], item["grams"]
    servings = chosen.get("servings") or [(chosen.get("serving_text") or "1 serving", sg)]
    said = set(re.findall(r"[a-z]+", item["portion"].lower())) & set(_SIZES)
    named = [s for s in servings if said & set(re.findall(r"[a-z]+", s[0].lower()))] if said else []
    if named:                                            # "medium fries" -> the serving labelled medium
        label, g = named[0]
    elif 0.5 * sg <= grams <= 1.6 * sg:                  # roughly one of the usual serving: use that
        label, g = chosen.get("serving_text") or "1 serving", sg
    elif re.match(r"^\s*(\d)\b(?!\s*(g|grams?|oz|ml|kg|lbs?)\b)", item["portion"].lower()):
        # "1", "2 burgers": a count of a product sold in fixed servings beats a guessed weight
        n = max(1, int(re.match(r"^\s*(\d)", item["portion"]).group(1)))
        item["grams"] = round(n * sg)
        item["portion"] = (f"{n} × " if n > 1 else "") + (chosen.get("serving_text") or "1 serving")
        return
    else:
        label, g = min(servings, key=lambda s: abs(s[1] - grams) / s[1])
        if abs(g - grams) / g > 0.3:                     # not close to any one serving: maybe several
            n = round(grams / sg)
            if n >= 2 and abs(n * sg - grams) / (n * sg) <= 0.2:
                item["grams"] = round(n * sg)
                item["portion"] = f"{n} × {chosen.get('serving_text') or 'serving'}"
            return
    item["grams"] = round(g)
    item["portion"] = label


def _opt(v, hi, nd=1):
    """An optional nutrient: None stays None (unknown)."""
    if v is None or v == "":
        return None
    return round(_num(v, 0, 0, hi), nd)


def clean_item(it):
    """Coerce an item coming back from the app (the user may have edited anything)."""
    return {
        "name": str(it.get("name") or "Food").strip()[:60] or "Food",
        "brand": str(it.get("brand") or "").strip()[:40],
        "portion": str(it.get("portion") or "").strip()[:40],
        "grams": round(_num(it.get("grams"), 0, 0, 5000), 1),
        "qty": round(_num(it.get("qty"), 1, 0, 50), 2),
        "kcal": round(_num(it.get("kcal"), 0, 0, 10000)),
        "protein": round(_num(it.get("protein"), 0, 0, 1000), 1),
        "carbs": round(_num(it.get("carbs"), 0, 0, 1000), 1),
        "fat": round(_num(it.get("fat"), 0, 0, 1000), 1),
        "fiber": _opt(it.get("fiber"), 500), "sugar": _opt(it.get("sugar"), 1000),
        "sodium": _opt(it.get("sodium"), 100000, 0),
        "confidence": None if it.get("confidence") is None else round(_num(it.get("confidence"), 0.5, 0, 1), 2),
        "source": str(it.get("source") or "manual")[:12],
        "method": str(it.get("method") or "")[:24],
        # how the amount is shown and typed: g, oz, ml, floz or cup. Weight is always stored in grams.
        "unit": it.get("unit") if it.get("unit") in ("g", "oz", "ml", "floz", "cup") else None,
        "liquid": bool(it.get("liquid")),
        "g_per_ml": None if not it.get("g_per_ml") else round(_num(it.get("g_per_ml"), 1, 0.05, 3), 3),
        "micro": micros.clean(it.get("micro")),      # the item's vitamins and minerals; None = unknown
        "match": _clean_match(it.get("match")),
        "ai": _clean_ai(it.get("ai")),
    }


def _clean_match(m):
    if not isinstance(m, dict) or not m.get("description"):
        return None
    return {"fdc_id": m.get("fdc_id"), "description": str(m["description"])[:160],
            "dataset": str(m.get("dataset") or "")[:40], "brand": str(m.get("brand") or "")[:80],
            "liquid": bool(m.get("liquid")),
            "g_per_ml": None if not m.get("g_per_ml") else round(_num(m.get("g_per_ml"), 1, 0.05, 3), 3),
            "kcal": _num(m.get("kcal"), 0, 0, 1000), "protein": _num(m.get("protein"), 0, 0, 100),
            "carbs": _num(m.get("carbs"), 0, 0, 100), "fat": _num(m.get("fat"), 0, 0, 100),
            "fiber": _opt(m.get("fiber"), 100), "sugar": _opt(m.get("sugar"), 100),
            "sodium": _opt(m.get("sodium"), 100000, 0), "micro": micros.clean(m.get("micro"))}


def _clean_ai(a):
    if not isinstance(a, dict):
        return None
    return {"kcal": round(_num(a.get("kcal"), 0, 0, 10000)), "protein": round(_num(a.get("protein"), 0, 0, 1000), 1),
            "carbs": round(_num(a.get("carbs"), 0, 0, 1000), 1), "fat": round(_num(a.get("fat"), 0, 0, 1000), 1)}


def totals(items, servings=1.0):
    t = dict.fromkeys(NUTS, 0.0)
    for it in items:
        for k in NUTS:
            t[k] += (it.get(k) or 0) * it["qty"]
    return {k: round(t[k] * servings, 0 if k in ("kcal", "sodium") else 1) for k in NUTS}


# ---------------------------------------------------------------- nutrition labels
def normalize_label(raw):
    """Validate what the model read off a Nutrition Facts label. Values are per serving.

    Returns {name, brand, serving_label, grams, servings_per_container, kcal, protein, carbs, fat,
             fiber, sugar, sodium, notes}. Raises ValueError if it does not look like a label.
    """
    if not isinstance(raw, dict):
        raise ValueError("model output is not an object")
    notes = []
    out = {
        "name": re.sub(r"\s+", " ", str(raw.get("product_name") or "")).strip()[:60],
        "brand": re.sub(r"\s+", " ", str(raw.get("brand") or "")).strip()[:40],
        "serving_label": re.sub(r"\s+", " ", str(raw.get("serving_size") or "")).strip()[:40],
        "grams": round(_num(raw.get("serving_grams"), 0, 0, 2000), 1),
        "servings_per_container": round(_num(raw.get("servings_per_container"), 0, 0, 500), 1),
        "kcal": round(_num(raw.get("calories"), 0, 0, 5000)),
        "protein": round(_num(raw.get("protein_g"), 0, 0, 500), 1),
        "carbs": round(_num(raw.get("total_carbs_g"), 0, 0, 500), 1),
        "fat": round(_num(raw.get("total_fat_g"), 0, 0, 500), 1),
        "fiber": round(_num(raw.get("fiber_g"), 0, 0, 200), 1),
        "sugar": round(_num(raw.get("total_sugars_g"), 0, 0, 500), 1),
        "sodium": round(_num(raw.get("sodium_mg"), 0, 0, 20000)),
    }
    if out["name"].lower() in ("unknown", "n/a", "none", "nutrition facts", "product"):
        out["name"] = ""
    if not (out["kcal"] or out["protein"] or out["carbs"] or out["fat"]):
        raise ValueError("no nutrition numbers were readable")
    if not out["grams"]:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(g|ml)\b", out["serving_label"], re.I)
        if m:
            out["grams"] = float(m.group(1))
    # vitamins and minerals printed on the label; a bare % Daily Value is turned into an amount
    old = _num(raw.get("calories_from_fat"), 0, 0, 5000) > 0      # only pre-2020 labels print "Calories from Fat"
    micro, mnotes = micros.read_printed(raw.get("vitamins_minerals"), old)
    if raw.get("saturated_fat_g") is not None:
        micro.setdefault("satfat", round(_num(raw.get("saturated_fat_g"), 0, 0, 500), 1))
    if raw.get("cholesterol_mg") is not None:
        micro.setdefault("chol", round(_num(raw.get("cholesterol_mg"), 0, 0, 5000)))
    out["micro"] = {k: micro.get(k) for k in micros.KEYS} if micro else None
    notes += mnotes
    est = 4 * out["protein"] + 4 * out["carbs"] + 9 * out["fat"]
    if out["kcal"] and est and abs(out["kcal"] - est) / max(out["kcal"], 40) > 0.35:
        notes.append(f"Calories ({out['kcal']}) and macros ({est:.0f} kcal worth) do not agree. Check the numbers against the label.")
    if out["fiber"] > out["carbs"] + 0.5 or out["sugar"] > out["carbs"] + 0.5:
        notes.append("Fibre or sugar is higher than total carbs. Check the numbers against the label.")
    out["notes"] = notes
    return out


# ---------------------------------------------------------------- exercise
# MET = how many times resting energy an activity burns. kcal = MET x body weight (kg) x hours.
# Values from the Compendium of Physical Activities: (light, moderate, hard).
EXERCISE = [
    ("run", "Run", (7.0, 9.8, 11.8)),
    ("walk", "Walk", (2.8, 3.8, 5.0)),
    ("weights", "Weights", (3.5, 5.0, 6.0)),
    ("cycle", "Cycling", (4.0, 6.8, 10.0)),
    ("swim", "Swim", (5.8, 7.0, 9.8)),
    ("hiit", "HIIT", (6.0, 8.0, 11.0)),
    ("yoga", "Yoga", (2.5, 3.0, 4.0)),
    ("hike", "Hike", (5.3, 6.0, 7.8)),
    ("elliptical", "Elliptical", (4.6, 5.0, 8.0)),
    ("row", "Rowing", (4.8, 7.0, 8.5)),
    ("sport", "Sport", (4.5, 6.5, 8.0)),
    ("dance", "Dance", (3.0, 5.0, 7.3)),
    ("other", "Other", (3.0, 5.0, 7.0)),
]
_EX = {k: (label, mets) for k, label, mets in EXERCISE}
INTENSITY = ("light", "moderate", "hard")


def exercise_kcal(kind, intensity, minutes, weight_kg, met=None):
    """-> (kcal, met used)."""
    if met is None:
        mets = _EX.get(kind, _EX["other"])[1]
        met = mets[INTENSITY.index(intensity) if intensity in INTENSITY else 1]
    met = _num(met, 5, 1, 20)
    return int(round(met * _num(weight_kg, 75, 30, 300) * _num(minutes, 0, 0, 1440) / 60.0)), met


def normalize_exercises(raw, weight_kg):
    """Validate the model's reading of "ran 5k in 30 minutes then lifted for 20"."""
    if not isinstance(raw, dict) or not isinstance(raw.get("activities"), list):
        raise ValueError("model output has no activities list")
    out = []
    for a in raw["activities"][:8]:
        if not isinstance(a, dict):
            continue
        name = re.sub(r"\s+", " ", str(a.get("name") or "")).strip()[:40]
        minutes = _num(a.get("minutes"), 0, 0, 1440)
        if not name or minutes <= 0:
            continue
        kind = str(a.get("kind") or "other").lower()
        if kind not in _EX:
            kind = "other"
        intensity = str(a.get("intensity") or "moderate").lower()
        if intensity not in INTENSITY:
            intensity = "moderate"
        kcal, met = exercise_kcal(kind, intensity, minutes, weight_kg)
        out.append({"name": name[:1].upper() + name[1:], "kind": kind, "intensity": intensity,
                    "minutes": round(minutes), "met": met, "kcal": kcal})
    return out


def steps_kcal(steps, height_cm, weight_kg):
    """Extra energy from walking, on top of resting: about 0.5 kcal per kg per km."""
    km = _num(steps, 0, 0, 200000) * _num(height_cm, 175, 120, 230) * 0.414 / 100000.0
    return int(round(0.5 * _num(weight_kg, 75, 30, 300) * km))


def normalize_supplement(raw):
    """Validate what the model read off a Supplement Facts panel.
    -> {name, brand, serving_label, micro: {key: amount per serving}, other: [{name, amount, unit}], notes}"""
    if not isinstance(raw, dict) or not isinstance(raw.get("ingredients"), list):
        raise ValueError("no ingredient list was readable")
    micro, notes = micros.read_printed(raw["ingredients"])
    other = []
    for r in raw["ingredients"][:60]:
        if not isinstance(r, dict) or micros.name_to_key(r.get("name")):
            continue
        if re.match(r"\s*(calories|total|includes|protein|sodium|sugars?|dietary fiber|trans|carbohydrate)", str(r.get("name") or ""), re.I):
            continue    # the food-style lines some supplement panels carry
        name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:50]
        amt = _num(r.get("amount"), 0, 0, 1e7)
        if name and amt:
            other.append({"name": name, "amount": round(amt, 3), "unit": str(r.get("unit") or "").strip()[:8]})
    if not micro and not other:
        raise ValueError("no amounts were readable")
    return {"name": re.sub(r"\s+", " ", str(raw.get("product_name") or "")).strip()[:60],
            "brand": re.sub(r"\s+", " ", str(raw.get("brand") or "")).strip()[:40],
            "serving_label": re.sub(r"\s+", " ", str(raw.get("serving_size") or "")).strip()[:40],
            "micro": {k: micro.get(k) for k in micros.KEYS}, "other": other, "notes": notes}
