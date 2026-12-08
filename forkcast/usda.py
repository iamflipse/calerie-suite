"""Local USDA FoodData Central lookup (data/usda/usda.db, built by tools/build_usda.py).

    search("greek yogurt")                 -> ranked foods with serving sizes, for the search screen
    candidates("fried egg", method=None)   -> ranked foods with a 0-1 score, for matching model output
    get(fdc_id)                            -> one food with its servings
"""
import os
import re
import sqlite3
import threading

import micros

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "usda", "usda.db")
BDB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "usda", "branded.db")   # optional
LABEL = {"foundation": "USDA Foundation", "sr": "USDA SR Legacy", "fndds": "USDA Survey (FNDDS)"}
_local = threading.local()


def available():
    return os.path.exists(DB)


def _db():
    if not getattr(_local, "db", None):
        _local.db = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)
        _local.db.row_factory = sqlite3.Row
    return _local.db


STOP = {"a", "an", "the", "of", "with", "and", "in", "on", "fresh", "sliced", "slice", "slices", "diced",
        "chopped", "large", "small", "medium", "piece", "pieces", "homemade", "style", "regular", "organic",
        "some", "side", "serving", "portion", "half", "halves", "cubes", "cubed", "shredded", "ripe", "for",
        "or", "to", "as", "by", "from", "plain", "simple", "thin", "thick", "mixed", "assorted", "leaves",
        "leaf", "strips", "chunks", "wedges", "wedge", "seared", "pan", "crispy", "melted", "smashed",
        "cup", "bowl", "plate", "glass", "side", "up", "brioche", "baby", "based", "kernels",
        "extra", "virgin", "lightly", "freshly", "double", "single", "juicy", "tender", "hot", "cold", "warm"}

# everyday words -> the words USDA uses. Space separates words, | separates alternatives.
# Value: (replacement, head noun alternatives or None)
ALIAS = {
    "toast": ("bread toasted|toast", "bread"),
    "fries": ("potato french fries|fry", "potato"),
    "bun": ("roll|bun hamburger", "roll|bun"),
    "patty": ("beef ground patty", "beef"),
    "mayo": ("mayonnaise", "mayonnaise"),
    "soda": ("soft drink cola", "soft"),
    "cola": ("soft drink cola", "soft"),
    "donut": ("doughnut", "doughnut"),
    "coriander": ("cilantro|coriander leaves", "cilantro|coriander"),
    "cilantro": ("cilantro|coriander leaves", "cilantro|coriander"),
    "parsley": ("parsley fresh|raw", "parsley"),
    "vinaigrette": ("vinaigrette|vinegar dressing", "dressing"),
    "lox": ("salmon smoked", "salmon"),
    "coke": ("soft drink cola", "soft"),
    "prawn": ("shrimp", "shrimp"),
    "aubergine": ("eggplant", "eggplant"),
    "courgette": ("zucchini|squash", "zucchini|squash"),
    "crisps": ("potato chips", "potato"),
    "yoghurt": ("yogurt", "yogurt"),
    "wholemeal": ("whole wheat", None),
    "wholegrain": ("whole wheat", None),
    "wholewheat": ("whole wheat", None),
    "multigrain": ("multigrain|wheat", None),
    "scallion": ("onion green|scallion", "onion"),
    "capsicum": ("pepper sweet", "pepper"),
    "steak": ("beef steak", "beef"),
    "sirloin": ("beef sirloin", "beef"),
    "ribeye": ("beef ribeye", "beef"),
    "mince": ("beef ground", "beef"),
    "penne": ("pasta", "pasta"),
    "fusilli": ("pasta", "pasta"),
    "macaroni": ("pasta|macaroni", "pasta|macaroni"),
    "spaghetti": ("pasta|spaghetti", "pasta|spaghetti"),
    "noodle": ("noodle|pasta", "noodle|pasta"),
    "sweetcorn": ("corn", "corn"),
    "gherkin": ("pickle", "pickle"),
    "porridge": ("oatmeal", "oatmeal"),
    "omelette": ("omelet", "omelet|egg"),
    "ketchup": ("ketchup|catsup", "ketchup|catsup"),
    "bbq": ("barbecue", None),
    "greens": ("lettuce|green", "lettuce|green"),
    "sunny": ("fried", None),
    "up": ("", None),
    "soda water": ("carbonated water", "water"),
    "chips": ("chips|fries", None),
    "fillet": ("", None),
    "filet": ("", None),
    "breast": ("breast", "chicken|turkey|breast"),
}
PHRASES = {  # fixed before splitting into words
    "whole wheat": "wholewheat", "whole grain": "wholewheat", "whole-wheat": "wholewheat",
    "whole-grain": "wholewheat", "bell pepper": "sweet pepper", "bell peppers": "sweet peppers",
    "green onion": "scallion", "green onions": "scallion", "spring onion": "scallion",
    "spring onions": "scallion", "scallions": "scallion",
    "burger patty": "patty", "beef patty": "patty", "hamburger patty": "patty", "beef patties": "patty",
    "burger bun": "bun", "hamburger bun": "bun", "brioche bun": "bun", "sesame bun": "bun",
    "sesame seed bun": "bun", "french fries": "fries", "hard boiled": "boiled", "hard-boiled": "boiled",
    "soft boiled": "boiled", "sweet corn": "sweetcorn", "cherry tomatoes": "tomatoes",
    "cherry tomato": "tomato", "purple cabbage": "red cabbage", "sunny side up": "fried",
    "sunny-side-up": "fried", "pan fried": "fried", "pan-fried": "fried", "stir fried": "fried",
    "stir-fried": "fried", "deep fried": "fried", "sauteed": "cooked", "sautéed": "cooked",
    "steamed": "cooked", "wilted": "cooked", "roast ": "roasted ", "barbecued": "grilled",
    "prawns": "prawn", "gherkins": "gherkin", "noodles": "noodle",
}
# words in a USDA description that mean "not what is on a plate" unless the user typed them
OFFPUTTING = {"babyfood", "infant", "formula", "dry", "uncooked", "unprepared", "dehydrated", "powder", "flour",
              "mix", "frozen", "canned", "concentrate", "imitation", "substitute", "dried", "condensed",
              "school", "pet", "alaska", "native", "pickled", "juice", "syrup", "candied", "baby", "meatless",
              "vegetarian", "vegan", "light", "reduced", "free", "low", "nonfat", "lowfat", "diet", "lite",
              "sprouted", "creamed", "stuffed", "breaded", "battered", "spice"}
# words that add no meaning to a description
NEUTRAL = {"ns", "nfs", "as", "to", "all", "varieties", "variety", "commercial", "commercially", "prepared",
           "type", "no", "added", "fat", "with", "or", "and", "from", "the", "of", "in", "not", "further",
           "specified", "a", "include", "usda", "commodity", "year", "round", "average", "grade", "regular",
           "plain", "whole", "salt", "without", "unsalted", "salted", "enriched", "store", "bought", "fresh",
           "home", "recipe", "made", "only", "eaten", "peel", "skin", "skinless", "boneless", "meat", "lean",
           "separable", "trimmed", "choice", "select", "large", "medium", "small", "mature", "seed",
           "food", "fast", "other", "raw", "form", "method", "cooking", "restaurant", "ripe", "edible",
           "portion", "crust", "thick", "thin", "milk", "full", "part"}
# in the first part of a USDA name only these are harmless; anything else there names a different food
FIRST_OK = {"ns", "nfs", "as", "to", "or", "and", "with", "of", "the", "whole", "raw", "fresh", "plain"}
# USDA puts a class word first for these: "Fish, salmon, grilled", "Cheese, cheddar", "Nuts, almonds"
CLASS_WORDS = {"fish", "cheese", "nut", "seed", "spice", "oil", "bean", "cereal", "candy", "snack", "beverage",
               "sauce", "soup", "bread", "roll", "pork", "beef", "lamb", "game", "crustacean", "mollusk", "fruit",
               "vegetable", "seaweed", "syrup", "pasta", "juice", "coffee", "tea", "pepper", "squash", "lettuce",
               "cabbage", "mushroom", "onion", "tomato", "potato", "melon", "berry", "cracker", "cookie",
               "cake", "pie", "wine", "vinegar", "margarine", "salad", "dressing", "noodle", "rice", "egg",
               "milk", "cream", "yogurt", "bagel", "muffin", "tortilla", "sausage", "ham", "turkey", "chicken"}
COOKED_WORDS = {"cooked", "fried", "baked", "grilled", "broiled", "roasted", "boiled", "steamed", "toasted",
                "scrambled", "poached", "braised", "stewed", "sauteed", "smoked", "microwaved", "heated"}
# foods that are never eaten raw on a plate: "raw" in the USDA name is a mismatch
NEEDS_COOKING = {"chicken", "beef", "pork", "turkey", "lamb", "egg", "rice", "pasta", "potato", "salmon",
                 "fish", "shrimp", "bacon", "sausage", "lentil", "bean", "quinoa", "noodle", "steak",
                 "cod", "tilapia", "duck", "couscou", "spaghetti", "patty", "macaroni", "edamame", "soybean", "oatmeal"}


def _stem(w):
    if len(w) > 3 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("oes"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss") and not w.endswith("us"):
        return w[:-1]
    return w


def _words(text):
    return [_stem(w) for w in re.findall(r"[a-z]+", text.lower())]


def _alts(spec):
    return [frozenset(_stem(a) for a in g.split("|")) for g in spec.split()]


def _method_words(method, groups):
    """Cooking-method words that are not already part of the name. A bonus when matched, never required."""
    if not method:
        return set()
    m = " " + re.sub(r"[^a-zé -]", " ", method.lower()) + " "
    for k, v in PHRASES.items():
        m = m.replace(" " + k.strip() + " ", " " + v.strip() + " ")
    have = set().union(*groups) if groups else set()
    return {w for w in re.findall(r"[a-z]+", m) if w in COOKED_WORDS and w not in have}


def parse(name):
    """-> (groups, head). groups: one set of acceptable words per idea in the name.
    head: the words for what the food *is* (usually the last word: "fried egg" -> egg)."""
    s = " " + re.sub(r"[^a-zé -]", " ", name.lower()) + " "
    for k, v in PHRASES.items():
        s = s.replace(" " + k.strip() + " ", " " + v.strip() + " ")
    raw = [w for w in re.findall(r"[a-z]+", s) if w not in STOP]
    groups, head = [], None
    for i, w in enumerate(raw):
        last = i == len(raw) - 1
        a = ALIAS.get(w) or ALIAS.get(_stem(w))
        if a:
            gs = _alts(a[0])
            for g in gs:
                if g not in groups:
                    groups.append(g)
            if a[1]:
                if last or head is None:
                    head = frozenset(_stem(x) for x in a[1].split("|"))
            elif last and gs:
                head = gs[-1]
            elif last and groups:
                head = groups[-1]
        else:
            g = frozenset([_stem(w)])
            if g not in groups:
                groups.append(g)
            if last:
                head = g
    return groups, head


def _micro(r):
    """The 15 key micronutrients per 100 g; None where USDA (or the label) does not give one."""
    keys = r.keys()
    return {k: (None if k not in keys or r[k] is None else round(r[k], 3)) for k in micros.KEYS}


def _row(r, portions=False):
    d = {"fdc_id": r["fdc_id"], "description": r["description"], "dataset": LABEL.get(r["dataset"], r["dataset"]),
         "category": r["category"], "brand": "",
         "kcal": r["kcal"], "protein": round(r["protein"], 1), "carbs": round(r["carbs"], 1),
         "fat": round(r["fat"], 1), "fiber": r["fiber"], "sugar": r["sugar"], "sodium": r["sodium"]}
    d["micro"] = _micro(r)
    raw = [(p["label"], p["grams"]) for p in _db().execute(
        "SELECT label, grams FROM portion WHERE fdc_id=? ORDER BY rowid LIMIT 40", (r["fdc_id"],))
        if not _JUNK.search(p["label"])]
    d["liquid"], d["g_per_ml"] = liquid_info(r["description"], r["category"], raw)
    if portions:
        d["portions"] = tidy_portions(raw, d["liquid"], r["kcal"])
    return d


# ---------------------------------------------------------------- portions and liquids
ML_FL_OZ, ML_CUP = 29.5735, 236.588
# survey bookkeeping rows that are not something a person eats ("Guideline amount per fl oz of beverage" = 2.5 g)
_JUNK = re.compile(r"guideline|quantity not specified|school|cubic inch|surface inch|linear inch|\byields?\b|topping per|"
                   r"calorie package|child/senior|\(with ice\)|any size|\bNS as to\b", re.I)
_VOL = re.compile(r"\b(cups?|fl\.? ?oz|fluid ounces?|tablespoons?|tbsp|teaspoons?|tsp|quarts?|pints?|liters?|ml)\b", re.I)
_PACK = re.compile(r"\b(package|packet|pouch|bag|box|carton|container|can|bottle|jar|tub|order|serving)\b", re.I)
_LIQUID_WORD = re.compile(
    r"\b(milk|juice|drink|soda|cola|coffee|espresso|latte|cappuccino|tea|water|beer|wine|smoothie|shake|soup|broth|"
    r"stock|bouillon|oil|lemonade|limeade|cocktail|liquor|vodka|whiskey|rum|gin|tequila|beverage|kefir|cider|punch|"
    r"nectar|eggnog|kombucha|vinegar|buttermilk|cocoa|frappuccino|horchata|sake|champagne|lager|ale)s?\b", re.I)
# never a liquid, whatever it is measured in
_NOT_LIQUID = re.compile(r"\b(powder|powdered|dry|dried|mix|instant|leaves|leaf|grounds|beans?|solids|granules|"
                         r"concentrate|frozen|ice cream|sherbet|popsicle|ice pop|gelatin|pudding|custard|yogurt)\b", re.I)
# a liquid word in the name that does not make it a drink: milk *chocolate*, *butter*milk biscuit, tea *cake*
_NOT_DRINK = re.compile(r"\b(cheese|chocolate|bar|bars|cereal|bread|cake|cookie|candy|bag|bags|crackers?|biscuits?|pie|"
                        r"toast|butter|rolls?|muffin|pancake|fudge|caramel|chestnuts?|crisps?|chips?)\b", re.I)


def liquid_info(description, category="", portions=()):
    """-> (is it a liquid, grams per ml or None).

    A food is a liquid if USDA measures it in fluid ounces, or its name says so (milk, juice, soup,
    oil...) and nothing in the name says otherwise (milk *powder*, milk *chocolate*). The density
    comes from its own "1 fl oz" or "1 cup" weight when there is one, so a cup of honey or a cup of
    rice converts correctly too; that is why solids can have a grams-per-ml as well.
    """
    floz = next((g for l, g in portions if re.match(r"^\s*1 fl\.? ?oz\b", l, re.I) and "with ice" not in l.lower() and g > 0), None)
    cup = next((g for l, g in portions if re.match(r"^\s*1(\.0)? cup\b", l, re.I) and g > 0), None)
    head = description.split(",")[0] + " " + (category or "")
    solid_word = bool(_NOT_LIQUID.search(description))
    named = bool(_LIQUID_WORD.search(head)) and not solid_word and not _NOT_DRINK.search(description.split(",")[0])
    liquid = bool(floz and not solid_word) or named
    if floz:
        density = floz / ML_FL_OZ
    elif cup:
        density = cup / ML_CUP
    elif liquid:
        low = description.lower()
        density = 1.03 if "milk" in low else 0.92 if re.search(r"\boil\b", low) else 1.0
    else:
        density = None
    return liquid, (round(density, 3) if density else None)


def tidy_portions(raw, liquid, kcal=0, limit=8):
    """Household servings in a sensible order, without the survey's bookkeeping rows.
    The first one is what the app uses as the default amount, so it must be an ordinary serving:
    a cup of milk, one egg, a slice of bread, but a tablespoon (not a cup) of oil, honey or peanut butter."""
    rich = (kcal or 0) >= 250       # calorie-dense: nobody eats it by the cup
    seen, rows = set(), []
    for i, (label, grams) in enumerate(raw):
        if not grams or grams <= 0 or _JUNK.search(label):
            continue
        label = re.sub(r"\s*\((NFS|no ice)\)|,\s*NFS\b", "", label).strip()
        key = re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        low = label.lower()
        vol, pack = _VOL.search(low), _PACK.search(low)
        spoon = "tablespoon" in low or "tbsp" in low
        if liquid:      # a cup, then fluid ounces, then glasses and cans, then spoons
            rank = (0 if low.startswith("1 cup") else 1 if re.match(r"1 fl\.? ?oz", low) else
                    2 if re.search(r"drink|glass|mug|shot|pint|quart", low) else 3 if pack else
                    4 if spoon else 5 if "teaspoon" in low or "tsp" in low else 6)
            if rich:    # oil, cream, syrup: spoon first, cup last
                rank = -1 if spoon else 5.5 if low.startswith("1 cup") else rank
        else:           # "1 medium", "1 slice", "1 egg" first; then cups and spoons; a single chip or nut last
            natural = not vol and not pack and not re.search(r"\boz\b|ounce|pound|\blb\b|gram", low)
            rank = ((0 if re.search(r"medium|regular", low) else 1) if natural and grams >= 15 else
                    2 if low.startswith("1 cup") else 3 if spoon else
                    4 if re.search(r"\boz\b|ounce", low) else 5 if vol else 6 if pack else 7)
            if rich and low.startswith("1 cup"):
                rank = 4.5   # nuts, honey, peanut butter: an ounce or a spoon before a cup
        rows.append((rank, i, {"label": label, "grams": grams}))
    if liquid and not rich and not any(r[2]["label"].lower().startswith("1 cup") for r in rows):
        floz = next((r[2]["grams"] for r in rows if re.match(r"1 fl\.? ?oz", r[2]["label"].lower())), None)
        if floz:        # USDA lists juice and soda by the fluid ounce only; a cup is the everyday default
            rows.append((0, -1, {"label": "1 cup", "grams": round(floz * 8, 1)}))
    rows.sort(key=lambda x: (x[0], x[1]))
    return [r[2] for r in rows[:limit]]


def get(fdc_id):
    r = _db().execute("SELECT * FROM food WHERE fdc_id=?", (int(fdc_id),)).fetchone()
    return _row(r, True) if r else None


def _is_brand(seg):
    """USDA writes chains in capitals as the first part: "McDONALD'S, BIG MAC", "BURGER KING, WHOPPER"."""
    letters = [c for c in seg if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.6 * len(letters)


_CHAIN = re.compile(r"\((McDonalds|Burger King|Wendys|Subway|KFC|Taco Bell|Pizza Hut|Dominos|Starbucks|Chick-fil-A|"
                    r"Chipotle|Panera|Dunkin|Arbys|Popeyes|Sonic|Dairy Queen|Jack in the Box|Papa Johns|Little Caesars)", re.I)


def _score(groups, head, r, mwords=frozenset(), btoks=frozenset()):
    desc = r["description"]
    dw = _words(desc)
    dset = set(dw)
    alltoks = set().union(*groups) | btoks
    hits = sum(1 for g in groups if g & dset)
    if not hits:
        return 0.0
    cov = hits / len(groups)
    s = cov
    segs = desc.split(",")
    first = _words(segs[0])
    second = _words(segs[1]) if len(segs) > 1 else []
    generic_first = False
    first_brand = _is_brand(segs[0]) and len(segs) > 1
    if head:
        if first_brand and head & set(second):
            s += 0.24            # "McDONALD'S, BIG MAC": the food is named in the second part
            generic_first = True
        elif head & set(first):
            s += 0.30 if first and first[0] in head else 0.24
        elif len(first) == 1 and first[0] in CLASS_WORDS and head & set(second):
            s += 0.24            # "Fish, salmon, grilled" / "Nuts, almonds"
            generic_first = True
        elif head & dset:
            s += 0.05
        else:
            s -= 0.35
    # words we did not ask for. In the first segment they usually mean a different food
    # ("Salmon salad", "Banana split", "Peanut butter sandwich").
    skip = alltoks | NEUTRAL | COOKED_WORDS
    fx = [w for w in first if w not in alltoks and w not in FIRST_OK and w not in COOKED_WORDS]
    if generic_first:
        fx = []
    ox = [w for seg in segs[1:] for w in _words(seg) if w not in skip]
    s -= min(0.36, 0.16 * len(fx)) + min(0.3, 0.045 * len(ox))
    s -= 0.22 * len((dset & OFFPUTTING) - alltoks)
    # cooked or raw?
    qcook = (alltoks & COOKED_WORDS) | mwords
    dcook = dset & COOKED_WORDS
    if mwords & dset:
        s += 0.10   # same cooking method as the model saw
    elif mwords and dcook - {"cooked"}:
        s -= 0.05   # a different, specific method
    if (alltoks | (head or set())) & NEEDS_COOKING:
        if "raw" in dset:
            s -= 0.22
        elif not qcook:  # no method given: prefer USDA's generic "cooked" over a specific method
            s += 0.05 if "cooked" in dset else (-0.03 if dcook else 0)
        elif dcook:
            s += 0.03
    elif not qcook:
        if "raw" in dset:
            s += 0.05
        elif dcook:
            s -= 0.10
    branded = first_brand or bool(re.search(r"\b[A-Z][A-Z'&.-]{3,}\b", desc)) or bool(_CHAIN.search(desc))
    if branded:
        if btoks and btoks & dset:
            s += 0.30   # the brand or chain the model named
        elif not (first_brand and alltoks & set(first)):
            s -= 0.25   # a brand nobody asked for
    elif btoks:
        s -= 0.05       # a brand was named; a generic entry is second best
    if segs[0].strip() in ("Restaurant", "Fast foods", "Fast Foods") and not btoks:
        s -= 0.1
    if ("nfs" in dset or "ns" in dset) and cov >= 0.99:
        s += 0.06  # "not further specified" = USDA's own generic default
    if "white" in dset and head and head & {"bread", "rice", "roll"} and "white" not in alltoks:
        s += 0.05  # the everyday default
    if "80%" in desc or "85%" in desc:
        s += 0.02  # the usual ground beef
    s += {"fndds": 0.04, "foundation": 0.03}.get(r["dataset"], 0)
    s -= min(0.08, len(desc) / 1500.0)
    return s


# dishes where the generic USDA entry is a fair stand-in for any variety of it
DISH_HEADS = {"pizza", "burger", "hamburger", "cheeseburger", "burrito", "taco", "sushi", "lasagna", "sandwich",
              "wrap", "omelet", "pancake", "waffle", "muffin", "cake", "pie", "cookie", "doughnut", "bagel",
              "croissant", "quesadilla", "ramen", "dumpling", "nacho", "brownie", "cheesecake"}


_BRAND_STOP = {"s", "the", "inc", "co", "company", "restaurant", "and", "brand", "foods", "food", "llc", "corp"}


def _brand_tokens(brand):
    return frozenset(w for w in _words(brand or "") if w not in _BRAND_STOP and len(w) > 1)


def candidates(name, method=None, k=8, _fallback=True, brand=None):
    """Ranked USDA entries for a food name. Each has "score": about 1.2+ is a clean match, under 0.95 is shaky.
    brand: a brand or restaurant chain the food belongs to ("McDonald's"); chain and branded entries then
    rank first, and each such entry carries its real serving weight in "serving_g"."""
    if not available():
        return []
    groups, head = parse(name)
    if not groups:
        return []
    btoks = _brand_tokens(brand)
    groups = [g for g in groups if not g <= btoks] or groups   # "mcdonald's big mac" -> big mac
    mwords = _method_words(method, groups)
    plain = None
    if btoks:
        plain = [frozenset([_stem(w)]) for w in re.findall(r"[a-z]+", name.lower())
                 if w not in STOP and _stem(w) not in btoks and w != "s"] or None
    toks = sorted(set().union(*groups) | btoks | (set().union(*plain) if plain else set()))
    q = " OR ".join('"%s"' % t for t in toks)
    rows = _db().execute(
        "SELECT f.* FROM food_fts JOIN food f ON f.fdc_id = food_fts.rowid "
        "WHERE food_fts MATCH ? ORDER BY bm25(food_fts) LIMIT 600", (q,)).fetchall()
    if head:  # make sure plain entries for the head noun are in the pool even if bm25 buried them
        rows += _db().execute(
            "SELECT f.* FROM food_fts JOIN food f ON f.fdc_id = food_fts.rowid "
            "WHERE food_fts MATCH ? ORDER BY length(f.description) LIMIT 400",
            (" OR ".join('"%s"' % t for t in head),)).fetchall()
    seen, scored = set(), []
    for r in rows:
        if r["fdc_id"] in seen:
            continue
        seen.add(r["fdc_id"])
        sc = _score(groups, head, r, mwords, btoks)
        if plain:   # chains use everyday words ("McDONALD'S, french fries"), so try the name as typed too
            sc = max(sc, _score(plain, plain[-1], r, mwords, btoks))
        if sc > 0.2:
            scored.append((sc, r))
    scored.sort(key=lambda x: (-x[0], len(x[1]["description"])))
    out = []
    for sc, r in scored[:k]:
        d = _row(r)
        d["score"] = round(sc, 3)
        if _is_brand(r["description"].split(",")[0]) or _CHAIN.search(r["description"]) \
                or r["category"] in ("Fast Foods", "Restaurant Foods"):
            ps = _db().execute("SELECT label, grams FROM portion WHERE fdc_id=? ORDER BY rowid LIMIT 8",
                               (r["fdc_id"],)).fetchall()
            if ps:   # a chain item is sold in fixed servings; default to the one named like the food
                want = set().union(*groups)
                p = max(ps, key=lambda x: len(want & set(_words(x["label"]))))
                d["serving_g"], d["serving_text"] = p["grams"], p["label"]
                d["servings"] = [(x["label"], x["grams"]) for x in ps if not _JUNK.search(x["label"])]
        out.append(d)
    if btoks and _fallback:   # packaged products of that brand
        out = sorted(out + _branded_candidates(groups, btoks, 4), key=lambda d: -d["score"])[:k]
    # "bbq chicken pizza" has no entry of its own, but it is still a pizza: offer the generic
    # entries for the dish (marked down a little, so the caller asks for a second opinion).
    if _fallback and head and head & DISH_HEADS and (not out or out[0]["score"] < 0.92):
        generic = candidates(sorted(head & DISH_HEADS)[0], method, k=3, _fallback=False)
        for g in generic:
            g["score"] = round(g["score"] - 0.2, 3)
        keep = [g for g in generic if g["score"] >= 0.92]
        ids = {g["fdc_id"] for g in keep}
        out = (keep + [o for o in out if o["fdc_id"] not in ids])[:k]
    return out


def search(q, limit=25):
    """For the search screen: same ranking, with household servings attached."""
    out = []
    for c in candidates(q, k=limit):
        r = _db().execute("SELECT * FROM food WHERE fdc_id=?", (c["fdc_id"],)).fetchone()
        d = _row(r, True)
        d["score"] = c["score"]
        out.append(d)
    return out


# ---------------------------------------------------------------- branded products (optional second database)
def branded_available():
    return os.path.exists(BDB)


def _bdb():
    if not getattr(_local, "bdb", None):
        _local.bdb = sqlite3.connect("file:" + BDB + "?mode=ro", uri=True)
        _local.bdb.row_factory = sqlite3.Row
    return _local.bdb


def _nice(text):
    """The branded file shouts: "GREEK YOGURT, BLUEBERRY" -> "Greek Yogurt, Blueberry"."""
    return text.title().replace("'S", "'s") if text.isupper() else text


def _branded_row(r):
    grams = r["serving_g"] if (r["serving_unit"] or "") in ("g", "grm", "ml", "mlt") and r["serving_g"] else None
    text = (r["serving_text"] or "").strip()
    if not text or text.lower() in ("amount per serving", "serving"):
        text = "1 serving"
    brand = _nice(r["brand"] or "")
    if " · " in brand:   # "CHOBANI · Chobani, Inc." says the same thing twice
        a, b = brand.split(" · ", 1)
        if a.split()[0].lower().strip(",.'") == b.split()[0].lower().strip(",.'"):
            brand = a
    in_ml = (r["serving_unit"] or "") in ("ml", "mlt")    # then the nutrients are per 100 ml, so 1 ml counts as 1 g
    d = {"fdc_id": r["fdc_id"], "description": _nice(r["description"]), "dataset": "USDA Branded",
         "brand": brand, "category": r["category"], "liquid": in_ml, "g_per_ml": 1.0 if in_ml else None,
         "kcal": r["kcal"], "protein": round(r["protein"], 1), "carbs": round(r["carbs"], 1),
         "fat": round(r["fat"], 1), "fiber": r["fiber"], "sugar": r["sugar"], "sodium": r["sodium"],
         "portions": [{"label": _nice(text), "grams": grams}] if grams else [], "micro": _micro(r)}
    if grams:
        d["serving_g"], d["serving_text"] = grams, _nice(text)
    return d


def _fts_words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 1 and w not in ("the", "and", "of", "with")]


def branded_search(q, limit=15):
    """Packaged products by name and/or brand ("chobani greek yogurt")."""
    words = _fts_words(q)
    if not words or not branded_available():
        return []
    try:
        rows = _bdb().execute(
            "SELECT b.* FROM branded_fts JOIN branded b ON b.fdc_id = branded_fts.rowid "
            "WHERE branded_fts MATCH ? ORDER BY bm25(branded_fts, 1.0, 0.7) LIMIT 80",
            (" AND ".join('"%s"' % w for w in words[:8]),)).fetchall()
    except sqlite3.OperationalError:
        return []
    qs = set(_words(q))
    def key(r):   # fewest words we did not ask for first; then shortest
        extra = [w for w in _words(r["description"]) if w not in qs]
        return (len(extra), len(r["description"]))
    seen, out = set(), []
    for r in sorted(rows, key=key):
        k = (r["description"].lower(), (r["brand"] or "").lower())
        if k in seen:
            continue
        seen.add(k)
        out.append(_branded_row(r))
        if len(out) >= limit:
            break
    return out


def _branded_candidates(groups, btoks, k):
    """Branded entries for a food the model tied to a brand. Scored on the same scale as candidates()."""
    if not branded_available():
        return []
    toks = sorted(set().union(*groups))
    q = "(" + " OR ".join('"%s"' % t for t in toks) + ") AND (" + " OR ".join('"%s"' % t for t in btoks) + ")"
    try:
        rows = _bdb().execute(
            "SELECT b.* FROM branded_fts JOIN branded b ON b.fdc_id = branded_fts.rowid "
            "WHERE branded_fts MATCH ? ORDER BY bm25(branded_fts, 1.0, 0.7) LIMIT 60", (q,)).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for r in rows:
        dset = set(_words(r["description"]))
        bset = set(_words(r["brand"] or "")) | dset
        if not btoks & bset:
            continue
        cov = sum(1 for g in groups if g & dset) / len(groups)
        extra = [w for w in dset if w not in set().union(*groups) and w not in btoks and w not in NEUTRAL]
        sc = cov + 0.28 - min(0.3, 0.05 * len(extra)) - min(0.08, len(r["description"]) / 1500.0)
        if sc > 0.6:
            d = _branded_row(r)
            d["score"] = round(sc, 3)
            out.append(d)
    out.sort(key=lambda d: -d["score"])
    return out[:k]


def branded_by_gtin(code):
    """Look a barcode up in the branded file (it stores UPC/EAN without leading zeros)."""
    if not branded_available():
        return None
    r = _bdb().execute("SELECT * FROM branded WHERE gtin=? LIMIT 1", (str(code).lstrip("0"),)).fetchone()
    return _branded_row(r) if r else None


def get_any(fdc_id):
    return get(fdc_id) or (_branded_get(fdc_id) if branded_available() else None)


def _branded_get(fdc_id):
    r = _bdb().execute("SELECT * FROM branded WHERE fdc_id=?", (int(fdc_id),)).fetchone()
    return _branded_row(r) if r else None


def stats():
    if not available():
        return {"available": False}
    n = _db().execute("SELECT dataset, count(*) c FROM food GROUP BY 1").fetchall()
    out = {"available": True, "foods": sum(r["c"] for r in n), "sets": {LABEL[r["dataset"]]: r["c"] for r in n},
           "branded": 0}
    if branded_available():
        out["branded"] = _bdb().execute("SELECT count(*) FROM branded").fetchone()[0]
    return out


# ---------------------------------------------------------------- every other nutrient ("show all")
_GROUPS = ((r"vitamin|thiamin|riboflavin|niacin|folate|folic|choline|carotene|retinol|lycopene|lutein|"
            r"cryptoxanthin|tocopherol|tocotrienol|pantothenic|biotin|betaine|menaquinone|phylloquinone", "Vitamins and related"),
           (r", (ca|fe|mg|p|k|na|zn|cu|mn|se|i|mo|co|b|ni|s|cr|f)$|fluoride|ash$", "Minerals"),
           (r"fatty acid|sfa |mufa |pufa |tfa |cholesterol|phytosterol|sterol|lipid|stigma|campe", "Fats"),
           (r"sugar|sucrose|glucose|fructose|lactose|maltose|galactose|starch|fiber|carbohydrate|oligosacch", "Carbohydrates"),
           (r"tryptophan|threonine|isoleucine|leucine|lysine|methionine|cystine|cysteine|phenylalanine|tyrosine|"
            r"valine|arginine|histidine|alanine|aspartic|glutamic|glycine|proline|serine|hydroxyproline|glutathione", "Amino acids"))
_SKIP_ALL = re.compile(r"^energy|^protein$|^total lipid|^carbohydrate, by|^nitrogen|atwater|specific gravity|^total fat", re.I)


def all_nutrients(amounts, skip_ids=()):
    """amounts: [(fdc_id, grams)] -> every nutrient USDA lists for those foods, added up.

    Returns [{"name", "unit", "amount", "known", "group"}], "known" being how many of the foods had a value.
    Branded products are not in this table (their labels carry only a handful of nutrients)."""
    if not amounts or not available():
        return []
    total, known = {}, {}
    for fdc_id, grams in amounts:
        for r in _db().execute("SELECT nid, amount FROM food_nutrient WHERE fdc_id=?", (int(fdc_id),)):
            total[r["nid"]] = total.get(r["nid"], 0.0) + r["amount"] * grams / 100.0
            known[r["nid"]] = known.get(r["nid"], 0) + 1
    out = []
    names = {r["id"]: r for r in _db().execute("SELECT * FROM nutrient")}
    for nid, amt in total.items():
        n = names.get(nid)
        if not n or nid in skip_ids or _SKIP_ALL.search(n["name"]) or n["unit"] in ("kj", "kcal"):
            continue
        low = n["name"].lower()
        group = next((g for pat, g in _GROUPS if re.search(pat, low)), "Other")
        out.append({"id": nid, "name": n["name"], "unit": n["unit"], "amount": round(amt, 3), "known": known[nid],
                    "group": group, "rank": n["rank"]})
    order = ["Vitamins and related", "Minerals", "Fats", "Carbohydrates", "Amino acids", "Other"]
    out.sort(key=lambda x: (order.index(x["group"]), x["rank"]))
    return out


def in_generic(fdc_id):
    return bool(available() and _db().execute("SELECT 1 FROM food WHERE fdc_id=?", (int(fdc_id),)).fetchone())
