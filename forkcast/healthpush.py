"""Reading what an Apple Shortcut sends to /api/health/push.

Shortcuts is loose about formats, so this is too. A push may be JSON, a web form or a multipart form;
numbers may be text ("8,432", "412.3 kcal"); a list of days usually arrives as ONE text field with a
value per line; and dates come in whatever format the iPhone is set to ("Nov 9, 2026 at 12:00 AM",
"2026-11-09T00:00:00-06:00", "09/11/2026", ...).

    fields = parse_body(content_type, raw_bytes, query_params)
    result = extract(fields, today="2026-11-15")
    -> {"days": {"2026-11-15": {"steps": 8432, "active": 412.0}, ...}, "weight": ("2026-11-15", 72.5) or None,
        "notes": [...]}

Samples that were not grouped by day (many per day) are added up per day here.
"""
import json
import re
import urllib.parse
from datetime import date, datetime, timedelta
from email.parser import BytesParser
from email.policy import default as email_policy

STEP_KEYS = ("steps", "step", "stepcount", "stepscount", "count", "values", "value")
DATE_KEYS = ("dates", "date", "day", "days", "startdate", "startdates", "start", "stepdates", "stepsdates")
ACTIVE_KEYS = ("active", "activeenergy", "activeenergyburned", "activecalories", "activekcal", "energy", "calories", "kcal")
ACTIVE_DATE_KEYS = ("activedates", "activedate", "energydates", "caloriesdates")
WEIGHT_KEYS = ("weight", "bodymass", "mass", "weightkg", "weightlb")
WEIGHT_DATE_KEYS = ("weightdate", "weightdates", "bodymassdate")
UNIT_KEYS = ("weightunit", "unit", "units")
_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _norm(key):
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def parse_body(content_type, raw, query=None):
    """-> {normalised field name: value}. Values stay as sent (text, number, list or list of dicts)."""
    fields = {}
    ctype = (content_type or "").lower()
    text = raw.decode("utf-8", "replace").strip() if raw else ""
    data = None
    if text[:1] in ("{", "["):                     # JSON, whatever the content type claims
        try:
            data = json.loads(text)
        except ValueError:
            data = None
    if data is None and "multipart/form-data" in ctype and raw:
        msg = BytesParser(policy=email_policy).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + raw)
        data = {}
        for part in msg.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if name:
                data.setdefault(name, []).append(part.get_content().strip() if part.get_content_maintype() == "text" else "")
        data = {k: v[0] if len(v) == 1 else v for k, v in data.items()}
    if data is None and text and ("=" in text):    # an ordinary web form
        data = {k: v[0] if len(v) == 1 else v for k, v in urllib.parse.parse_qs(text, keep_blank_values=True).items()}
    if isinstance(data, list):
        data = {"rows": data}
    for k, v in (query or {}).items():
        if _norm(k) != "token":
            fields[_norm(k)] = v
    for k, v in (data or {}).items():
        fields[_norm(k)] = v
    return fields


def as_list(v):
    """One field -> list of text values. A list of days usually comes as one text with a value per line."""
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            out += as_list(x) if not isinstance(x, dict) else [x]
        return out
    if isinstance(v, (int, float)):
        return [str(v)]
    s = str(v).replace("\r", "\n").strip()
    if s[:1] == "[":                                # a JSON list that was put in a text field
        try:
            return as_list(json.loads(s))
        except ValueError:
            pass
    parts = [p.strip() for p in s.split("\n") if p.strip()]
    if len(parts) == 1 and ";" in parts[0]:
        parts = [p.strip() for p in parts[0].split(";") if p.strip()]
    return parts


def to_number(s, whole=False):
    """"8,432" -> 8432, "8 432" -> 8432, "412.3 kcal" -> 412.3, "72,5 kg" -> 72.5. None if there is no number.
    whole=True is for step counts, where "10.071" on a European iPhone means ten thousand and seventy-one."""
    if isinstance(s, (int, float)):
        return float(s)
    if whole and re.fullmatch(r"\D*\d{1,3}(\.\d{3})+\D*", str(s).strip()):
        s = str(s).replace(".", "")
    t = str(s).replace(" ", " ").replace(" ", " ").strip()
    m = re.search(r"-?\d[\d ,.']*", t)
    if not m:
        return None
    n = m.group(0).strip().replace(" ", "").replace("'", "")
    if "," in n and "." in n:                       # 8,432.5 or 8.432,5: the last separator is the decimal one
        if n.rfind(",") > n.rfind("."):
            n = n.replace(".", "").replace(",", ".")
        else:
            n = n.replace(",", "")
    elif "," in n:                                  # 8,432 is thousands; 72,5 is a decimal comma
        head, tail = n.rsplit(",", 1)
        n = head.replace(",", "") + tail if len(tail) == 3 else head.replace(",", "") + "." + tail
    try:
        return float(n.rstrip("."))
    except ValueError:
        return None


def parse_day(s, today):
    """A date in more or less any form -> "YYYY-MM-DD" (the date as written; no time-zone shifting)."""
    if isinstance(s, (int, float)) or re.fullmatch(r"\d{9,13}", str(s).strip()):
        n = float(s)
        return datetime.fromtimestamp(n / 1000 if n > 1e11 else n).strftime("%Y-%m-%d")
    t = str(s).replace(" ", " ").replace(" ", " ").strip().lower()
    base = datetime.strptime(today, "%Y-%m-%d").date()
    if t.startswith("today"):
        return today
    if t.startswith("yesterday"):
        return (base - timedelta(days=1)).isoformat()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t) or re.search(r"(\d{4})/(\d{1,2})/(\d{1,2})", t)
    if m:
        return _ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.search(r"([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", t)         # Nov 9, 2026
    if m and m.group(1) in _MONTHS:
        return _ymd(int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2)))
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\.? ([a-z]{3})[a-z]*\.?,? (\d{4})", t)       # 9 Nov 2026
    if m and m.group(2) in _MONTHS:
        return _ymd(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    m = re.search(r"([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?(?!\d)", t)               # Nov 9 (no year)
    if m and m.group(1) in _MONTHS:
        return _near(base, _MONTHS[m.group(1)], int(m.group(2)))
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", t)                                  # 9.11.2026 (day first)
    if m:
        return _ymd(_year(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", t)                                    # 11/9/26: month first unless impossible
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), _year(m.group(3))
        us, eu = _ymd(y, a, b), _ymd(y, b, a)
        if us and eu and us != eu:      # both readings are real dates: take the one nearer today, month first on a tie
            du, de = abs((date.fromisoformat(us) - base).days), abs((date.fromisoformat(eu) - base).days)
            return eu if de < du else us
        return us or eu
    return None


def _year(y):
    y = int(y)
    return y + 2000 if y < 100 else y


def _ymd(y, m, d):
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _near(base, m, d):
    for y in (base.year, base.year - 1):
        r = _ymd(y, m, d)
        if r and date.fromisoformat(r) <= base + timedelta(days=1):
            return r
    return None


def _first(fields, keys):
    for k in keys:
        if k in fields and fields[k] not in (None, "", []):
            return fields[k]
    return None


def _series(values, dates, today, notes, what, whole=False):
    """Pair values with days and add up per day. No dates: one value is today, several are the days up to today."""
    nums = [to_number(v, whole) for v in as_list(values)]
    days = [parse_day(d, today) for d in as_list(dates)]
    nums_ok = [n for n in nums if n is not None]
    out = {}
    if not nums_ok:
        return out
    if days and len(days) == len(nums):
        for n, d in zip(nums, days):
            if n is not None and d:
                out[d] = out.get(d, 0) + n
        if any(d is None for d in days):
            notes.append(f"{what}: some dates could not be read and were skipped")
    elif len(days) == 1 and days[0]:
        out[days[0]] = sum(nums_ok)
    else:
        if days:
            notes.append(f"{what}: {len(nums)} values but {len(days)} dates, so the dates were ignored")
        base = datetime.strptime(today, "%Y-%m-%d").date()
        for i, n in enumerate(nums_ok):               # oldest first, the last one is today
            out[(base - timedelta(days=len(nums_ok) - 1 - i)).isoformat()] = n
    return out


def extract(fields, today):
    notes, days = [], {}

    def put(day, key, val):
        days.setdefault(day, {})[key] = days.get(day, {}).get(key, 0) + val

    rows = None
    for k in ("rows", "days", "data", "samples", "items"):          # a list of per-day objects
        v = fields.get(k)
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            rows = v
            break
    if rows is not None:
        for r in rows:
            f = {_norm(k): v for k, v in r.items()}
            d = parse_day(_first(f, DATE_KEYS) or today, today)
            if not d:
                continue
            s, a = to_number(_first(f, STEP_KEYS) or "", whole=True), to_number(_first(f, ACTIVE_KEYS) or "")
            if s is not None:
                put(d, "steps", s)
            if a is not None:
                put(d, "active", a)
    else:
        step_dates = _first(fields, DATE_KEYS)
        for d, n in _series(_first(fields, STEP_KEYS), step_dates, today, notes, "steps", whole=True).items():
            put(d, "steps", n)
        active = _first(fields, ACTIVE_KEYS)
        if active is not None:
            unit_kj = bool(re.search(r"\bkj\b", str(active).lower()))
            for d, n in _series(active, _first(fields, ACTIVE_DATE_KEYS) or step_dates, today, notes, "active energy").items():
                put(d, "active", n / 4.184 if unit_kj else n)
    weight = None
    w = _first(fields, WEIGHT_KEYS)
    if w is not None:
        vals = as_list(w)
        n = to_number(vals[-1]) if vals else None
        if n:
            unit = (str(_first(fields, UNIT_KEYS) or "") + " " + str(vals[-1])).lower()
            lb = "lb" in unit or "pound" in unit or ("weightlb" in fields and "kg" not in unit)
            st = re.search(r"\bst\b|stone", unit)
            kg = n * 6.35029 if st else n * 0.45359237 if lb else n
            wd = as_list(_first(fields, WEIGHT_DATE_KEYS))
            day = (parse_day(wd[-1], today) if wd else None) or today
            if 20 <= kg <= 400:
                weight = (day, round(kg, 2))
            else:
                notes.append("weight ignored: not a believable number")
    return {"days": days, "weight": weight, "notes": notes}
