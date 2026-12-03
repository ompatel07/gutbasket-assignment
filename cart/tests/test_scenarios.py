"""The hand-worked carts from shop/scenarios.py, priced by the engine and through the API."""
import json

import pytest

from shop.scenarios import SCENARIOS, as_request, compare


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(app, scenario):
    status, body = app.handle("POST", "/api/price", json.dumps(as_request(scenario)).encode())
    assert status == 200 and compare(scenario, body) == []


def test_scenario_ids_are_unique_and_every_one_explains_itself():
    assert len({s["id"] for s in SCENARIOS}) == len(SCENARIOS)
    assert all(s["why"] and s["expect"] and s["group"] for s in SCENARIOS)


def test_compare_reports_differences():
    quote = {"total_paise": 100, "problems": [{"code": "cod_limit"}], "notices": []}
    assert compare({"expect": {"total_paise": 100}}, quote) == ["unexpected problems: ['cod_limit']"]
    assert compare({"expect": {"total_paise": 101, "problem": "cod_limit"}}, quote) == ["total_paise: expected 101, got 100"]
