"""Food AI adapters.

One small interface, so the model can be swapped without touching the app:

    adapter = get_adapter()
    raw = adapter.analyze_photo(jpeg_bytes, hint="it's turkey, not chicken")
    raw = adapter.analyze_text("2 eggs and toast")

Both return the model's raw JSON as a dict shaped like RAW_SCHEMA. The caller
runs it through nutrition.normalize_analysis(), which validates and cleans it.

Pick the backend with env vars (or data/config.json, same keys in lower case):

    CAL_AI_BACKEND   ollama | openai        (default: ollama)
    CAL_AI_URL       base URL               (default: http://127.0.0.1:11435)
    CAL_AI_MODEL     model name             (default: qwen2.5vl:7b)
    CAL_AI_KEEP_ALIVE  how long the model stays in GPU memory after a call
"""
import base64
import json
import os
import time
import urllib.error
import urllib.request

_ITEM = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "brand": {"type": "string"},
        "cooking_method": {"type": "string"},
        "portion": {"type": "string"},
        "grams": {"type": "number"},
        "kcal_per_100g": {"type": "number"},
        "protein_per_100g": {"type": "number"},
        "carbs_per_100g": {"type": "number"},
        "fat_per_100g": {"type": "number"},
        "confidence": {"type": "number"},
    },
    "required": ["name", "brand", "cooking_method", "portion", "grams", "kcal_per_100g", "protein_per_100g",
                 "carbs_per_100g", "fat_per_100g", "confidence"],
}
RAW_SCHEMA = {
    "type": "object",
    "properties": {
        "dish": {"type": "string"},
        "items": {"type": "array", "items": _ITEM},
        "health_score": {"type": "integer"},
    },
    "required": ["dish", "items", "health_score"],
}

_RULES = """For each item give:
- name: short, generic and specific, lower case, the way a food database would list it ("egg", "whole wheat bread", "salmon", "cheddar cheese", "white rice"). One food per item, no brand names. A whole dish that cannot be split (pizza, burrito, soup) is one item.
- brand: the brand or restaurant chain, only if you can read it on packaging or a logo, or the item is a chain's signature product ("Big Mac" is McDonald's, "Whopper" is Burger King). Otherwise "". Keep the product's own name in name ("big mac", "frappuccino"). A single branded or chain product (a Big Mac, a Snickers bar, a can of Coke) is ONE item under its product name, never a list of its ingredients.
- cooking_method: how it was cooked if you can tell ("fried", "grilled", "boiled", "baked", "toasted", "raw"), otherwise "".
- portion: how a person would say it ("1 large egg", "2 slices", "1 cup").
- grams: your best estimate of the edible weight of that item, for everything counted in portion. Count pieces. Typical weights: large egg 50 g, slice of bread 30-40 g, burger bun 60-75 g, beef patty 110 g, cooked rice 1 cup 160 g, chicken breast 170 g, slice of 12-inch pizza 105 g (a whole one is 8 slices, 850 g), medium banana 118 g, a two-slice sandwich 140 g, tablespoon of oil or butter 14 g. Drinks: 1 ml weighs 1 g, so a glass of milk or juice is 250 g, a cup or mug of coffee 240 g, a can of soda 355 g; say the volume in portion ("1 glass", "12 fl oz can").
- kcal_per_100g, protein_per_100g, carbs_per_100g, fat_per_100g: your own estimate of typical values per 100 g of that food as prepared. These must agree with each other (kcal is about 4*protein + 4*carbs + 9*fat).
- confidence: 0 to 1, how sure you are about what it is and how much there is.
Also give dish (a short name for the whole meal) and health_score (1 = junk, 10 = very healthy).
Food that is stacked or laid out in parts you can see (a burger, a salad bowl, a breakfast plate) is listed part by part. List cooking oil, butter, sauces, dressings, cheese and drinks as their own items when you can see them or they are clearly part of the dish. Do not list plates, cutlery or garnish that will not be eaten. Do not list the same food twice.
Important: a dish that is baked or mixed into one thing (pizza, lasagna, burrito, soup, curry, stew, casserole) is exactly ONE item named after the dish ("pizza"), with the weight of all of it in the photo. Never list its toppings, sauce, cheese or crust as items.
Reply with JSON only."""

PHOTO_PROMPT = (
    "You are a careful nutritionist. Look at this photo of a meal and list every "
    "food and drink in it that will be eaten. Judge sizes from the plate, cutlery, "
    "hands and packaging. If part of the meal is cut off or hidden, estimate the "
    "whole visible serving. Only the meal in the foreground counts: ignore glasses, bottles and "
    "dishes that are out of focus in the background.\n" + _RULES +
    "\nIf there is no food in the photo, return an empty items list."
)
TEXT_PROMPT = (
    "You are a careful nutritionist. A person describes what they ate. List each "
    "food and drink they mention. If they give no amount, assume one normal serving.\n"
    + _RULES + "\nThe description: "
)


PICK_SCHEMA = {
    "type": "object",
    "properties": {"picks": {"type": "array", "items": {
        "type": "object",
        "properties": {"food": {"type": "integer"}, "option": {"type": "integer"}},
        "required": ["food", "option"]}}},
    "required": ["picks"],
}
PICK_PROMPT = (
    "Match each food to the best entry from the USDA food database. For each numbered food, choose the "
    "option that is the same food, prepared the same way. Prefer the plain, generic entry. \"NFS\" and "
    "\"NS\" mean not further specified, which is a good generic choice. Choose option 0 if none of the "
    "options is really that food. Reply with JSON only: one pick per food.\n\n")


LABEL_SCHEMA = {
    "type": "object",
    "properties": {
        "is_nutrition_label": {"type": "boolean"},
        "product_name": {"type": "string"},
        "brand": {"type": "string"},
        "serving_size": {"type": "string"},
        "serving_grams": {"type": "number"},
        "servings_per_container": {"type": "number"},
        "calories": {"type": "number"},
        "total_fat_g": {"type": "number"},
        "sodium_mg": {"type": "number"},
        "total_carbs_g": {"type": "number"},
        "fiber_g": {"type": "number"},
        "total_sugars_g": {"type": "number"},
        "protein_g": {"type": "number"},
        "calories_from_fat": {"type": "number"},
        "saturated_fat_g": {"type": "number"},
        "cholesterol_mg": {"type": "number"},
        "vitamins_minerals": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "amount": {"type": "number"}, "unit": {"type": "string"},
                           "percent_dv": {"type": "number"}},
            "required": ["name", "amount", "unit", "percent_dv"]}},
    },
    "required": ["is_nutrition_label", "product_name", "brand", "serving_size", "serving_grams",
                 "servings_per_container", "calories", "total_fat_g", "sodium_mg", "total_carbs_g",
                 "fiber_g", "total_sugars_g", "protein_g", "calories_from_fat", "saturated_fat_g", "cholesterol_mg",
                 "vitamins_minerals"],
}
LABEL_PROMPT = (
    "This is a photo of a nutrition label on food packaging. Read the printed numbers exactly; do not "
    "estimate or round. Give the values for ONE serving (the 'per serving' or 'per portion' column). If the "
    "label only has a 'per 100 g' column, use that and set serving_size to '100 g' and serving_grams to 100.\n"
    "- is_nutrition_label: false if there is no nutrition table in the photo.\n"
    "- product_name and brand: only if printed in the photo, otherwise \"\".\n"
    "- serving_size: as printed, for example '2/3 cup (55g)'. serving_grams: the grams or ml in it, 0 if not given.\n"
    "- servings_per_container: 0 if not printed.\n"
    "- calories: in kcal. If only kJ is printed, divide by 4.184.\n"
    "- total_fat_g, total_carbs_g, fiber_g, total_sugars_g, protein_g: grams. Use total sugars, not added sugars.\n"
    "- sodium_mg: milligrams. If the label gives salt in grams instead, sodium_mg = salt grams x 400.\n"
    "- saturated_fat_g and cholesterol_mg as printed. calories_from_fat: the 'Calories from Fat' number if the "
    "label has that line, otherwise 0.\n"
    "- vitamins_minerals: every vitamin and mineral line printed (Vitamin D, Calcium, Iron, Potassium, Vitamin A, "
    "Vitamin C and any others), each with name, amount and unit exactly as printed (mcg, mg, g or IU) and "
    "percent_dv (the % Daily Value number). If a line shows only a percentage, use amount 0 and unit \"\". "
    "For a label with several columns use the same column as the calories. Do not include sodium here.\n"
    "Use 0 for anything that is not printed. Reply with JSON only.")

SUPP_SCHEMA = {
    "type": "object",
    "properties": {
        "is_supplement_label": {"type": "boolean"},
        "product_name": {"type": "string"},
        "brand": {"type": "string"},
        "serving_size": {"type": "string"},
        "ingredients": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "amount": {"type": "number"}, "unit": {"type": "string"},
                           "percent_dv": {"type": "number"}},
            "required": ["name", "amount", "unit", "percent_dv"]}},
    },
    "required": ["is_supplement_label", "product_name", "brand", "serving_size", "ingredients"],
}
SUPP_PROMPT = (
    "This is a photo of a Supplement Facts panel on a vitamin or supplement bottle. Read it exactly; do not "
    "estimate.\n"
    "- is_supplement_label: false if there is no Supplement Facts or nutrition panel in the photo.\n"
    "- product_name and brand: only if printed in the photo, otherwise \"\".\n"
    "- serving_size: as printed, for example '1 tablet' or '2 softgels'.\n"
    "- ingredients: one entry for every line in the panel, in order: name as printed (for example 'Vitamin D3 "
    "(as cholecalciferol)'), amount (the number), unit as printed (mcg, mg, g or IU; write mcg for the micro "
    "sign), and percent_dv (the % Daily Value number, 0 if the line has none or shows a dagger).\n"
    "Amounts are per serving. Reply with JSON only.")

EXERCISE_SCHEMA = {
    "type": "object",
    "properties": {"activities": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "kind": {"type": "string", "enum": ["run", "walk", "weights", "cycle", "swim", "hiit", "yoga", "hike",
                                                "elliptical", "row", "sport", "dance", "other"]},
            "intensity": {"type": "string", "enum": ["light", "moderate", "hard"]},
            "minutes": {"type": "number"},
        },
        "required": ["name", "kind", "intensity", "minutes"]}}},
    "required": ["activities"],
}
EXERCISE_PROMPT = (
    "A person describes exercise they did. List each activity.\n"
    "- name: short, as they would say it (\"5k run\", \"upper body weights\").\n"
    "- kind: the closest of run, walk, weights, cycle, swim, hiit, yoga, hike, elliptical, row, sport, dance, other.\n"
    "- intensity: light, moderate or hard. Use their words (easy, brisk, heavy, all-out); if they give a pace, "
    "judge from it; otherwise moderate.\n"
    "- minutes: how long. If they give a distance and no time, estimate: running 6 min per km, walking 12 min "
    "per km, cycling 3 min per km. If they give nothing, use 30.\n"
    "Reply with JSON only. The description: ")


class AIError(Exception):
    pass


class _Common:
    def analyze_label(self, jpeg):
        """Read a Nutrition Facts label. Returns raw JSON shaped like LABEL_SCHEMA (per serving)."""
        return self._json(LABEL_PROMPT, [jpeg], LABEL_SCHEMA)

    def analyze_supplement(self, jpeg):
        """Read a Supplement Facts panel. Returns raw JSON shaped like SUPP_SCHEMA (per serving)."""
        return self._json(SUPP_PROMPT, [jpeg], SUPP_SCHEMA)

    def analyze_exercise(self, text):
        """"ran 5k then 20 min of weights" -> raw JSON shaped like EXERCISE_SCHEMA."""
        return self._json(EXERCISE_PROMPT + text.strip()[:500], schema=EXERCISE_SCHEMA)

    def choose(self, foods):
        """foods: [{"name", "method", "options": [str, ...]}] -> list of 1-based picks (0 = none fits)."""
        lines = []
        for i, f in enumerate(foods, 1):
            m = f" ({f['method']})" if f.get("method") else ""
            lines.append(f"Food {i}: {f['name']}{m}")
            lines += [f"  {j}. {o}" for j, o in enumerate(f["options"], 1)]
        raw = self._json(PICK_PROMPT + "\n".join(lines), schema=PICK_SCHEMA)
        picks = [None] * len(foods)
        for p in raw.get("picks", []):
            try:
                i, o = int(p["food"]) - 1, int(p["option"])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 <= i < len(foods) and 0 <= o <= len(foods[i]["options"]) and picks[i] is None:
                picks[i] = o
        return picks


def _post(url, body, timeout, headers=None):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise AIError(f"model server said {e.code}: {e.read()[:300].decode('utf-8', 'replace')}")
    except Exception as e:  # connection refused, timeout, bad JSON
        raise AIError(f"could not reach the model server ({e})")


def _loads(text):
    """Parse model output; tolerate code fences or stray prose around the JSON."""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        a, b = text.find("{"), text.rfind("}")
        if a >= 0 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except Exception:
                pass
    raise AIError("the model did not return valid JSON")


class OllamaAdapter(_Common):
    backend = "ollama"

    def __init__(self, url, model, keep_alive="5m", timeout=240):
        self.url, self.model, self.keep_alive, self.timeout = url.rstrip("/"), model, keep_alive, timeout

    def _chat(self, prompt, images=None, schema=RAW_SCHEMA):
        msg = {"role": "user", "content": prompt}
        if images:
            msg["images"] = [base64.b64encode(b).decode() for b in images]
        t = time.time()
        d = _post(self.url + "/api/chat", {
            "model": self.model, "stream": False, "format": schema, "think": False,
            "keep_alive": self.keep_alive,
            "options": {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 2500},
            "messages": [msg],
        }, self.timeout)
        raw = _loads(d.get("message", {}).get("content"))
        raw["_ms"] = int((time.time() - t) * 1000)
        return raw

    def _json(self, prompt, images=None, schema=RAW_SCHEMA):
        return self._chat(prompt, images, schema)

    def analyze_photo(self, jpeg, hint=None):
        p = PHOTO_PROMPT
        if hint:
            p += "\nThe person who ate it adds this, trust it over what you see: " + hint.strip()[:400]
        return self._chat(p, [jpeg])

    def analyze_text(self, text):
        return self._chat(TEXT_PROMPT + text.strip()[:800])

    def warm(self):
        """Load the model into GPU memory so the next photo is fast."""
        _post(self.url + "/api/generate", {"model": self.model, "keep_alive": self.keep_alive}, 120)

    def status(self):
        out = {"backend": self.backend, "model": self.model, "url": self.url,
               "reachable": False, "installed": False, "loaded": False, "gpu_mb": 0}
        try:
            with urllib.request.urlopen(self.url + "/api/tags", timeout=4) as r:
                tags = json.loads(r.read())
            out["reachable"] = True
            out["installed"] = any(m.get("name") == self.model for m in tags.get("models", []))
            with urllib.request.urlopen(self.url + "/api/ps", timeout=4) as r:
                for m in json.loads(r.read()).get("models", []):
                    if m.get("name") == self.model:
                        out["loaded"] = True
                        out["gpu_mb"] = int(m.get("size_vram", 0) / 1048576)
        except Exception as e:
            out["error"] = str(e)
        return out


class OpenAIAdapter(_Common):
    """Any OpenAI-compatible server (vLLM, llama.cpp, LM Studio...)."""
    backend = "openai"

    def __init__(self, url, model, api_key="", timeout=240):
        self.url, self.model, self.api_key, self.timeout = url.rstrip("/"), model, api_key, timeout

    def _chat(self, content, images=None, schema=RAW_SCHEMA):
        t = time.time()
        d = _post(self.url + "/v1/chat/completions", {
            "model": self.model, "temperature": 0, "seed": 7, "max_tokens": 1500,
            "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "meal", "schema": schema}},
        }, self.timeout, {"Authorization": "Bearer " + self.api_key} if self.api_key else None)
        raw = _loads(d["choices"][0]["message"]["content"])
        raw["_ms"] = int((time.time() - t) * 1000)
        return raw

    def _json(self, prompt, images=None, schema=RAW_SCHEMA):
        content = [{"type": "text", "text": prompt}]
        for b in images or []:
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}})
        return self._chat(content if images else prompt, schema=schema)

    def analyze_photo(self, jpeg, hint=None):
        p = PHOTO_PROMPT
        if hint:
            p += "\nThe person who ate it adds this, trust it over what you see: " + hint.strip()[:400]
        return self._json(p, [jpeg])

    def analyze_text(self, text):
        return self._json(TEXT_PROMPT + text.strip()[:800])

    def warm(self):
        pass

    def status(self):
        out = {"backend": self.backend, "model": self.model, "url": self.url,
               "reachable": False, "installed": False, "loaded": False, "gpu_mb": 0}
        try:
            with urllib.request.urlopen(self.url + "/v1/models", timeout=4) as r:
                ids = [m.get("id") for m in json.loads(r.read()).get("data", [])]
            out.update(reachable=True, installed=self.model in ids, loaded=self.model in ids)
        except Exception as e:
            out["error"] = str(e)
        return out


def get_adapter(config=None):
    c = {k.lower(): v for k, v in (config or {}).items()}

    def opt(name, default):
        return os.environ.get("CAL_AI_" + name.upper()) or c.get("ai_" + name) or default

    backend = opt("backend", "ollama")
    if backend == "openai":
        return OpenAIAdapter(opt("url", "http://127.0.0.1:8000"), opt("model", "default"), opt("key", ""))
    return OllamaAdapter(opt("url", "http://127.0.0.1:11435"), opt("model", "qwen2.5vl:7b"),
                         opt("keep_alive", "5m"))
