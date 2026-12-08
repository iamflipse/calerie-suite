"""Blood work in: CSV files (wide or long) and lab-report PDFs (Quest, Labcorp and similar text PDFs).
Every value is matched to a known marker, converted to one unit, and flagged 'review' when it looks wrong."""
import csv, io, re, subprocess
from datetime import datetime
from .. import db, markers as mk

DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d", "%m-%d-%Y", "%d %b %Y", "%Y%m%d"]


def parse_date(s):
    s = (s or "").strip().split("T")[0].strip()
    s = re.sub(r"\s+\d{1,2}:\d{2}.*$", "", s)
    for f in DATE_FORMATS:
        try: return datetime.strptime(s, f).date().isoformat()
        except ValueError: pass
    return None


def num(s):
    """'92', '<0.2', '1,234', '5.4 H' -> float, or None."""
    m = re.search(r"[<>]?\s*(-?\d[\d,]*\.?\d*)", str(s or ""))
    if not m: return None
    try: return float(m.group(1).replace(",", ""))
    except ValueError: return None


def _store(c, pid, day, name, value, unit, source, counts, raw_value=None):
    key = mk.match(name)
    if key is None:
        counts["unmatched"].add(name.strip()); return
    v, u, note = mk.convert(key, value, unit)
    status = "ok"
    if not mk.plausible(key, v):
        status, note = "review", (note + "; " if note else "") + f"{v:g} {u} is outside the plausible range for this test"
    elif note and "not recognised" in note:
        status = "review"
    db.put_lab(c, pid, day, key, v, u, source, raw_name=name.strip(), raw_value=str(raw_value if raw_value is not None else value), raw_unit=unit, status=status, note=note)
    counts["rows"] += 1; counts["review"] += status == "review"


def from_csv(c, pid, text, source):
    """Long: columns date, test/marker/name, value/result, [unit]. Wide: a date column and one column per test
    (the unit may follow the name in brackets: 'Glucose (mg/dL)'). A wide file may also be turned on its side:
    tests down the first column and dates across the top."""
    counts = {"rows": 0, "review": 0, "unmatched": set()}
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    rows = [r for r in rows if any(x.strip() for x in r)]
    if len(rows) < 2: return counts
    head = [h.strip() for h in rows[0]]; low = [h.lower() for h in head]
    col = lambda *names: next((i for i, h in enumerate(low) if h in names or any(h.startswith(n) for n in names)), None)
    di = col("date", "collected", "collection date", "draw date", "day", "date collected", "observation date")
    ni = col("test", "marker", "name", "analyte", "biomarker", "component", "test name")
    vi = col("value", "result", "results")
    ui = col("unit", "units")
    if di is not None and ni is not None and vi is not None:            # long
        for r in rows[1:]:
            if max(di, ni, vi) >= len(r): continue
            day, v = parse_date(r[di]), num(r[vi])
            if day and v is not None:
                _store(c, pid, day, r[ni], v, r[ui] if ui is not None and ui < len(r) else "", source, counts, r[vi])
    elif di is not None:                                                # wide, dates down
        for r in rows[1:]:
            day = parse_date(r[di]) if di < len(r) else None
            if not day: continue
            for i, h in enumerate(head):
                if i == di or i >= len(r): continue
                v = num(r[i])
                if v is None: continue
                m = re.match(r"^(.*?)[\[(]([^\])]+)[\])]\s*$", h)
                _store(c, pid, day, m.group(1) if m else h, v, m.group(2) if m else "", source, counts, r[i])
    else:                                                               # wide, dates across the top
        days = [parse_date(h) for h in head]
        if sum(d is not None for d in days) >= 1:
            unit_col = next((i for i, h in enumerate(low) if h in ("unit", "units")), None)
            for r in rows[1:]:
                for i, day in enumerate(days):
                    if day and i < len(r):
                        v = num(r[i])
                        if v is not None:
                            _store(c, pid, day, r[0], v, r[unit_col] if unit_col is not None and unit_col < len(r) else "", source, counts, r[i])
    c.commit(); counts["unmatched"] = sorted(counts["unmatched"]); return counts


_UNIT = r"(mg/dL|g/dL|mmol/L|umol/L|µmol/L|nmol/L|pmol/L|mIU/L|uIU/mL|µIU/mL|mcIU/mL|U/L|IU/L|ng/mL|ng/dL|pg/mL|ug/dL|mcg/dL|µg/dL|mg/L|fL|pg|%|x10E3/uL|x10E6/uL|Thousand/uL|Million/uL|K/uL|M/uL|10\*3/uL|10\*6/uL|cells/uL|mL/min/1\.73(?:m2)?|uM|µM|mEq/L|mmol/mol|g/L)"
_DATE_LINE = re.compile(r"(?:date\s+)?(?:collected|collection date|date of collection|specimen collected|drawn|date/time collected)\s*(?:on|date)?\s*[:\-]?\s*([A-Za-z]{3,9} \d{1,2}, \d{4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})", re.I)


def pdf_text(path):
    try:
        out = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout
        if out.strip(): return out
    except Exception:
        pass
    import fitz
    return "\n".join(p.get_text() for p in fitz.open(path))


def from_pdf_text(c, pid, text, source, day=None):
    """Reads result lines like 'GLUCOSE   92   65-99 mg/dL' or 'Glucose  92  mg/dL  70-99'. The draw date is the
    'Collected' date printed on the report; pass `day` to set it by hand."""
    counts = {"rows": 0, "review": 0, "unmatched": set(), "day": None}
    if not day:
        m = _DATE_LINE.search(text)
        day = parse_date(m.group(1)) if m else None
    if not day:
        counts["error"] = "no collection date found in the report: give the date when importing"
        counts["unmatched"] = []; return counts
    counts["day"] = day
    for line in text.splitlines():
        s = line.strip()
        if len(s) < 4 or not re.search(r"\d", s): continue
        m = re.match(r"^([A-Za-z][A-Za-z0-9 ,\.\-\(\)/%+]*?)\s{2,}(.*)$", s) or re.match(r"^([A-Za-z][A-Za-z ,\.\-\(\)/%+]*?)\s+([<>]?\d.*)$", s)
        if not m: continue
        name, rest = m.group(1).strip(" .:"), m.group(2)
        key = mk.match(name)
        if key is None: continue
        v = num(rest.split()[0]) if rest.split() else None
        if v is None: continue
        u = re.search(_UNIT, rest)
        _store(c, pid, day, name, v, u.group(1) if u else "", source, counts, rest.split()[0])
    c.commit(); counts["unmatched"] = sorted(counts["unmatched"]); return counts


def from_pdf(c, pid, path, source, day=None):
    return from_pdf_text(c, pid, pdf_text(path), source, day)
