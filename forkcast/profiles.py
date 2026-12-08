"""Family profiles: who exists, their PINs, and which device is signed in as whom.

The registry (data/family.db) only holds names, colours, PIN hashes and device tokens. Each person's
actual data lives apart, in their own folder with their own database:

    data/profiles/<id>/cal.db      meals, weights, steps, supplements, settings ...
    data/profiles/<id>/photos/     meal and label photos
    data/profiles/<id>/body/       progress photos

So a request can only ever open the database of the profile its device token belongs to; there is no
shared table in which a missing "WHERE profile_id = ?" could leak someone else's rows.
"""
import hashlib
import hmac
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time

COLORS = ["#FF6B2C", "#3F86F2", "#1F9D61", "#D6456B", "#8B5CF6", "#E0962A", "#0EA5A4", "#64748B"]
_lock = threading.Lock()
_fails = {}          # profile id -> [count, locked until]
_state = {"dir": None}


def init(data_dir):
    _state["dir"] = data_dir
    os.makedirs(os.path.join(data_dir, "profiles"), exist_ok=True)
    with _reg() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, color TEXT, pin_salt BLOB, pin_hash BLOB,
                created INTEGER);
            CREATE TABLE IF NOT EXISTS tokens(
                hash TEXT PRIMARY KEY, profile_id INTEGER NOT NULL, created INTEGER, last_seen INTEGER, device TEXT);
        """)
        if "health_token" not in {r["name"] for r in c.execute("PRAGMA table_info(profiles)")}:
            c.execute("ALTER TABLE profiles ADD COLUMN health_token TEXT")


def _reg():
    c = sqlite3.connect(os.path.join(_state["dir"], "family.db"), timeout=15)
    c.row_factory = sqlite3.Row
    return c


def folder(pid):
    return os.path.join(_state["dir"], "profiles", str(int(pid)))


def _public(r):
    name = r["name"]
    return {"id": r["id"], "name": name, "color": r["color"] or COLORS[0], "has_pin": r["pin_hash"] is not None,
            "initial": (name.strip()[:1] or "?").upper()}


def all_profiles():
    with _reg() as c:
        return [_public(r) for r in c.execute("SELECT * FROM profiles ORDER BY id")]


def get(pid):
    with _reg() as c:
        r = c.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
    return _public(r) if r else None


def _clean_name(name):
    return re.sub(r"\s+", " ", str(name or "")).strip()[:24]


def _clean_pin(pin):
    pin = str(pin or "").strip()
    if pin and not re.fullmatch(r"\d{4}", pin):
        raise ValueError("A PIN is 4 digits")
    return pin or None


def _hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 120_000)


def create(name, color=None, pin=None):
    name = _clean_name(name)
    if not name:
        raise ValueError("Give the profile a name")
    pin = _clean_pin(pin)
    with _lock, _reg() as c:
        if c.execute("SELECT 1 FROM profiles WHERE lower(name)=?", (name.lower(),)).fetchone():
            raise ValueError("There is already a profile with that name")
        n = c.execute("SELECT count(*) FROM profiles").fetchone()[0]
        color = color if color in COLORS else COLORS[n % len(COLORS)]
        salt = secrets.token_bytes(16) if pin else None
        pid = c.execute("INSERT INTO profiles(name,color,pin_salt,pin_hash,created) VALUES(?,?,?,?,?)",
                        (name, color, salt, _hash(pin, salt) if pin else None, int(time.time()))).lastrowid
    for sub in ("photos", "body"):
        os.makedirs(os.path.join(folder(pid), sub), exist_ok=True)
    return pid


def check_pin(pid, pin):
    """True if the PIN is right (or none is set). Five wrong tries lock the profile for a minute."""
    with _reg() as c:
        r = c.execute("SELECT pin_salt, pin_hash FROM profiles WHERE id=?", (pid,)).fetchone()
    if not r:
        return False
    if r["pin_hash"] is None:
        return True
    with _lock:
        f = _fails.setdefault(pid, [0, 0])
        if time.time() < f[1]:
            raise PermissionError("Too many wrong tries. Wait a minute and try again.")
        ok = bool(pin) and hmac.compare_digest(_hash(str(pin), r["pin_salt"]), r["pin_hash"])
        if ok:
            f[0] = 0
        else:
            f[0] += 1
            if f[0] >= 5:
                f[0], f[1] = 0, time.time() + 60
        return ok


def update(pid, name=None, color=None):
    with _lock, _reg() as c:
        if name is not None:
            name = _clean_name(name)
            if not name:
                raise ValueError("Give the profile a name")
            if c.execute("SELECT 1 FROM profiles WHERE lower(name)=? AND id<>?", (name.lower(), pid)).fetchone():
                raise ValueError("There is already a profile with that name")
            c.execute("UPDATE profiles SET name=? WHERE id=?", (name, pid))
        if color in COLORS:
            c.execute("UPDATE profiles SET color=? WHERE id=?", (color, pid))
    return get(pid)


def set_pin(pid, pin):
    pin = _clean_pin(pin)
    salt = secrets.token_bytes(16) if pin else None
    with _lock, _reg() as c:
        c.execute("UPDATE profiles SET pin_salt=?, pin_hash=? WHERE id=?", (salt, _hash(pin, salt) if pin else None, pid))


def remove(pid, archive_dir):
    """Take the profile out of the registry, sign its devices out, and move its folder into the archive."""
    with _lock, _reg() as c:
        r = c.execute("SELECT name FROM profiles WHERE id=?", (pid,)).fetchone()
        if not r:
            return None
        c.execute("DELETE FROM tokens WHERE profile_id=?", (pid,))
        c.execute("DELETE FROM profiles WHERE id=?", (pid,))
    os.makedirs(archive_dir, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9]+", "-", r["name"]).strip("-") or "profile"
    dest = os.path.join(archive_dir, f"{pid}-{safe}-{time.strftime('%Y%m%d-%H%M%S')}")
    if os.path.isdir(folder(pid)):
        shutil.move(folder(pid), dest)
    return dest


# ---------------------------------------------------------------- device tokens
def _th(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(pid, device=""):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with _reg() as c:
        c.execute("INSERT INTO tokens VALUES(?,?,?,?,?)", (_th(token), pid, now, now, str(device)[:120]))
    return token


_seen = {}


def resolve(token):
    """Device token -> profile id, or None. Touches last_seen at most once an hour."""
    if not token or len(token) > 200:
        return None
    h = _th(token)
    with _reg() as c:
        r = c.execute("SELECT t.profile_id FROM tokens t JOIN profiles p ON p.id=t.profile_id WHERE t.hash=?", (h,)).fetchone()
        if not r:
            return None
        if time.time() - _seen.get(h, 0) > 3600:
            _seen[h] = time.time()
            c.execute("UPDATE tokens SET last_seen=? WHERE hash=?", (int(time.time()), h))
    return r["profile_id"]


def revoke(token):
    if token:
        with _reg() as c:
            c.execute("DELETE FROM tokens WHERE hash=?", (_th(token),))


# ---------------------------------------------------------------- health sync token (for the iPhone Shortcut)
# Separate from the PIN and from device sign-in: it only lets its holder push steps, active energy and
# weight INTO this one profile. It cannot read anything. Kept readable so Settings can show the URL again.
def health_token(pid):
    with _reg() as c:
        r = c.execute("SELECT health_token FROM profiles WHERE id=?", (pid,)).fetchone()
    return r["health_token"] if r else None


def new_health_token(pid):
    """Make (or replace) the token; the old one stops working at once."""
    token = secrets.token_urlsafe(18)
    with _reg() as c:
        c.execute("UPDATE profiles SET health_token=? WHERE id=?", (token, pid))
    return token


def revoke_health_token(pid):
    with _reg() as c:
        c.execute("UPDATE profiles SET health_token=NULL WHERE id=?", (pid,))


def resolve_health(token):
    if not token or not (16 <= len(token) <= 64):
        return None
    with _reg() as c:
        r = c.execute("SELECT id FROM profiles WHERE health_token=?", (token,)).fetchone()
    return r["id"] if r else None
