"""Peer-reviewed evidence from PubMed (Europe PMC), cached locally in SQLite.
Optionally searches a user-provided local SQLite FTS5 library if PLSI_LIBRARY is set."""
import json, os, re, sqlite3, time, urllib.parse, urllib.request
from . import db, llm

EPMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
CACHE_TTL_DAYS = 30
HUMAN = re.compile(r"\b(randomi[sz]ed|placebo|participants|patients|volunteers|adults|men and women|clinical trial|double[- ]blind|cohort)\b", re.I)
ANIMAL = re.compile(r"\b(mice|mouse|rats?|murine|c\. ?elegans|worms?|drosophila|in vitro|cell culture|rodents?)\b", re.I)
_TAG = re.compile(r"<[^>]+>")


def _kind(text):
    if HUMAN.search(text) and not ANIMAL.search(text): return "human"
    if ANIMAL.search(text): return "animal or lab"
    return "unclear"


def _cache_path():
    return os.path.join(db.HOME, "pubmed_cache.sqlite")


def _cache_conn():
    path = _cache_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS cache (query TEXT PRIMARY KEY, fetched_at REAL, payload TEXT)")
    return c


def search_local(terms, limit=8):
    """Optional: search a user-configured local FTS5 SQLite library when PLSI_LIBRARY is explicitly set."""
    lib = os.environ.get("PLSI_LIBRARY", "").strip()
    if not lib or not os.path.exists(lib): return []
    c = sqlite3.connect(f"file:{lib}?mode=ro", uri=True); out = []; seen = set()
    try:
        rows = c.execute("SELECT notebook_title, source_title, document FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY rank LIMIT ?", (terms, limit * 6)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        c.close()
    for nb, src, doc in rows:
        text = re.sub(r"\s+", " ", doc).strip(); key = (src, text[:60])
        if key in seen or sum(1 for o in out if o["source"] == src) >= 2: continue
        seen.add(key)
        out.append({"notebook": nb, "source": src, "text": text[:700], "kind": _kind(text)})
        if len(out) >= limit: break
    return out


def _parse_epmc(data, limit=6):
    out = []; seen = set()
    for r in (data.get("resultList") or {}).get("result") or []:
        raw_abs = r.get("abstractText") or ""
        text = re.sub(r"\s+", " ", _TAG.sub(" ", raw_abs)).strip()
        if len(text) < 80: continue
        title = re.sub(r"\s+", " ", _TAG.sub(" ", r.get("title") or "Untitled")).strip().rstrip(".")
        pmid = r.get("pmid") or r.get("id") or ""
        year = str(r.get("pubYear") or "").strip()
        journal = (r.get("journalTitle") or "PubMed").strip()
        src = f"{title} [PMID:{pmid}]" if pmid else title
        if src in seen: continue
        seen.add(src)
        nb = f"PubMed · {journal} ({year})" if year else f"PubMed · {journal}"
        out.append({"notebook": nb, "source": src, "text": text[:700], "kind": _kind(text)})
        if len(out) >= limit: break
    return out


def search_pubmed(terms, limit=6, timeout=25):
    """Fetch peer-reviewed abstracts from PubMed (Europe PMC) and cache them locally."""
    if os.environ.get("PLSI_OFFLINE") in ("1", "true", "yes"): return []
    cache_key = f"{terms}::{limit}"
    now = time.time()
    c = _cache_conn()
    try:
        row = c.execute("SELECT fetched_at, payload FROM cache WHERE query = ?", (cache_key,)).fetchone()
        if row and (now - row[0]) < CACHE_TTL_DAYS * 86400:
            return json.loads(row[1])
    except sqlite3.Error:
        pass
    finally:
        c.close()

    q = f"({terms}) AND HAS_ABSTRACT:y AND SRC:MED"
    params = urllib.parse.urlencode({"query": q, "resultType": "core", "format": "json", "pageSize": max(limit * 2, 10)})
    req = urllib.request.Request(f"{EPMC_URL}?{params}", headers={"User-Agent": "Calerie-PLSI/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return []

    out = _parse_epmc(data, limit=limit)
    if out:
        c = _cache_conn()
        try:
            c.execute("INSERT OR REPLACE INTO cache (query, fetched_at, payload) VALUES (?, ?, ?)", (cache_key, now, json.dumps(out)))
            c.commit()
        except sqlite3.Error:
            pass
        finally:
            c.close()
    return out


def search(terms, limit=8):
    """Search PubMed (cached locally), plus any optional local PLSI_LIBRARY."""
    out = search_local(terms, limit=limit)
    if len(out) < limit:
        seen = {o["source"] for o in out}
        for p in search_pubmed(terms, limit=limit - len(out)):
            if p["source"] not in seen:
                seen.add(p["source"])
                out.append(p)
                if len(out) >= limit: break
    return out


QUERIES = {
 "crp": '("C-reactive protein" OR "hs-CRP" OR CRP) AND (lower OR reduce OR reduced OR decrease)', "glucose": '("fasting glucose" OR "blood glucose") AND (lower OR improve OR reduce)',
 "hba1c": '(HbA1c OR A1c) AND (lower OR improve OR reduce)', "insulin": '("fasting insulin" OR "insulin sensitivity") AND (improve OR lower)',
 "ldl": '("LDL cholesterol" OR "LDL-C" OR ApoB) AND (lower OR reduce)', "hdl": '("HDL cholesterol") AND (raise OR increase OR improve)',
 "trig": 'triglycerides AND (lower OR reduce)', "rdw": '("red cell distribution width" OR RDW)', "albumin": 'albumin AND (aging OR mortality OR longevity)',
 "vitd": '("vitamin D") AND (level OR deficiency OR supplement)', "homocysteine": 'homocysteine AND (lower OR B12 OR folate)',
 "hrv": '("heart rate variability" OR HRV) AND (improve OR increase)', "rhr": '("resting heart rate") AND (lower OR exercise)', "sleep_h": 'sleep AND (duration OR quality) AND (improve OR longevity)',
 "vo2max": '("VO2 max" OR "VO2max") AND (improve OR mortality OR longevity)', "phenoage": '("biological age" OR "pace of aging" OR PhenoAge OR DunedinPACE)',
 "steps": '(steps OR walking) AND (mortality OR longevity OR health)', "nad": '("NAD+" OR NMN) AND (human OR trial OR participants)',
}


def desk(topic_key, label, facts, limit=6):
    """One evidence note: PubMed abstracts, then (if a local model is running) a balanced two-sided summary."""
    q = QUERIES.get(topic_key) or f'"{label}"'
    passages = search(q, limit)
    note = {"query": q, "passages": passages, "proposer": None, "skeptic": None}
    if not passages or not llm.available(): return note
    listing = "\n".join(f"[{i + 1}] ({p['kind']}; {p['source'][:70]}) {p['text'][:480]}" for i, p in enumerate(passages))
    rules = ("Use ONLY the numbered passages. Cite them like [2]. Do not add facts, numbers or studies that are not in the passages. "
             "Plain words, no medical advice, at most 110 words.")
    note["proposer"] = llm.chat("You are the Proposer. Say what the passages suggest a person could do about the topic. " + rules,
                                f"Topic: {label}\nThe person's numbers: {facts}\n\nPassages:\n{listing}", max_tokens=260)
    note["skeptic"] = llm.chat("You are the Skeptic. Say what is weak about these passages as evidence: animal or lab work, small or short studies, "
                               "sellers as sources, missing numbers, or passages that do not actually address the topic. " + rules,
                               f"Topic: {label}\n\nPassages:\n{listing}", max_tokens=260)
    return note
