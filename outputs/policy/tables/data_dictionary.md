# Backend tables

- `policy_current.parquet`: One row per SKU: stock now, open orders, reorder point, order-up-to level, safety stock, recommended order.
- `projection.parquet`: One row per SKU and week ahead: forecast P50/P90, projected stock under P50, stockout probability, and whether the week is before the next order can land (only those weeks carry a meaningful risk).
- `forecast.parquet`: The forecast file from the forecast notebook (P50, raw and calibrated P90).
- `shap_sku.parquet`: Grouped SHAP contribution and share per SKU and week ahead, with the top driver and its direction.
- `sku_params.parquet`: Synthetic item parameters: supplier, unit cost, case pack, MOQ, costs, historic mean demand.
- `suppliers.parquet`: Synthetic suppliers and their mean lead time.
- `stores.parquet`: Weekly budget and storage capacity per store.
- `backtest_policies.parquet`: Backtest result per policy (cost, fill rate, service level, violations).
- `lt_support.npy / lt_prob.npy`: Lead-time distribution per SKU (rows in sku_params order).
- `engine_config.json`: Parameters the scenario engine needs (rho, service level, horizon).
