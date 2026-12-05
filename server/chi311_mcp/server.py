"""MCP server exposing Chicago 311 (Open311) as tools."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import client as c

mcp = MCPServer("chicago-311", version="0.2.1")

READ = ToolAnnotations(read_only_hint=True, open_world_hint=True)
SUBMIT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                         open_world_hint=True)

NO_KEY_HELP = (
    "No Open311 API key found (CHI311_API_KEY or ~/.config/chi311/api_key), so this plugin cannot submit to the city's API. "
    "Request a key by emailing chi311@cityofchicago.org (see the plugin README), "
    "then export CHI311_API_KEY and restart Claude Code. Until then, file at "
    "https://311.chicago.gov or call 311 (312-744-5000 from outside the city) using the "
    "prepared summary."
)


def _api_key() -> str | None:
    """CHI311_API_KEY env var, else ~/.config/chi311/api_key (keep it chmod 600)."""
    key = os.environ.get("CHI311_API_KEY", "").strip()
    if key:
        return key
    path = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "chi311" / "api_key"
    try:
        return path.read_text().strip() or None
    except OSError:
        return None


def _err(e: Exception) -> dict:
    return {"error": str(e)}


@mcp.tool(annotations=READ)
def search_services(query: str) -> Any:
    """Find the right 311 service type for a problem described in plain words
    (e.g. "rats in the alley", "streetlight out", "car abandoned for weeks").
    Returns candidate service codes with names, departments and descriptions."""
    try:
        return {"results": c.search_services(query, c.load_services())}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=READ)
def list_services(group: str | None = None) -> Any:
    """List every 311 service type, optionally filtered by department/group
    substring (e.g. "Streets and Sanitation", "CDOT", "Animal")."""
    try:
        svcs = c.visible_services(c.load_services())
        if group:
            svcs = [s for s in svcs if group.lower() in (s.get("group") or "").lower()]
        return {"services": [{"service_code": s["service_code"], "service_name": s["service_name"],
                              "group": s.get("group")} for s in svcs]}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=READ)
def get_service(service_code: str) -> Any:
    """Get the questions the city asks for a service type. Each attribute has a
    code, the question text, whether it is required, and for list types the
    allowed choices. Answer with the choice `key`, not the label."""
    try:
        svc = next((s for s in c.load_services() if s["service_code"] == service_code), None)
        if not svc:
            return {"error": f"Unknown service_code {service_code}"}
        return {"service_name": svc["service_name"], "group": svc.get("group"),
                "description": svc.get("description"), **c.get_service_definition(service_code)}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=READ)
def geocode_address(address: str) -> Any:
    """Turn a street address or intersection-adjacent address into lat/long using
    the US Census geocoder. Flags whether each match is inside Chicago."""
    try:
        matches = c.geocode(address)
        return {"matches": matches} if matches else {"error": "No match. Ask for a house number + street, or a nearby address."}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=READ)
def find_nearby_requests(lat: float, long: float, service_code: str,
                         radius_m: int = 150, status: str = "open", days: int = 90) -> Any:
    """Look for existing requests of the same service type near a point, to
    avoid filing duplicates. Scans the most recent requests of that type
    (up to 1,000, within `days`) and returns those within `radius_m` metres,
    nearest first. status: "open", "closed" or "" for both."""
    try:
        return c.nearby_requests(lat, long, service_code, radius_m, status or None, days)
    except Exception as e:  # noqa: BLE001
        return _err(e)


def _draft(**kw: Any) -> c.Draft:
    return c.Draft(
        service_code=kw["service_code"], description=kw["description"],
        lat=kw.get("lat"), long=kw.get("long"), address_string=kw.get("address_string"),
        attributes=kw.get("attributes") or {},
        email=kw.get("email") or os.environ.get("CHI311_EMAIL") or None,
        first_name=kw.get("first_name") or os.environ.get("CHI311_FIRST_NAME") or None,
        last_name=kw.get("last_name") or os.environ.get("CHI311_LAST_NAME") or None,
        phone=kw.get("phone") or os.environ.get("CHI311_PHONE") or None,
        media_url=kw.get("media_url"),
    )


def _preview(d: c.Draft) -> dict:
    return {k: v for k, v in vars(d).items() if v not in (None, "", {})}


@mcp.tool(annotations=READ)
def validate_request(service_code: str, description: str, lat: float | None = None,
                     long: float | None = None, address_string: str | None = None,
                     attributes: dict[str, Any] | None = None, email: str | None = None,
                     first_name: str | None = None, last_name: str | None = None,
                     phone: str | None = None, media_url: str | None = None) -> Any:
    """Check a draft request against the city's rules WITHOUT sending it. Returns
    the exact payload that would be submitted (contact defaults from env filled
    in) and any problems. Always call this and show the preview to the user
    before submit_request."""
    try:
        d = _draft(**locals())
        problems = c.validate(d, c.get_service_definition(service_code), c.load_services())
        return {"ok": not problems, "problems": problems, "preview": _preview(d),
                "api_key_status": c.api_key_status(_api_key())}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=SUBMIT)
def submit_request(service_code: str, description: str, user_confirmed: bool,
                   lat: float | None = None, long: float | None = None,
                   address_string: str | None = None, attributes: dict[str, Any] | None = None,
                   email: str | None = None, first_name: str | None = None,
                   last_name: str | None = None, phone: str | None = None,
                   media_url: str | None = None) -> Any:
    """Submit a 311 service request to the City of Chicago. This files a real
    request with a city department. Only call after showing the user the
    validate_request preview and receiving their explicit yes in this
    conversation; set user_confirmed=true only in that case. Returns the
    service_request_id (SR number) or a token to look it up later."""
    if not user_confirmed:
        return {"error": "Not submitted: the user has not confirmed the preview."}
    key = _api_key()
    if not key:
        return {"error": NO_KEY_HELP}
    try:
        kw = dict(locals())
        kw.pop("key"); kw.pop("user_confirmed")
        d = _draft(**kw)
        problems = c.validate(d, c.get_service_definition(service_code), c.load_services())
        if problems:
            return {"error": "Not submitted: validation failed.", "problems": problems}
        try:
            res = c.submit(d, key)
        except c.SubmitOutcomeUnknown as e:
            return {"error": str(e), "outcome": "unknown", "do_not_retry": True}
        except c.Chi311Error as e:
            if "api_key" in str(e):
                return {"error": f"The city rejected the API key ({e}). A newly issued key stays "
                                 "inactive until the City approves it; ask chi311@cityofchicago.org."}
            raise
        return {"submitted": True, **res,
                "next": "Use get_request_status with the SR number or token to follow up."}
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=READ)
def get_request_status(id_or_token: str) -> Any:
    """Look up a 311 request by SR number (e.g. SR26-01234567) or by the token
    returned at submission."""
    try:
        return c.request_status(id_or_token)
    except Exception as e:  # noqa: BLE001
        return _err(e)


LOCAL = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True,
                        open_world_hint=False)


@mcp.tool(annotations=LOCAL)
def track_request(sr_number: str, label: str | None = None) -> Any:
    """Add a request filed some other way (CHI311 app, website, phone call) to
    this machine's list so list_my_requests follows it. Only touches a local
    file; nothing is sent to the City besides a status lookup."""
    try:
        return c.track(sr_number, label)
    except Exception as e:  # noqa: BLE001
        return _err(e)


@mcp.tool(annotations=LOCAL)
def untrack_request(sr_number: str) -> Any:
    """Stop following a request added with track_request (local list only)."""
    return {"removed": c.untrack(sr_number)}


@mcp.tool(annotations=READ)
def list_my_requests(refresh_status: bool = False) -> Any:
    """List requests submitted with this plugin plus ones added with
    track_request, optionally refreshing each one's current status."""
    rows = c.my_requests()
    if not rows:
        return {"requests": [], "note": "Nothing submitted or tracked on this machine yet. "
                                        "Use track_request with an SR number to follow one."}
    if refresh_status:
        for r in rows:
            ident = r.get("service_request_id") or r.get("token")
            if ident:
                try:
                    st = c.request_status(ident)
                    r["status"] = st.get("status")
                    r["service_request_id"] = st.get("service_request_id", r.get("service_request_id"))
                    r["status_notes"] = st.get("status_notes")
                except Exception as e:  # noqa: BLE001
                    r["status_error"] = str(e)
    return {"requests": rows}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
