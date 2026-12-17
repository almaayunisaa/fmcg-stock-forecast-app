# Inventory policy: report

**Chosen policy:** P2  
**Service target:** 95% cycle service level, weekly review  
**Backtest:** 19 evaluation weeks (2017-02-27 to 2017-07-03), 1807 SKUs in 5 stores

## Why this policy
P2 has the lowest total cost among policies that never break budget or capacity (P2, P1c). 68.9% lower total cost than P1c (95% CI for the reduction +66.4% to +71.0%). 3.2% lower total cost than textbook B1 (95% CI for the reduction +0.1% to +6.2%). B1 itself broke the budget in 2 and storage in 13 of 19 evaluation weeks. P2 served 99.1% of demand from stock, with no lost sale in 98.5% of SKU-weeks (target 95%).

## Backtest (evaluation weeks)
| policy   |   total cost |   holding |   ordering |   lost sales |   fill rate |   cycle service level |   avg stock value |   orders |   budget violation weeks |   capacity violation weeks |
|:---------|-------------:|----------:|-----------:|-------------:|------------:|----------------------:|------------------:|---------:|-------------------------:|---------------------------:|
| B1       |       266267 |  159313   |    24583.1 |      82370.8 |       0.984 |                 0.98  |       1.51034e+06 |    19713 |                        2 |                         13 |
| B2       |       251780 |  177412   |    16077.6 |      58289.9 |       0.989 |                 0.987 |       1.69294e+06 |    13233 |                        2 |                         18 |
| P1       |       268561 |  227787   |    14725.2 |      26048.9 |       0.995 |                 0.995 |       2.16536e+06 |    12111 |                        4 |                         18 |
| P1c      |       828470 |   90450.6 |    19475.8 |     718544   |       0.864 |                 0.864 |  880390           |    15676 |                        0 |                          0 |
| P2       |       257671 |  195897   |    18216.2 |      43558.4 |       0.991 |                 0.985 |       1.882e+06   |    14738 |                        0 |                          0 |

## Sensitivity to the synthetic budget and storage
P2 wins in 6 of 8 budget and storage settings. Where it does not: budget x1.5, storage 5 weeks -> B1; budget x1.5, storage 6 weeks -> B1. Against the best other policy that also respects the rules, P2's cost gain ranges from -0.6% to +68.9%; its 95% interval is above zero in 5 of 8 settings where such a policy exists. In 6 settings, P2 and the crude cut P1c are the only policies that respect the rules at all. P2 only differs from P1 in weeks where budget or storage binds, so its edge comes from handling constraints, not from a better forecast. The honest claim is: when budget or storage is tight, choosing which orders to cut by expected lost sales beats cutting all of them or ignoring the limit.

|   budget x busy week |   storage (weeks) | compliant   | winner   |   P2 cost gain |   gain CI low |   gain CI high | cheapest overall   | cheapest overall breaks rules   |
|---------------------:|------------------:|:------------|:---------|---------------:|--------------:|---------------:|:-------------------|:--------------------------------|
|                  1.2 |                 3 | P2, P1c     | P2       |          0.689 |         0.664 |          0.71  | B2                 | True                            |
|                  1.2 |                 4 | P2, P1c     | P2       |          0.683 |         0.66  |          0.702 | B2                 | True                            |
|                  1.2 |                 5 | P2, P1c     | P2       |          0.683 |         0.661 |          0.702 | B2                 | True                            |
|                  1.2 |                 6 | P2, P1c     | P2       |          0.683 |         0.661 |          0.702 | B2                 | True                            |
|                  1.5 |                 3 | P2, P1c     | P2       |          0.05  |         0.021 |          0.083 | B2                 | True                            |
|                  1.5 |                 4 | P2, P1c     | P2       |          0.002 |        -0.005 |          0.01  | B2                 | True                            |
|                  1.5 |                 5 | B1, P1c, P2 | B1       |         -0.006 |        -0.044 |          0.029 | B2                 | True                            |
|                  1.5 |                 6 | B1, P1c, P2 | B1       |         -0.006 |        -0.044 |          0.029 | B2                 | True                            |

## Demand over lead time (calibration of the safety-stock quantiles)
rho = 0.5, spread x1.0: on the calibration window the simulated 95% quantile of protection-period demand covered 95.4% of actual cases (14,149), the closest to target. With the forecast's own spread and independent weeks it was 92.1%.

|   spread |   0.0 |   0.25 |   0.5 |   0.75 |
|---------:|------:|-------:|------:|-------:|
|     0.5  | 0.749 |  0.787 | 0.816 |  0.837 |
|     0.6  | 0.797 |  0.835 | 0.859 |  0.879 |
|     0.7  | 0.84  |  0.872 | 0.894 |  0.91  |
|     0.85 | 0.888 |  0.913 | 0.93  |  0.94  |
|     1    | 0.921 |  0.941 | 0.954 |  0.962 |
|     1.15 | 0.945 |  0.961 | 0.969 |  0.974 |

## Current position (as of the last week)
- SKUs with an order now: 704 of 1596; order value 510,093 across stores.
- SKUs with more than 20% stockout risk before their next order can land: 16.

## Assumptions and limitations
- Suppliers, lead times, costs, MOQ, case packs, budget and capacity are synthetic (seeded), because Favorita has none.
- Demand in the backtest is the demand series with suspected stockouts imputed; true lost demand is unknown.
- Weekly demand is log-normal around the forecast P50/P90, linked across weeks by one calibrated correlation.
- The MIP decides one week at a time (no multi-week lookahead) and ignores purchase cost beyond the budget.
- Storage is checked on stock expected on the shelf when orders land, using average lead-time demand.
- Lead time + review is capped at 5 weeks because the forecast covers 8 weeks.
- Initial stock at the start of the simulation is the same textbook level for every policy.