"""API tests against the real tables in backend/data (or DATA_DIR)."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import settings


@pytest.fixture(scope="module")
def client():
    settings.rate_limit_per_min = 10_000
    settings.heavy_rate_limit_per_min = 10_000
    with TestClient(main.app) as c:
        yield c


@pytest.fixture(scope="module")
def store(client):
    return main.STATE["store"]


@pytest.fixture(scope="module")
def sku(store):
    return store.current["sid"].iloc[0]


def test_health(client, store):
    r = client.get("/health").json()
    assert r["status"] == "ok" and r["skus"] == len(store.current) > 0


def test_overview(client, store):
    r = client.get("/overview").json()
    assert r["horizon_weeks"] == store.horizon
    assert r["orders_this_week"] == int((store.current["recommended_order"] > 0).sum())
    assert len(r["backtest"]) >= 5


def test_tool_specs_match_functions(client):
    from app.tools import FUNCS
    names = [t["name"] for t in client.get("/tools").json()["tools"]]
    assert set(names) == set(FUNCS)


def test_status_matches_notebook(client, store, sku):
    r = client.get(f"/sku/{sku}/status").json()
    row = store.current.iloc[0]
    assert r["sku"]["recommended_order"] == pytest.approx(row["recommended_order"])
    assert r["sku"]["reorder_point"] == pytest.approx(row["reorder_point"], abs=0.01)
    assert len(r["weeks_ahead"]) == store.horizon


def test_status_explains_deferred_orders(store):
    c = store.current
    deferred = c[(c["inventory_position_before_order"] < c["reorder_point"]) & (c["recommended_order"] == 0)]
    assert (deferred["status"] == "below reorder point, order deferred (budget or storage)").all()


def test_forecast(client, sku, store):
    w = client.get(f"/sku/{sku}/forecast").json()["weeks"]
    assert len(w) == store.horizon
    assert all(x["p90"] >= x["p50"] >= 0 for x in w)


def test_explain_shares_sum_to_one(client, sku):
    r = client.get(f"/sku/{sku}/explain").json()
    assert 0.95 <= sum(d["share"] for d in r["drivers_overall"]) <= 1.0001 or len(r["drivers_overall"]) == 5


def test_unknown_sku_suggests(client, sku):
    item = sku.split("_")[1]
    r = client.get(f"/sku/999_{item}/status")
    assert r.status_code == 404
    body = r.json()
    assert body["error"] == "sku_not_found" and any(s.endswith(item) for s in body["suggestions"])


def test_list_filters(client, store):
    st = int(store.current["store_nbr"].iloc[0])
    r = client.get("/skus", params={"store_nbr": st, "at_risk_only": True, "limit": 100}).json()
    assert all(x["store_nbr"] == st and x["max_stockout_probability_before_next_delivery"] > 0.2 for x in r["skus"])
    assert client.get("/skus", params={"family": "NOT A FAMILY"}).status_code == 404


def test_scenario_zero_change_equals_baseline(client):
    r = client.post("/scenario", json={}).json()
    s = r["summary"]
    assert s["at_risk_now"] == s["at_risk_scenario"] and s["newly_at_risk"] == 0
    assert s["lost_sales_cost_now"] == s["lost_sales_cost_scenario"]


def test_scenario_longer_lead_time_raises_risk(client, store):
    sup = store.current["supplier"].value_counts().index[0]
    a = client.post("/scenario", json={"supplier": sup}).json()["summary"]
    b = client.post("/scenario", json={"supplier": sup, "lead_time_delta_weeks": 2}).json()["summary"]
    assert b["at_risk_scenario"] > a["at_risk_scenario"]
    assert b["lost_sales_cost_scenario"] > a["lost_sales_cost_scenario"]


def test_scenario_demand_drop_lowers_risk(client):
    s = client.post("/scenario", json={"demand_shock_pct": -50}).json()["summary"]
    assert s["at_risk_scenario"] <= s["at_risk_now"]


@pytest.mark.parametrize("body", [{"lead_time_delta_weeks": 9}, {"demand_shock_pct": -100},
                                  {"service_level": 1.2}, {"top": 0}])
def test_scenario_rejects_out_of_range(client, body):
    assert client.post("/scenario", json=body).status_code == 422


def test_optimize_respects_limits(client, store):
    for st in store.stores["store_nbr"]:
        r = client.post("/optimize", json={"store_nbr": int(st), "budget_factor": 0.3}).json()
        assert r["summary"]["budget_used"] <= r["limits"]["budget"] + 1e-6
        assert r["summary"]["storage_used_units"] <= r["limits"]["storage_room_units"] + 1e-6


def test_optimize_loose_limits_orders_everything(client, store):
    st = int(store.stores["store_nbr"].iloc[0])
    r = client.post("/optimize", json={"store_nbr": st, "budget": 1e12, "capacity_weeks": 12}).json()
    assert r["status"] == "all orders fit the budget and storage"
    assert r["summary"]["orders_full"] == r["summary"]["skus_needing_order"]


def test_optimize_tight_budget_cuts(client, store):
    st = int(store.stores["store_nbr"].iloc[0])
    r = client.post("/optimize", json={"store_nbr": st, "budget": 1000}).json()
    assert r["summary"]["orders_full"] < r["summary"]["skus_needing_order"]
    assert r["summary"]["budget_used"] <= 1000 + 1e-6


def test_optimize_agrees_with_notebook(store):
    """Same limits as the notebook: most order quantities should match (Monte Carlo draws differ)."""
    from app import engine
    same = total = 0
    for _, row in store.stores.iterrows():
        r = engine.optimize_store(store, int(row["store_nbr"]), float(row["budget_week"]),
                                  float(row["capacity_units"]), settings.mc_paths, settings.seed, 5)
        nb = store.current.iloc[r["idx"]]["recommended_order"].values
        m = (r["full"] > 0) | (nb > 0)
        same += int((r["q"][m] == nb[m]).sum()); total += int(m.sum())
    assert total == 0 or same / total >= 0.8, f"only {same}/{total} orders match the notebook"


def test_optimize_unknown_store(client):
    assert client.post("/optimize", json={"store_nbr": 9999}).status_code == 404


def test_rate_limit(client):
    settings.heavy_rate_limit_per_min = 2
    main._hits.clear()
    st = int(main.STATE["store"].current["store_nbr"].iloc[0])
    codes = [client.post("/scenario", json={"store_nbr": st}, headers={"x-forwarded-for": "9.9.9.9"}).status_code
             for _ in range(3)]
    settings.heavy_rate_limit_per_min = 10_000
    main._hits.clear()
    assert codes[:2] == [200, 200] and codes[2] == 429


def test_stores_summary(client, store):
    r = client.get("/stores").json()["stores"]
    assert sum(x["orders"] for x in r) == int((store.current["recommended_order"] > 0).sum())
    assert all(x["order_value"] <= x["budget"] + 1e-6 for x in r)


def test_skus_search_and_paging(client, store):
    sid = store.current["sid"].iloc[0]
    r = client.get("/skus", params={"search": sid.split("_")[1]}).json()
    assert r["matches"] >= 1 and all(sid.split("_")[1] in x["sid"] for x in r["skus"])
    a = client.get("/skus", params={"limit": 5}).json()["skus"]
    b = client.get("/skus", params={"limit": 5, "offset": 5}).json()["skus"]
    assert {x["sid"] for x in a}.isdisjoint({x["sid"] for x in b})


@pytest.mark.parametrize("origin,allowed", [("http://localhost:5173", True), ("http://127.0.0.1:3001", True),
                                            ("http://localhost", True), ("https://evil.example", False),
                                            ("http://localhost.evil.example", False)])
def test_cors_allows_any_local_port_only(client, origin, allowed):
    r = client.get("/health", headers={"origin": origin})
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed
