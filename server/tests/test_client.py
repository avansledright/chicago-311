import json
from pathlib import Path

import pytest

from chi311_mcp import client as c

SERVICES = json.loads((Path(__file__).parent / "services_fixture.json").read_text())

# Real response from /services/4fd3b656e750846c53000004.json (Pothole in Street), 2026-12-05.
POTHOLE_RAW = {
    "service_code": "4fd3b656e750846c53000004",
    "attributes": [
        {"variable": True, "code": "FQ62961", "datatype": "singlevaluelist", "required": True,
         "order": 1, "description": "Where is the pothole located?",
         "values": [{"key": "Traffic Lane", "name": '{"en"=>"Traffic Lane"}'},
                    {"key": "Curb Lane", "name": '{"en"=>"Curb Lane"}'}]},
        {"variable": True, "code": "FQ62962", "datatype": "string", "required": False,
         "order": 2, "description": "Additional Information"},
    ],
}
POTHOLE = c.normalize_definition(POTHOLE_RAW)


def draft(**kw):
    base = dict(service_code="4fd3b656e750846c53000004",
                description="Deep pothole in the curb lane, about two feet wide.",
                lat=41.8613, long=-87.6467, address_string="1535 S Halsted St",
                attributes={"FQ62961": "Curb Lane"})
    base.update(kw)
    return c.Draft(**base)


def test_clean_value_name_parses_ruby_hash():
    assert c.clean_value_name('{"en"=>"Dirt/Gravel"}', "x") == "Dirt/Gravel"
    assert c.clean_value_name(None, "fallback") == "fallback"


def test_normalize_definition():
    a = POTHOLE["attributes"][0]
    assert a["required"] and a["choices"][1] == {"key": "Curb Lane", "label": "Curb Lane"}


@pytest.mark.parametrize("query,expected", [
    ("pothole on my street", "Pothole in Street Complaint"),
    ("rats in the alley", "Rodent Baiting/Rat Complaint"),
    ("streetlight out", "Street Light Out Complaint"),
    ("water in my basement", "Water in Basement Complaint"),
    ("dead raccoon in the street", "Dead Animal Pick-Up Request"),
    ("graffiti on garage", "Graffiti Removal Request"),
    ("abandoned car", "Abandoned Vehicle Complaint"),
])
def test_search_services(query, expected):
    names = [r["service_name"] for r in c.search_services(query, SERVICES)[:3]]
    assert expected in names


def test_hidden_services_filtered():
    names = {s["service_name"] for s in c.visible_services(SERVICES)}
    assert "Test Type Code Follow-Up" not in names
    assert "rodent" not in names


def test_valid_draft_passes():
    assert c.validate(draft(), POTHOLE, SERVICES) == []


def test_missing_required_attribute():
    probs = c.validate(draft(attributes={}), POTHOLE, SERVICES)
    assert any("FQ62961" in p for p in probs)


def test_bad_choice_and_unknown_attribute():
    probs = c.validate(draft(attributes={"FQ62961": "Sidewalk", "ZZZ": "x"}), POTHOLE, SERVICES)
    assert any("not one of" in p for p in probs)
    assert any("ZZZ" in p for p in probs)


def test_outside_chicago_rejected():
    probs = c.validate(draft(lat=42.0451, long=-87.6877), POTHOLE, SERVICES)  # Evanston
    assert any("outside Chicago" in p for p in probs)


def test_location_required():
    probs = c.validate(draft(lat=None, long=None, address_string=None), POTHOLE, SERVICES)
    assert any("Location is required" in p for p in probs)


def test_build_form_encodes_attributes():
    form = c.build_form(draft(attributes={"FQ62961": "Curb Lane", "M": ["a", "b"]}), "KEY")
    assert ("api_key", "KEY") in form
    assert ("attribute[FQ62961]", "Curb Lane") in form
    assert ("attribute[M][]", "a") in form and ("attribute[M][]", "b") in form


def test_distance_m():
    # 1535 S Halsted -> 750 W Grenshaw is roughly 800 m apart.
    d = c.distance_m(41.8613, -87.6467, 41.868387, -87.645249)
    assert 750 < d < 850
    assert c.distance_m(41.8, -87.6, 41.8, -87.6) == 0


# ---- added in 0.2.0 ----------------------------------------------------

def test_search_drops_weak_matches():
    names = [r["service_name"] for r in c.search_services("rats in the alley", SERVICES)]
    assert names[0] == "Rodent Baiting/Rat Complaint"
    assert "Inaccurate Retail Scales Complaint" not in names


@pytest.mark.parametrize("code,body,expected", [
    (403, '[{"code":403,"description":"Invalid or missing api_key"}]', "inactive"),
    (400, '[{"code":400,"description":"service_code is required"}]', "active"),
    (422, "[]", "active"),
    (500, "oops", "unknown"),
    (503, "", "unknown"),
])
def test_classify_key_probe(code, body, expected):
    assert c.classify_key_probe(code, body) == expected


def test_api_key_status_missing():
    assert c.api_key_status(None) == "missing"
    assert c.api_key_status("") == "missing"


def test_inactive_key_is_rechecked(monkeypatch):
    calls = []

    class Resp:
        status_code, text = 403, "Invalid or missing api_key"

    class FakeClient:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, *a, **k):
            calls.append(1)
            return Resp()

    monkeypatch.setattr(c, "_http", lambda: FakeClient())
    c._KEY_STATUS.clear()
    assert c.api_key_status("k") == "inactive"
    assert c.api_key_status("k") == "inactive" and len(calls) == 1  # cached
    monkeypatch.setattr(c, "KEY_RECHECK_SECONDS", -1)
    c.api_key_status("k")
    assert len(calls) == 2  # stale -> probed again


def test_open_data_status_mapping(monkeypatch):
    row = {"sr_number": "SR26-00000001", "sr_type": "Building Violation", "status": "Completed",
           "owner_department": "DOB - Buildings", "created_date": "2026-03-13T14:57:56.000",
           "street_address": "100 N EXAMPLE ST", "duplicate": False}

    class Resp:
        status_code = 200
        def json(self): return [row]

    class FakeClient:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, *a, **k): return Resp()

    monkeypatch.setattr(c, "_http", lambda: FakeClient())
    out = c._open_data_lookup("sr26-00000001")
    assert out["status"] == "closed" and out["status_detail"] == "Completed"
    assert out["service_name"] == "Building Violation" and "data.cityofchicago.org" in out["source"]
    assert c._open_data_lookup("not-an-sr") is None


def test_track_and_untrack(monkeypatch, tmp_path):
    monkeypatch.setattr(c, "DATA_DIR", tmp_path)
    monkeypatch.setattr(c, "request_status", lambda sr: {
        "service_request_id": sr, "status": "open",
        "service_name": "Rodent Baiting/Rat Complaint", "address": "100 N Example St"})
    with pytest.raises(c.Chi311Error):
        c.track("hello")
    t = c.track("sr26-00000002", "alley rats")
    assert t["service_request_id"] == "SR26-00000002" and t["status"] == "open"
    assert c.track("SR26-00000002")["already_tracked"] is True
    assert len(c.my_requests()) == 1
    assert c.untrack("SR26-00000002") is True and c.my_requests() == []
    assert c.untrack("SR26-00000002") is False


def test_submit_timeout_is_not_retryable(monkeypatch, tmp_path):
    import httpx
    monkeypatch.setattr(c, "DATA_DIR", tmp_path)

    class FakeClient:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, *a, **k): raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(c, "_http", lambda: FakeClient())
    with pytest.raises(c.SubmitOutcomeUnknown):
        c.submit(draft(), "KEY")
    logged = c.my_requests()
    assert logged and logged[0]["outcome"] == "unknown"
