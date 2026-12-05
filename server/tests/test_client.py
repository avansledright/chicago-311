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
