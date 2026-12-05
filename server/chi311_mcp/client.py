"""Thin client for Chicago's Open311 GeoReport v2 API plus the Census geocoder.

Facts verified against the live API on 2026-12-05:
- Production base: https://chicago.spotreporters.com/open311/v2 (documented at
  https://chicago.spotreporters.com/open311, valid certificate). The older
  311api.cityofchicago.org host serves the same data but its HTTPS certificate
  is for another host, so it would only work over plain HTTP.
- Media URLs must point to jpg, png or gif images.
- GET services / service definitions / requests / tokens need no key.
- POST /requests.json answers 403 "Invalid or missing api_key" without a
  city-issued key.
- Attribute value names come back as Ruby hash strings: '{"en"=>"Asphalt"}'.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

DEFAULT_BASE = "https://chicago.spotreporters.com/open311/v2"
CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
# City open-data copy of every 311 request, including types Open311 does not
# expose (e.g. Building Violation, Water Lead Test Kit Request).
SOCRATA_URL = "https://data.cityofchicago.org/resource/v6vf-nfxy.json"
USER_AGENT = "chicago-311-plugin/0.2"

# Generous box around the city limits (O'Hare to the south lakefront).
CHICAGO_BBOX = {"lat_min": 41.64, "lat_max": 42.03, "long_min": -87.95, "long_max": -87.52}

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "chi311"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "chi311"
SERVICES_TTL = 24 * 3600

# Service types the catalog lists but that are not real resident requests.
HIDDEN_SERVICE_PREFIXES = ("Test Type",)


class Chi311Error(Exception):
    pass


def base_url() -> str:
    return os.environ.get("CHI311_BASE_URL", DEFAULT_BASE).rstrip("/")


def _http() -> httpx.Client:
    return httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def _get_json(path: str, params: dict | None = None) -> Any:
    with _http() as c:
        r = c.get(f"{base_url()}/{path}", params=params)
    try:
        body = r.json()
    except ValueError:
        raise Chi311Error(f"Non-JSON response ({r.status_code}) from {path}")
    if r.status_code >= 400:
        raise Chi311Error(_error_text(body, r.status_code))
    return body


def _error_text(body: Any, status: int) -> str:
    if isinstance(body, list) and body and isinstance(body[0], dict) and "description" in body[0]:
        return f"{status}: " + "; ".join(e.get("description", "") for e in body)
    return f"HTTP {status}: {body}"


# ---------------------------------------------------------------- services

def load_services(force: bool = False) -> list[dict]:
    cache = CACHE_DIR / "services.json"
    if not force and cache.exists() and time.time() - cache.stat().st_mtime < SERVICES_TTL:
        return json.loads(cache.read_text())
    data = _get_json("services.json")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    return data


def visible_services(services: list[dict]) -> list[dict]:
    # Ungrouped entries ("rodent", vendor-only tree types) are internal leftovers.
    return [
        s for s in services
        if s.get("group") not in (None, "None")
        and not s["service_name"].startswith(HIDDEN_SERVICE_PREFIXES)
    ]


_WORD = re.compile(r"[a-z0-9]+")
_SYNONYMS = {
    "rat": "rodent", "rats": "rodent", "mice": "rodent",
    "streetlight": "street light", "streetlights": "street light", "lamp": "light",
    "trash": "garbage", "dumping": "dumping", "dumped": "dumping",
    "car": "vehicle", "abandoned": "abandoned",
    "hole": "pothole", "potholes": "pothole",
    "tag": "graffiti", "tagging": "graffiti", "spray": "graffiti",
    "hydrant": "hydrant", "flooding": "water", "flood": "water",
    "dog": "animal", "cat": "animal", "raccoon": "animal",
    "noise": "noise", "loud": "noise",
    "snow": "snow", "ice": "ice",
    "tree": "tree", "branch": "tree", "limb": "tree",
    "sign": "sign", "signal": "signal", "stoplight": "signal",
    "bike": "bike", "scooter": "scooter",
}


_STOP = {"the", "a", "an", "in", "on", "my", "of", "to", "is", "at", "and", "or", "for",
         "this", "that", "there", "it", "by", "with", "from", "request", "complaint"}


def _tokens(text: str) -> set[str]:
    words = set(_WORD.findall(text.lower())) - _STOP
    words |= {w[:-1] for w in words if len(w) > 3 and w.endswith("s")}
    for w in list(words):
        if w in _SYNONYMS:
            words |= set(_SYNONYMS[w].split())
    return words


def search_services(query: str, services: list[dict], limit: int = 8) -> list[dict]:
    q = _tokens(query)
    if not q:
        return []
    scored = []
    for s in visible_services(services):
        name = _tokens(s["service_name"])
        rest = _tokens(f'{s.get("description", "")} {s.get("group", "")}')
        score = 3 * len(q & name) + len(q & rest)
        if score:
            scored.append((score, s))
    scored.sort(key=lambda t: -t[0])
    if scored:
        floor = max(1, scored[0][0] / 3)
        scored = [t for t in scored if t[0] >= floor]
    return [
        {
            "service_code": s["service_code"],
            "service_name": s["service_name"],
            "group": s.get("group"),
            "description": s.get("description", ""),
        }
        for _, s in scored[:limit]
    ]


_RUBY_EN = re.compile(r'"en"\s*=>\s*"((?:[^"\\]|\\.)*)"')


def clean_value_name(raw: Any, fallback: str) -> str:
    if not isinstance(raw, str):
        return fallback
    m = _RUBY_EN.search(raw)
    return m.group(1) if m else (raw or fallback)


def normalize_definition(defn: dict) -> dict:
    attrs = []
    for a in sorted(defn.get("attributes", []), key=lambda a: a.get("order", 0)):
        item = {
            "code": a["code"],
            "question": a.get("description", ""),
            "datatype": a.get("datatype"),
            "required": bool(a.get("required")),
        }
        if a.get("values"):
            item["choices"] = [
                {"key": v["key"], "label": clean_value_name(v.get("name"), v["key"])}
                for v in a["values"]
            ]
        # "variable": false marks informational text, not a question to answer.
        if a.get("variable") is False:
            item["informational_only"] = True
        attrs.append(item)
    return {"service_code": defn.get("service_code"), "attributes": attrs}


def get_service_definition(service_code: str) -> dict:
    cache = CACHE_DIR / f"def_{service_code}.json"
    if cache.exists() and time.time() - cache.stat().st_mtime < SERVICES_TTL:
        raw = json.loads(cache.read_text())
    else:
        raw = _get_json(f"services/{service_code}.json")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(raw))
    return normalize_definition(raw)


# ---------------------------------------------------------------- location

def in_chicago_bbox(lat: float, long: float) -> bool:
    b = CHICAGO_BBOX
    return b["lat_min"] <= lat <= b["lat_max"] and b["long_min"] <= long <= b["long_max"]


def geocode(address: str) -> list[dict]:
    # Bare street addresses are assumed to be in Chicago; anything naming a
    # city/state is geocoded as given so suburbs are not forced into Chicago.
    addr = address if "," in address else f"{address}, Chicago, IL"
    with _http() as c:
        r = c.get(CENSUS_URL, params={"address": addr, "benchmark": "Public_AR_Current", "format": "json"})
    r.raise_for_status()
    out = []
    for m in r.json().get("result", {}).get("addressMatches", []):
        lat, long = m["coordinates"]["y"], m["coordinates"]["x"]
        city = m.get("addressComponents", {}).get("city", "")
        out.append({
            "matched_address": m.get("matchedAddress"),
            "lat": round(lat, 6),
            "long": round(long, 6),
            "in_chicago": city.upper() == "CHICAGO" and in_chicago_bbox(lat, long),
        })
    return out


# ---------------------------------------------------------------- requests

def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


PAGE_SIZE = 200  # the city's API caps page_size at 200


def nearby_requests(lat: float, long: float, service_code: str, radius_m: int = 150,
                    status: str | None = "open", days: int = 90, max_pages: int = 5) -> dict:
    """The city's API ignores lat/long/radius, so scan recent requests of this
    type (newest first) and filter by distance here."""
    start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
    matches, scanned, complete = [], 0, False
    for page in range(1, max_pages + 1):
        params: dict[str, Any] = {"service_code": service_code, "start_date": start,
                                  "page_size": PAGE_SIZE, "page": page}
        if status:
            params["status"] = status
        rows = _get_json("requests.json", params)
        scanned += len(rows)
        for r in rows:
            if r.get("lat") is None or r.get("long") is None:
                continue
            d = distance_m(lat, long, float(r["lat"]), float(r["long"]))
            if d <= radius_m:
                matches.append({**r, "distance_m": round(d)})
        if len(rows) < PAGE_SIZE:
            complete = True
            break
    matches.sort(key=lambda r: r["distance_m"])
    return {"matches": matches, "scanned": scanned, "window_days": days,
            "complete_scan": complete}


def request_status(id_or_token: str) -> dict:
    ident = id_or_token.strip()
    if not ident.upper().startswith("SR"):
        tok = _get_json(f"tokens/{ident}.json")
        if not tok or not tok[0].get("service_request_id"):
            return {"token": ident, "status": "pending",
                    "note": "The city has not assigned an SR number to this token yet."}
        ident = tok[0]["service_request_id"]
    try:
        rows = _get_json(f"requests/{ident}.json")
    except Chi311Error as e:
        if "404" not in str(e):
            raise
        rows = []
    if rows:
        return rows[0]
    row = _open_data_lookup(ident)
    if row:
        return row
    raise Chi311Error(f"No request found for {id_or_token} in Open311 or the City's open data.")


def _open_data_lookup(sr_number: str) -> dict | None:
    if not re.fullmatch(r"SR\d{2}-\d{5,10}", sr_number.upper()):
        return None
    with _http() as c:
        r = c.get(SOCRATA_URL, params={"sr_number": sr_number.upper()})
    if r.status_code != 200 or not r.json():
        return None
    d = r.json()[0]
    status = (d.get("status") or "").lower()
    return {
        "service_request_id": d.get("sr_number"),
        "status": {"completed": "closed", "canceled": "closed"}.get(status, status),
        "status_detail": d.get("status"),
        "service_name": d.get("sr_type"),
        "department": d.get("owner_department"),
        "requested_datetime": d.get("created_date"),
        "updated_datetime": d.get("last_modified_date"),
        "closed_datetime": d.get("closed_date"),
        "address": d.get("street_address"),
        "duplicate_of": d.get("parent_sr_number") if d.get("duplicate") else None,
        "source": "data.cityofchicago.org (this type is not exposed through Open311)",
    }


@dataclass
class Draft:
    service_code: str
    description: str
    lat: float | None = None
    long: float | None = None
    address_string: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    email: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    phone: str | None = None
    media_url: str | None = None


def validate(draft: Draft, definition: dict, services: list[dict]) -> list[str]:
    problems: list[str] = []
    if not any(s["service_code"] == draft.service_code for s in services):
        problems.append(f"Unknown service_code {draft.service_code}.")
    if not draft.description or len(draft.description.strip()) < 10:
        problems.append("Description is missing or too short (min 10 characters).")
    if draft.lat is None or draft.long is None:
        if not draft.address_string:
            problems.append("Location is required: lat/long (preferred) or address_string.")
    elif not in_chicago_bbox(draft.lat, draft.long):
        problems.append(f"Location {draft.lat},{draft.long} is outside Chicago.")

    by_code = {a["code"]: a for a in definition["attributes"]}
    for code in draft.attributes:
        if code not in by_code:
            problems.append(f"Attribute {code} is not part of this service type.")
    for a in definition["attributes"]:
        if a.get("informational_only"):
            continue
        val = draft.attributes.get(a["code"])
        if val in (None, "", []):
            if a["required"]:
                problems.append(f'Required question unanswered: {a["code"]} "{a["question"]}".')
            continue
        keys = {c["key"] for c in a.get("choices", [])}
        if a["datatype"] == "singlevaluelist" and keys and val not in keys:
            problems.append(f'{a["code"]}: "{val}" is not one of {sorted(keys)}.')
        if a["datatype"] == "multivaluelist" and keys:
            vals = val if isinstance(val, list) else [val]
            bad = [v for v in vals if v not in keys]
            if bad:
                problems.append(f'{a["code"]}: {bad} not in {sorted(keys)}.')
    if draft.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", draft.email):
        problems.append("Email address looks invalid.")
    return problems


def build_form(draft: Draft, api_key: str) -> list[tuple[str, str]]:
    form: list[tuple[str, str]] = [("api_key", api_key), ("service_code", draft.service_code),
                                   ("description", draft.description.strip())]
    for k in ("lat", "long", "address_string", "email", "first_name", "last_name", "phone", "media_url"):
        v = getattr(draft, k)
        if v not in (None, ""):
            form.append((k, str(v)))
    for code, val in draft.attributes.items():
        if isinstance(val, list):
            form.extend((f"attribute[{code}][]", str(v)) for v in val)
        elif val not in (None, ""):
            form.append((f"attribute[{code}]", str(val)))
    return form


_KEY_STATUS: dict[str, tuple[str, float]] = {}
KEY_RECHECK_SECONDS = 600  # re-probe inactive/unknown keys so activation is noticed


def classify_key_probe(status_code: int, body: str) -> str:
    if status_code == 403 and "api_key" in body:
        return "inactive"
    if 400 <= status_code < 500:
        return "active"  # key accepted; the empty request itself was refused
    return "unknown"     # 5xx, or anything unexpected


def api_key_status(api_key: str | None) -> str:
    """'missing', 'inactive', 'active' or 'unknown'. Probes with a POST carrying
    only the key: no service_code, location or description, so it cannot
    create a request. 'active' is cached for the process; other results are
    re-checked after KEY_RECHECK_SECONDS."""
    if not api_key:
        return "missing"
    cached = _KEY_STATUS.get(api_key)
    if cached and (cached[0] == "active" or time.time() - cached[1] < KEY_RECHECK_SECONDS):
        return cached[0]
    try:
        with _http() as c:
            r = c.post(f"{base_url()}/requests.json", data={"api_key": api_key})
        status = classify_key_probe(r.status_code, r.text)
    except httpx.HTTPError:
        status = "unknown"
    _KEY_STATUS[api_key] = (status, time.time())
    return status


class SubmitOutcomeUnknown(Chi311Error):
    """The POST may have reached the City but no answer came back."""


def submit(draft: Draft, api_key: str) -> dict:
    try:
        with _http() as c:
            r = c.post(f"{base_url()}/requests.json", data=build_form(draft, api_key))
    except (httpx.TimeoutException, httpx.RemoteProtocolError, httpx.ReadError) as e:
        _log_submission(draft, {}, outcome="unknown")
        raise SubmitOutcomeUnknown(
            f"No response from the City ({type(e).__name__}). The request may have been "
            "created. Do not resubmit: check find_nearby_requests at this location first."
        ) from e
    try:
        body = r.json()
    except ValueError:
        raise Chi311Error(f"Non-JSON response ({r.status_code}) from the city")
    if r.status_code >= 400:
        raise Chi311Error(_error_text(body, r.status_code))
    result = body[0] if isinstance(body, list) and body else body
    _log_submission(draft, result)
    return result


# ---------------------------------------------------------------- local log

def _log_path() -> Path:
    return DATA_DIR / "submitted.jsonl"


def _append_log(entry: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with _log_path().open("a") as f:
        f.write(json.dumps(entry) + "\n")


def _log_submission(draft: Draft, result: dict, outcome: str = "submitted") -> None:
    _append_log({
        "origin": "plugin",
        "outcome": outcome,
        "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "service_code": draft.service_code,
        "description": draft.description,
        "address": draft.address_string,
        "lat": draft.lat,
        "long": draft.long,
        "service_request_id": result.get("service_request_id"),
        "token": result.get("token"),
    })


def track(sr_number: str, label: str | None = None) -> dict:
    """Add a request filed elsewhere (app, website, phone) to the local list."""
    sr = sr_number.strip().upper()
    if not re.fullmatch(r"SR\d{2}-\d{5,10}", sr):
        raise Chi311Error(f"{sr_number!r} is not an SR number (expected e.g. SR26-00000002).")
    if any(r.get("service_request_id") == sr for r in my_requests()):
        return {"service_request_id": sr, "already_tracked": True}
    current = request_status(sr)  # also proves it exists
    entry = {
        "origin": "tracked",
        "tracked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "service_request_id": sr,
        "service_name": current.get("service_name"),
        "address": current.get("address"),
        "label": label,
    }
    _append_log(entry)
    return {**entry, "status": current.get("status")}


def untrack(sr_number: str) -> bool:
    sr = sr_number.strip().upper()
    rows = my_requests()
    keep = [r for r in rows if not (r.get("origin") == "tracked" and r.get("service_request_id") == sr)]
    if len(keep) == len(rows):
        return False
    _log_path().write_text("".join(json.dumps(r) + "\n" for r in keep))
    return True


def my_requests() -> list[dict]:
    p = _log_path()
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
