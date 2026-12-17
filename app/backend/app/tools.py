"""Business functions behind the API and, later, the LLM agent's tools.

Every function returns plain JSON-able data. The agent must quote numbers only from these results.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import engine
from .config import settings
from .data import DataStore

RISK_THRESHOLD = 0.2


class ToolError(Exception):
    def __init__(self, code: str, message: str, suggestions: list | None = None, status: int = 404):
        super().__init__(message)
        self.code, self.message, self.suggestions, self.status = code, message, suggestions or [], status

    def as_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "suggestions": self.suggestions}


def _r(x, nd=2):
    if isinstance(x, (float, np.floating)):
        return None if np.isnan(x) else round(float(x), nd)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (pd.Timestamp,)):
        return str(x.date())
    return x


def _records(df: pd.DataFrame, nd=2) -> list[dict]:
    return [{k: _r(v, nd) for k, v in row.items()} for row in df.to_dict(orient="records")]


def _resolve(store: DataStore, sku: str) -> int:
    sku = str(sku).strip()
    if sku in store.pos:
        return store.pos[sku]
    item = sku.split("_")[-1]
    same_item = [s for s in store.pos if s.endswith("_" + item)]
    hint = same_item[:5] or list(store.pos)[:5]
    raise ToolError("sku_not_found", f"No live SKU '{sku}'. SKUs are written store_item, e.g. '{list(store.pos)[0]}'.", hint)


def _scope(store: DataStore, supplier=None, family=None, store_nbr=None) -> np.ndarray:
    c = store.current
    m = np.ones(len(c), bool)
    if supplier:
        if supplier not in set(c["supplier"]):
            raise ToolError("unknown_supplier", f"Unknown supplier '{supplier}'.", sorted(c["supplier"].unique()))
        m &= c["supplier"].values == supplier
    if family:
        fam = family.upper()
        if fam not in set(c["family"]):
            raise ToolError("unknown_family", f"Unknown product family '{family}'.", sorted(c["family"].unique()))
        m &= c["family"].values == fam
    if store_nbr is not None:
        if int(store_nbr) not in set(c["store_nbr"]):
            raise ToolError("unknown_store", f"Unknown store {store_nbr}.", sorted(int(x) for x in c["store_nbr"].unique()))
        m &= c["store_nbr"].values == int(store_nbr)
    idx = np.where(m)[0]
    if not len(idx):
        raise ToolError("empty_scope", "No SKU matches that combination of supplier, family and store.")
    return idx


# ------------------------------------------------------------------------------------------------ tools
def get_overview(store: DataStore) -> dict:
    c = store.current
    at_risk = c["max_stockout_probability_before_next_delivery"] > RISK_THRESHOLD
    return {
        "as_of_week": store.as_of, "horizon_weeks": store.horizon, "policy": store.cfg["policy"],
        "service_level_target": store.cfg["target_csl"],
        "skus": int(len(c)), "stores": sorted(int(s) for s in c["store_nbr"].unique()),
        "families": sorted(c["family"].unique()), "suppliers": _records(store.suppliers),
        "orders_this_week": int((c["recommended_order"] > 0).sum()),
        "order_value_this_week": _r(c["order_value"].sum()),
        "skus_at_risk": int(at_risk.sum()),
        "skus_deferred": int((c["status"] == "below reorder point, order deferred (budget or storage)").sum()),
        "risk_definition": f"stockout probability above {RISK_THRESHOLD:.0%} before the next delivery can arrive",
        "store_limits": _records(store.stores[["store_nbr", "budget_week", "capacity_units"]]),
        "backtest": _records(store.backtest, 4),
        "data_note": "Sales are real (Favorita). Suppliers, costs, lead times, budgets and storage are synthetic.",
    }


def list_skus(store: DataStore, store_nbr=None, family=None, supplier=None, status=None,
              at_risk_only: bool = False, sort_by: str = "risk", limit: int = 20, offset: int = 0,
              search: str | None = None) -> dict:
    idx = _scope(store, supplier, family, store_nbr)
    c = store.current.iloc[idx]
    if search:
        c = c[c["sid"].str.contains(str(search).strip(), regex=False)]
    if at_risk_only:
        c = c[c["max_stockout_probability_before_next_delivery"] > RISK_THRESHOLD]
    if status:
        c = c[c["status"] == status]
    key = {"risk": "max_stockout_probability_before_next_delivery", "order_value": "order_value",
           "stock": "on_hand"}.get(sort_by, "max_stockout_probability_before_next_delivery")
    c = c.sort_values(key, ascending=(sort_by == "stock"))
    cols = ["sid", "store_nbr", "item_nbr", "family", "supplier", "on_hand", "on_order", "reorder_point",
            "recommended_order", "max_stockout_probability_before_next_delivery", "status"]
    page = c[cols + ["order_value"]].iloc[offset: offset + limit]
    return {"as_of_week": store.as_of, "matches": int(len(c)), "offset": int(offset), "shown": int(len(page)),
            "skus": _records(page)}


def store_summary(store: DataStore) -> dict:
    """Per store: orders this week, order value vs budget, storage use vs room, products at risk or held back."""
    c, rows = store.current, []
    st = store.stores.set_index("store_nbr")
    for s_, g in c.groupby("store_nbr"):
        stock_on_shelf = float((g["inventory_position_before_order"] - g["mu_hist"] * g["lead_time_mean"]).clip(lower=0).sum())
        room = max(0.0, float(st.loc[s_, "capacity_units"]) - stock_on_shelf)
        rows.append({"store_nbr": int(s_), "skus": int(len(g)), "orders": int((g["recommended_order"] > 0).sum()),
                     "order_value": _r(g["order_value"].sum()), "budget": _r(st.loc[s_, "budget_week"]),
                     "order_units": _r(g["recommended_order"].sum(), 0), "storage_room_units": _r(room, 0),
                     "at_risk": int((g["max_stockout_probability_before_next_delivery"] > RISK_THRESHOLD).sum()),
                     "held_back": int((g["status"] == "below reorder point, order deferred (budget or storage)").sum())})
    return {"as_of_week": store.as_of, "stores": rows}


def get_inventory_status(store: DataStore, sku: str) -> dict:
    i = _resolve(store, sku)
    row = store.current.iloc[i]
    proj = store.projection[store.projection["sid"] == row["sid"]].sort_values("h")
    keep = ["sid", "store_nbr", "item_nbr", "family", "segment", "supplier", "lead_time_mean", "unit_cost",
            "case_pack", "moq", "on_hand", "on_order", "inventory_position_before_order", "reorder_point",
            "order_up_to", "safety_stock", "expected_protection_demand", "recommended_order", "order_value",
            "max_stockout_probability_before_next_delivery", "status"]
    return {"as_of_week": store.as_of, "sku": {k: _r(row[k]) for k in keep},
            "weeks_ahead": _records(proj[["h", "target_week", "demand_p50", "demand_p90", "projected_stock_p50",
                                          "stockout_probability", "within_protection"]]),
            "notes": ["reorder_point = 95% quantile of demand over lead time + review",
                      "weeks with within_protection = false will get further orders, so their risk is not final"]}


def get_forecast(store: DataStore, sku: str) -> dict:
    i = _resolve(store, sku)
    f = store.forecast[store.forecast["sid"] == store.current["sid"].iloc[i]].sort_values("h")
    return {"as_of_week": store.as_of, "sku": store.current["sid"].iloc[i], "model": f["model"].iloc[0],
            "weeks": _records(f[["h", "target_week", "p50", "p90"]]),
            "notes": ["p50 = median demand (units/week)", "p90 = 9 in 10 weeks demand stays below this (calibrated)"]}


def explain_forecast(store: DataStore, sku: str) -> dict:
    i = _resolve(store, sku)
    s = store.shap[store.shap["sid"] == store.current["sid"].iloc[i]].sort_values("h")
    contrib = [c for c in s.columns if c.startswith("contrib: ")]
    mean_abs = s[contrib].abs().mean().sort_values(ascending=False)
    total = mean_abs.sum() or 1.0
    overall = [{"driver": k.replace("contrib: ", ""), "share": _r(v / total, 3),
                "direction": "raises" if s[k].mean() > 0 else "lowers"} for k, v in mean_abs.items()]
    weekly = [{"h": int(r["h"]), "target_week": _r(r["target_week"]), "top_driver": r["top_driver"],
               "direction": r["top_driver_direction"]} for _, r in s.iterrows()]
    return {"as_of_week": store.as_of, "sku": store.current["sid"].iloc[i], "drivers_overall": overall[:5],
            "top_driver_by_week": weekly,
            "notes": ["Grouped SHAP of the LightGBM P50 model, relative to the model's average forecast.",
                      "Shows what moved the forecast, not what causes demand."]}


def run_scenario(store: DataStore, supplier=None, family=None, store_nbr=None, lead_time_delta_weeks: int = 0,
                 demand_shock_pct: float = 0.0, service_level: float | None = None, top: int = 15) -> dict:
    if not -3 <= int(lead_time_delta_weeks) <= 4:
        raise ToolError("out_of_range", "lead_time_delta_weeks must be between -3 and +4.", status=422)
    if not -90 <= float(demand_shock_pct) <= 300:
        raise ToolError("out_of_range", "demand_shock_pct must be between -90 and +300.", status=422)
    csl = float(service_level or store.cfg["target_csl"])
    if not 0.5 <= csl <= 0.995:
        raise ToolError("out_of_range", "service_level must be between 0.5 and 0.995.", status=422)
    idx = _scope(store, supplier, family, store_nbr)
    r = engine.scenario(store, idx, int(lead_time_delta_weeks), float(demand_shock_pct), csl,
                        settings.mc_paths, settings.seed)
    c = store.current.iloc[idx]
    df = pd.DataFrame({
        "sid": c["sid"].values, "store_nbr": c["store_nbr"].values, "family": c["family"].values,
        "supplier": c["supplier"].values, "inventory_position": r["ip"],
        "stockout_probability_now": r["baseline"]["stockout_probability"],
        "stockout_probability_scenario": r["scenario"]["stockout_probability"],
        "reorder_point_now": r["baseline"]["reorder_point"],
        "reorder_point_scenario": r["scenario"]["reorder_point"],
        "units_short_scenario": r["scenario"]["expected_units_short"],
        "lost_sales_cost_scenario": r["scenario"]["lost_sales_cost"]})
    df["extra_units_needed"] = np.maximum(df["reorder_point_scenario"] - df["inventory_position"], 0)
    df = df.sort_values(["stockout_probability_scenario", "lost_sales_cost_scenario"], ascending=False)
    risk_now = int((df["stockout_probability_now"] > RISK_THRESHOLD).sum())
    risk_scen = int((df["stockout_probability_scenario"] > RISK_THRESHOLD).sum())
    return {
        "as_of_week": store.as_of,
        "scenario": {"supplier": supplier, "family": family, "store": store_nbr,
                     "lead_time_delta_weeks": int(lead_time_delta_weeks), "demand_shock_pct": float(demand_shock_pct),
                     "service_level": csl},
        "summary": {"skus_in_scope": int(len(df)), "at_risk_now": risk_now, "at_risk_scenario": risk_scen,
                    "newly_at_risk": int(((df["stockout_probability_scenario"] > RISK_THRESHOLD)
                                          & (df["stockout_probability_now"] <= RISK_THRESHOLD)).sum()),
                    "lost_sales_cost_now": _r(r["baseline"]["lost_sales_cost"].sum()),
                    "lost_sales_cost_scenario": _r(df["lost_sales_cost_scenario"].sum()),
                    "extra_units_needed": _r(df["extra_units_needed"].sum(), 0)},
        "top_skus": _records(df.head(top), 3),
        "notes": [f"at risk = stockout probability above {RISK_THRESHOLD:.0%} before the next delivery",
                  "inventory position includes this week's recommended order",
                  f"lead time + review is capped at the {store.horizon}-week forecast horizon",
                  "baseline and scenario share the same random draws, so differences are due to the scenario"],
    }


def optimize_replenishment(store: DataStore, store_nbr: int, budget: float | None = None,
                           budget_factor: float | None = None, capacity_weeks: float | None = None,
                           top: int = 20) -> dict:
    st = store.stores.set_index("store_nbr")
    if int(store_nbr) not in st.index:
        raise ToolError("unknown_store", f"Unknown store {store_nbr}.", [int(x) for x in st.index])
    row = st.loc[int(store_nbr)]
    if budget is not None and budget_factor is not None:
        raise ToolError("ambiguous", "Give either budget or budget_factor, not both.", status=422)
    if budget is not None:
        if budget < 0:
            raise ToolError("out_of_range", "budget must be zero or more.", status=422)
        b = float(budget)
    elif budget_factor is not None:
        if not 0.1 <= budget_factor <= 5:
            raise ToolError("out_of_range", "budget_factor must be between 0.1 and 5.", status=422)
        b = float(budget_factor) * float(row["busy_week_value"])
    else:
        b = float(row["budget_week"])
    if capacity_weeks is not None and not 0.5 <= capacity_weeks <= 12:
        raise ToolError("out_of_range", "capacity_weeks must be between 0.5 and 12.", status=422)
    cap = float(capacity_weeks) * float(row["weekly_demand_units"]) if capacity_weeks is not None else float(row["capacity_units"])
    r = engine.optimize_store(store, int(store_nbr), b, cap, settings.mc_paths, settings.seed, settings.mip_time_limit_s)
    c = store.current.iloc[r["idx"]]
    names = np.array(["none", "minimal (to reorder point)", "full (to order-up-to)"])
    df = pd.DataFrame({"sid": c["sid"].values, "family": c["family"].values, "supplier": c["supplier"].values,
                       "inventory_position": c["inventory_position_before_order"].values,
                       "reorder_point": c["reorder_point"].values, "wanted": r["full"], "decision": names[r["choice"]],
                       "order_qty": r["q"], "order_value": r["q"] * c["unit_cost"].values,
                       "stockout_probability_after": r["p_stockout_after"]})
    wanted = df[df["wanted"] > 0].copy()
    wanted["cut"] = wanted["order_qty"] < wanted["wanted"]
    return {
        "as_of_week": store.as_of, "store": int(store_nbr), "status": r["status"],
        "limits": {"budget": _r(b), "storage_room_units": _r(r["storage_room"], 0)},
        "summary": {"skus_needing_order": int(len(wanted)), "orders_placed": int((wanted["order_qty"] > 0).sum()),
                    "orders_full": int((wanted["decision"] == names[2]).sum()),
                    "orders_minimal": int((wanted["decision"] == names[1]).sum()),
                    "orders_dropped": int((wanted["decision"] == names[0]).sum()), "budget_used": _r(r["budget_used"]),
                    "storage_used_units": _r(r["storage_used"], 0), "order_value": _r(df["order_value"].sum())},
        "orders": _records(wanted.assign(_rank=wanted["decision"].map({names[0]: 0, names[1]: 1, names[2]: 2}),
                                          _val=wanted["wanted"] * c.set_index("sid").loc[wanted["sid"], "unit_cost"].values)
                           .sort_values(["_rank", "_val"], ascending=[True, False])
                           .drop(columns=["_rank", "_val"]).head(top), 3),
        "notes": ["options per SKU: full order, minimal order to the reorder point, or none",
                  "choice minimizes order cost + expected lost sales + holding, within budget and storage",
                  "storage counts stock expected on the shelf when orders land"],
    }


# ------------------------------------------------------------------------------------------------ specs
TOOL_SPECS = [
    {"name": "get_overview",
     "description": "Snapshot of the whole system: as-of week, stores, families, suppliers, orders this week, "
                    "SKUs at risk, store limits and the policy backtest. Use first when the question is general.",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "list_skus",
     "description": "Find SKUs by store, family, supplier or status, sorted by risk, order value or stock.",
     "parameters": {"type": "object", "properties": {
         "store_nbr": {"type": "integer"}, "family": {"type": "string"}, "supplier": {"type": "string"},
         "status": {"type": "string", "enum": ["order now", "below reorder point, order deferred (budget or storage)",
                                               "stock sufficient"]},
         "at_risk_only": {"type": "boolean"}, "sort_by": {"type": "string", "enum": ["risk", "order_value", "stock"]},
         "search": {"type": "string", "description": "part of a SKU id"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "additionalProperties": False}},
    {"name": "get_inventory_status",
     "description": "Stock, open orders, reorder point, safety stock, this week's recommended order and week-by-week "
                    "projected stock and stockout probability for one SKU (written store_item, e.g. 44_1047679).",
     "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"],
                    "additionalProperties": False}},
    {"name": "get_forecast",
     "description": "Weekly demand forecast (P50 and calibrated P90) for one SKU over the forecast horizon.",
     "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"],
                    "additionalProperties": False}},
    {"name": "explain_forecast",
     "description": "What drives one SKU's forecast: grouped SHAP shares and direction (recent sales, sales level, "
                    "seasonality, calendar and holidays, promotion, item and store).",
     "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"],
                    "additionalProperties": False}},
    {"name": "run_scenario",
     "description": "What-if: change supplier lead time (weeks) and/or demand (%) for a supplier, family or store, "
                    "and get stockout risk before the next delivery now vs under the scenario, with the SKUs most at risk.",
     "parameters": {"type": "object", "properties": {
         "supplier": {"type": "string"}, "family": {"type": "string"}, "store_nbr": {"type": "integer"},
         "lead_time_delta_weeks": {"type": "integer", "minimum": -3, "maximum": 4},
         "demand_shock_pct": {"type": "number", "minimum": -90, "maximum": 300},
         "service_level": {"type": "number", "minimum": 0.5, "maximum": 0.995},
         "top": {"type": "integer", "minimum": 1, "maximum": 50}}, "additionalProperties": False}},
    {"name": "optimize_replenishment",
     "description": "This week's order plan for one store under a budget (absolute, or a multiple of a busy week's "
                    "demand value) and storage (weeks of average demand). Shows which orders are cut when limits bind.",
     "parameters": {"type": "object", "properties": {
         "store_nbr": {"type": "integer"}, "budget": {"type": "number", "minimum": 0},
         "budget_factor": {"type": "number", "minimum": 0.1, "maximum": 5},
         "capacity_weeks": {"type": "number", "minimum": 0.5, "maximum": 12},
         "top": {"type": "integer", "minimum": 1, "maximum": 100}},
         "required": ["store_nbr"], "additionalProperties": False}},
]

FUNCS = {"get_overview": get_overview, "list_skus": list_skus, "get_inventory_status": get_inventory_status,
         "get_forecast": get_forecast, "explain_forecast": explain_forecast, "run_scenario": run_scenario,
         "optimize_replenishment": optimize_replenishment}


def call_tool(store: DataStore, name: str, args: dict) -> dict:
    """Single entry point the agent will use: unknown tools and bad arguments come back as errors, not crashes."""
    if name not in FUNCS:
        return ToolError("unknown_tool", f"No tool named {name}.", list(FUNCS), 400).as_dict()
    try:
        return FUNCS[name](store, **(args or {}))
    except ToolError as e:
        return e.as_dict()
    except TypeError as e:
        return {"error": "bad_arguments", "message": str(e), "suggestions": []}
