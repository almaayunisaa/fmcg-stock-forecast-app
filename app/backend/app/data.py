"""Loads the precomputed tables from the inventory notebook once, checks them, and indexes them."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

REQUIRED = ["policy_current.parquet", "projection.parquet", "forecast.parquet", "shap_sku.parquet",
            "sku_params.parquet", "suppliers.parquet", "stores.parquet", "backtest_policies.parquet",
            "lt_support.npy", "lt_prob.npy", "engine_config.json"]


@dataclass
class DataStore:
    cfg: dict
    current: pd.DataFrame          # one row per live SKU, in engine order
    params: pd.DataFrame           # all SKUs from sku_params (lead-time arrays follow this order)
    forecast: pd.DataFrame
    projection: pd.DataFrame
    shap: pd.DataFrame
    suppliers: pd.DataFrame
    stores: pd.DataFrame
    backtest: pd.DataFrame
    p50: np.ndarray                # (n_live, H)
    p90: np.ndarray                # (n_live, H)
    lt_support: np.ndarray         # (n_live, 3)
    lt_prob: np.ndarray            # (n_live, 3)
    pos: dict = field(default_factory=dict)   # sid -> row in `current`

    @property
    def horizon(self) -> int:
        return int(self.cfg["horizon"])

    @property
    def as_of(self) -> str:
        return str(self.cfg["as_of_week"])


def load(data_dir) -> DataStore:
    data_dir = Path(data_dir)
    missing = [f for f in REQUIRED if not (data_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing data files in {data_dir}: {missing}. "
                                "Copy outputs/policy/tables/ from the inventory notebook (scripts/copy_tables.py).")
    cfg = json.loads((data_dir / "engine_config.json").read_text())
    H = int(cfg["horizon"])
    params = pd.read_parquet(data_dir / "sku_params.parquet").reset_index(drop=True)
    current = pd.read_parquet(data_dir / "policy_current.parquet")
    forecast = pd.read_parquet(data_dir / "forecast.parquet")
    projection = pd.read_parquet(data_dir / "projection.parquet")
    shap = pd.read_parquet(data_dir / "shap_sku.parquet")
    lt_support_all = np.load(data_dir / "lt_support.npy")
    lt_prob_all = np.load(data_dir / "lt_prob.npy")
    assert len(lt_support_all) == len(params) == len(lt_prob_all), "lead-time arrays must follow sku_params order"

    # Engine order = current table order; bring per-SKU cost parameters alongside
    extra = ["mu_hist", "order_cost", "holding_week", "lost_sale_cost", "perishable"]
    current = current.merge(params[["sid"] + extra], on="sid", how="left").reset_index(drop=True)
    assert current["sid"].is_unique and current[extra[:4]].notna().all().all(), "policy_current and sku_params disagree"
    param_pos = {s: i for i, s in enumerate(params["sid"])}
    rows = np.array([param_pos[s] for s in current["sid"]])

    for df in (forecast, projection, shap):
        for c in ("week", "target_week"):
            if c in df:
                df[c] = pd.to_datetime(df[c])
    fc = forecast[forecast["sid"].isin(current["sid"])]
    p50 = fc.pivot(index="sid", columns="h", values="p50").reindex(index=current["sid"], columns=range(1, H + 1))
    p90 = fc.pivot(index="sid", columns="h", values="p90").reindex(index=current["sid"], columns=range(1, H + 1))
    assert not p50.isna().any().any(), "forecast is missing weeks for some live SKUs"

    # Status of each SKU against its reorder point, and its near-term risk
    risk = (projection[projection["within_protection"]].groupby("sid")["stockout_probability"].max()
            .reindex(current["sid"]).fillna(0.0).values)
    current["max_stockout_probability_before_next_delivery"] = risk
    below = current["inventory_position_before_order"] < current["reorder_point"]
    current["status"] = np.select(
        [below & (current["recommended_order"] > 0), below & (current["recommended_order"] <= 0)],
        ["order now", "below reorder point, order deferred (budget or storage)"], "stock sufficient")

    store = DataStore(
        cfg=cfg, current=current, params=params, forecast=forecast, projection=projection, shap=shap,
        suppliers=pd.read_parquet(data_dir / "suppliers.parquet"),
        stores=pd.read_parquet(data_dir / "stores.parquet"),
        backtest=pd.read_parquet(data_dir / "backtest_policies.parquet"),
        p50=p50.values.astype(float), p90=p90.values.astype(float),
        lt_support=lt_support_all[rows], lt_prob=lt_prob_all[rows],
        pos={s: i for i, s in enumerate(current["sid"])},
    )
    return store
