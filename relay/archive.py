"""Build station-level counts from the operator's September 2025 trip CSV."""
import csv
import hashlib
import io
import json
import os
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = "https://data.urbansharing.com/oslobysykkel.no/trips/v1/2025/09.csv"
OSLO = ZoneInfo("Europe/Oslo")
PATH = Path(__file__).resolve().parent.parent / "data" / "oslo.json"
CLIENT = "HasnainChavhan-stockrelay"
WINDOWS = {"am": (7, 10), "pm": (16, 19)}


def event(row, side):
    stamp = row.get(side + "ed_at") or row[side + "_time"]
    dt = datetime.fromisoformat(stamp.strip())
    if not dt.tzinfo:
        raise ValueError("Missing time zone")
    dt = dt.astimezone(OSLO)
    key = side + "_station_"
    sid, name = row[key + "id"].strip(), row[key + "name"].strip()
    lat, lon = (float(row[key + field]) for field in ("latitude", "longitude"))
    if not sid.isdecimal() or len(sid) > 12 or not name or len(name) > 110:
        raise ValueError("Invalid station")
    if not (59.7 < lat < 60.2 and 10.3 < lon < 11.3):
        raise ValueError("Outside service area")
    return dt, sid, (name, round(lat, 6), round(lon, 6))


def aggregate(stream):
    counts, sites = defaultdict(lambda: defaultdict(lambda: [0, 0])), {}
    quality = Counter()
    for row in csv.DictReader(stream):
        quality["rows"] += 1
        try:
            pair = event(row, "start"), event(row, "end")
            if pair[0][0] > pair[1][0]:
                raise ValueError("Arrival before departure")
        except (ValueError, KeyError, TypeError, AttributeError):
            quality["rejected"] += 1
            continue
        quality["accepted"] += 1
        for kind, (dt, sid, meta) in enumerate(pair):
            if (dt.year, dt.month) != (2025, 9):
                continue
            for shift, (start, end) in WINDOWS.items():
                if start <= dt.hour < end:
                    quality["events"] += 1
                    counts[f"{dt.day:02}-{shift}"][sid][kind] += 1
                    # Keep first observed coordinates. No future aliases in training.
                    sites.setdefault(sid, meta)
    return {"counts": counts, "sites": sites, "quality": quality, "source": URL}


def build():
    req = Request(URL, headers={"Client-Identifier": CLIENT})
    with tempfile.TemporaryFile() as buf:
        digest = hashlib.sha256()
        with urlopen(req, timeout=60) as src:
            while block := src.read(131072):
                if buf.tell() + len(block) > 256 * 1024**2:
                    raise ValueError("Archive over 256 MiB")
                digest.update(block)
                buf.write(block)
        buf.seek(0)
        with io.TextIOWrapper(buf, encoding="utf-8-sig", newline="") as stream:
            data = aggregate(stream)
    q = data["quality"]
    print("Trip counts", q, "windows", len(data["counts"]), "sites", len(data["sites"]))
    if q["accepted"] < 1000 or q["rejected"] > q["rows"] * .01 or len(data["counts"]) != 60:
        raise ValueError("Incomplete or incompatible trip data")
    data["sha256"] = digest.hexdigest()
    print("Source SHA-256", data["sha256"])
    PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
    os.replace(temp, PATH)


if __name__ == "__main__":
    build()
