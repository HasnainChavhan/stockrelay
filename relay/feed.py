"""Read-only, bounded Oslo GBFS adapter. No client-provided URLs."""
import json
import time
from threading import Lock
from urllib.request import Request, urlopen

from .archive import CLIENT

BASE = "https://gbfs.urbansharing.com/oslobysykkel.no/"
_lock = Lock()
_last, _retry, _cached = 0, 0, None


def fetch(name):
    req = Request(BASE + name + ".json", headers={"Client-Identifier": CLIENT})
    with urlopen(req, timeout=5) as resp:
        raw = resp.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("Unexpected feed size")
        return json.loads(raw)


def join(info, status, now):
    updated = int(status["last_updated"])
    if not -60 <= now - updated <= 600:
        raise ValueError("Outdated station feed")
    places, seen, rows, sites = {}, set(), {}, {}
    for item in info["data"]["stations"]:
        key = str(item["station_id"])
        if key in places:
            raise ValueError("Ambiguous station ID")
        places[key] = item
    for row in status["data"]["stations"]:
        sid = str(row["station_id"])
        if sid in seen:
            raise ValueError("Duplicate status")
        seen.add(sid)
        try:
            item = places[sid]
            if not all(row[k] in (1, True) for k in ("is_installed", "is_renting", "is_returning")):
                continue
            if not -60 <= now - int(row["last_reported"]) <= 900:
                continue
            n, free = row["num_bikes_available"], row["num_docks_available"]
            if any(type(x) is not int or x < 0 or x > 500 for x in (n, free)) or not n + free:
                continue
            name, lat, lon = item["name"], float(item["lat"]), float(item["lon"])
            if not (sid.isdecimal() and len(sid) <= 12 and isinstance(name, str)
                    and 0 < len(name) <= 110 and 59.7 < lat < 60.2 and 10.3 < lon < 11.3):
                continue
            sites[sid], rows[sid] = [name, lat, lon], [n, free]
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    if len(rows) < 2 or len(rows) > 500:
        raise ValueError("No usable station network")
    return sites, rows, updated, len(seen) - len(rows)


def live():
    global _last, _retry, _cached
    with _lock:
        now = time.time()
        if _cached and now - _last < 60 and now - _cached[2] <= 600:
            return _cached
        if now < _retry:
            raise ValueError("Feed temporarily unavailable")
        _retry = now + 30
        info, status = fetch("station_information"), fetch("station_status")
        _cached = join(info, status, time.time())
        _last = time.time()
        return _cached
