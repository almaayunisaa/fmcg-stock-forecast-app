# Forecast model: final report

**Model:** LightGBM  
**Horizon:** 8 weeks  
**Backtest:** 3 rolling folds of 12 test weeks each, 1807 store-item series (1781 regular, 26 intermittent).

## Why this model
LightGBM. The best challenger (Weighted blending) gained +0.6% on cal (98.75% CI -0.5% to +1.5%, won 3/3 folds), which is not a reliable gain, so LightGBM is kept.

## Why this horizon
8 weeks. Weeks 1-4: the 8-week model's loss is +0.5% vs the 4-week model (98.75% CI -0.7% to +1.8%; the upper bound may be at most +2%). Weeks 5-8: the 8-week model beats seasonal naive by +23.9% (98.75% CI +20.3% to +28.1%; lower bound must be above 0). Both conditions hold, so the longer horizon is worth it.

## Test results (reported only, scaled pinball loss, lower is better)
| segment      |   rows |   procedure |   Moving average 12 |   Seasonal naive |   LightGBM |   XGBoost |   CatBoost |   Weighted blending |   Stacking |
|:-------------|-------:|------------:|--------------------:|-----------------:|-----------:|----------:|-----------:|--------------------:|-----------:|
| all          | 488840 |      0.1269 |              0.1532 |           0.1769 |     0.1294 |    0.1274 |     0.1274 |              0.127  |     0.1274 |
| regular      | 484840 |      0.1214 |              0.1446 |           0.1683 |     0.1237 |    0.1218 |     0.1217 |              0.1215 |     0.1218 |
| intermittent |   4000 |      0.7977 |              1.1948 |           1.2274 |     0.817  |    0.8104 |     0.8205 |              0.8009 |     0.8041 |

The `regular` row is the headline: intermittent series are few and noisy, so read their row as indicative only.

- LightGBM vs Seasonal naive: +26.9% (98.75% CI +22.8% to +30.6%)
- LightGBM vs Moving average 12: +15.5% (98.75% CI +11.7% to +20.9%)
- procedure vs E1: +28.3% (98.75% CI +25.0% to +31.9%)

## Calibration
Split conformal moves pooled test coverage from 87.8% to 90.9% (target 90%); SKUs below 80% coverage go from 22.6% to 15.0%.

## Data and checks
- Cleaning: {'weeks outside first-to-last sale dropped': 21566, 'series dropped (almost never sell, or < 26 weeks before the design window ends)': 50, 'outlier weeks (> Q3 + 5 IQR of selling weeks)': 1523, 'suspected stockout weeks (censored)': 11401, 'series, regular': 1781, 'series, intermittent': 26, 'panel rows': 326091}
- Promo: P(target>0 | promo)=1.000 vs P(target>0)=0.961; dropping it changed valid loss by +1.6%; dropped: True.
- Oil: dropping it changed valid loss by +0.0%; dropped: True.
- Forecast file: 12,768 rows, 1596 series; P90 guard capped 0 rows (0.00%); P90/P50 (rows with P50 >= 1) median 1.58, max 15.01.
- Leakage audit: split boundaries and causality test passed; no suspicious correlations.
- Fit diagnostics (H=8): {'ok': 17, 'check overfitting': 1}
- Features used (26): h, lag_0, lag_1, lag_2, lag_3, lag_4, lag_5, lag_6, lag_7, roll_mean_4, roll_mean_12, roll_std_12, roll_med_12, roll_mean_52, zero_share_12, hist_mean, same_week_ly, promo_now, hol_fut, woy_fut, month_fut, family_code, item_class, perishable, store_type, cluster
- Top SHAP groups: {'rolling & level': 0.383, 'history (lags)': 0.231, 'calendar & holidays': 0.158}

## Known limitations
- No stock data: stockouts are inferred by a heuristic, so censored demand is approximate.
- No price column; only national holidays; future promotions unknown.
- Delisted weeks are removed assuming the assortment plan is known.
- New items (first sale after 2016-06-20) are outside the sample and get no forecast: a cold-start method is needed for them.
- Hyperparameters: only LightGBM complexity is chosen (3 settings); XGBoost and CatBoost use fixed settings.
- The final refit has no held-out check; its expected quality is the backtest.