"""Scenario engine: the same Monte Carlo and MIP as the inventory notebook, run on demand for a subset of SKUs.

All numbers the agent reports come from here. Nothing in this module calls an LLM.
"""
from __future__ import annotations

import numpy as np
from ortools.linear_solver import pywraplp

from .data import DataStore

Z90 = 1.2815515655446004          # standard normal 90% quantile (P90 -> log-normal spread)


def lognormal_params(store: DataStore, p50: np.ndarray, p90: np.ndarray):
    med = np.maximum(p50, 0.05)
    sig = np.log(np.maximum(p90, med * 1.0001) / med) / Z90
    return med, np.minimum(sig * store.cfg.get("spread", 1.0), store.cfg["sigma_cap"])


PATH_CHUNK = 256          # SKUs simulated at once; bounds memory so the API fits in 512 MB


def protection_paths(store: DataStore, idx: np.ndarray, n_paths: int, seed: int,
                     lead_time_delta: int = 0, demand_factor: float = 1.0):
    """Simulated demand over lead time + review for SKUs `idx`.

    Returns (baseline, scenario), each (n_paths, len(idx)). Both use the same random draws, so the difference
    between them comes from the scenario alone, not from simulation noise.
    """
    H, rho = store.horizon, float(store.cfg["rho"])
    rng = np.random.default_rng(seed)
    n = len(idx)
    # All draws are made up front, so the results do not depend on PATH_CHUNK
    common = rng.standard_normal((n_paths, n, 1))
    weekly = rng.standard_normal((n_paths, n, H))
    u = rng.random((n_paths, n))
    base, scen = np.empty((n_paths, n)), np.empty((n_paths, n))
    for start in range(0, n, PATH_CHUNK):
        part = slice(start, start + PATH_CHUNK)
        z = np.sqrt(rho) * common[:, part] + np.sqrt(1 - rho) * weekly[:, part]
        base[:, part] = _paths(store, idx[part], z, u[:, part], 0, 1.0)
        scen[:, part] = _paths(store, idx[part], z, u[:, part], lead_time_delta, demand_factor)
    return base, scen


def _paths(store: DataStore, idx: np.ndarray, z: np.ndarray, u: np.ndarray, delta: int, factor: float):
    """Demand over lead time + review for one chunk of SKUs, shape (n_paths, len(idx))."""
    H, R = store.horizon, int(store.cfg["review_weeks"])
    med, sig = lognormal_params(store, store.p50[idx] * factor, store.p90[idx] * factor)
    cs = np.cumsum(med[None] * np.exp(sig[None] * z), axis=2)
    support = np.clip(store.lt_support[idx] + delta, 1, H - R)
    k_idx = (u[..., None] > np.cumsum(store.lt_prob[idx], 1)[None]).sum(-1).clip(0, 2)
    L = np.take_along_axis(np.broadcast_to(support[None], (len(z), len(idx), 3)), k_idx[..., None], 2)[..., 0]
    k = np.clip(L + R, 1, H) - 1
    return np.take_along_axis(cs, k[..., None], 2)[..., 0]


def scenario(store: DataStore, idx: np.ndarray, lead_time_delta: int, demand_shock_pct: float,
             service_level: float, n_paths: int, seed: int) -> dict:
    """Stockout risk before the next delivery, now and under the scenario, for SKUs `idx`."""
    cur = store.current.iloc[idx]
    ip = (cur["inventory_position_before_order"] + cur["recommended_order"]).values   # after this week's order
    base, scen = protection_paths(store, idx, n_paths, seed, lead_time_delta, 1 + demand_shock_pct / 100)
    res = {}
    for name, D in (("baseline", base), ("scenario", scen)):
        short = np.maximum(D - ip[None], 0).mean(0)
        res[name] = {
            "stockout_probability": (D > ip[None]).mean(0),
            "reorder_point": np.quantile(D, service_level, axis=0),
            "expected_units_short": short,
            "lost_sales_cost": short * cur["lost_sale_cost"].values,
        }
    return {"ip": ip, **res}


def round_order(q_raw, pack, moq):
    return np.where(q_raw > 0, np.ceil(np.maximum(q_raw, moq) / pack) * pack, 0.0)


def optimize_store(store: DataStore, store_nbr: int, budget: float, capacity_units: float,
                   n_paths: int, seed: int, time_limit_s: float) -> dict:
    """This week's orders for one store: full order, minimal order (to the reorder point) or none per SKU,
    choosing by expected cost under the budget and storage limits (the notebook's P2)."""
    cur = store.current
    idx = np.where(cur["store_nbr"].values == store_nbr)[0]
    c = cur.iloc[idx]
    ip, s, S = c["inventory_position_before_order"].values, c["reorder_point"].values, c["order_up_to"].values
    pack, moq, cost = c["case_pack"].values, c["moq"].values, c["unit_cost"].values
    K, hold, pen = c["order_cost"].values, c["holding_week"].values, c["lost_sale_cost"].values
    prot = c["lead_time_mean"].values + int(store.cfg["review_weeks"])
    room = max(0.0, capacity_units - np.maximum(ip - c["mu_hist"].values * c["lead_time_mean"].values, 0).sum())

    full = round_order(np.where(ip < s, S - ip, 0.0), pack, moq)
    mini = np.minimum(round_order(np.maximum(s - ip, 0), pack, moq), full)
    need = np.where(full > 0)[0]
    choice = np.zeros(len(idx), dtype=int)                      # 0 none, 1 minimal, 2 full
    status = "nothing to order"
    if len(need):
        D, _ = protection_paths(store, idx[need], n_paths, seed)
        opts = [np.zeros(len(need)), mini[need], full[need]]

        def cost_of(q):
            cover = ip[need] + q
            return (K[need] * (q > 0) + pen[need] * np.maximum(D - cover, 0).mean(0)
                    + hold[need] * prot[need] * np.maximum(cover - D, 0).mean(0))

        costs = [cost_of(o) for o in opts]
        fits = (cost[need] @ full[need] <= budget) and (full[need].sum() <= room)
        if fits:
            choice[need] = 2
            status = "all orders fit the budget and storage"
        else:
            solver = pywraplp.Solver.CreateSolver("SCIP") or pywraplp.Solver.CreateSolver("CBC")
            solver.SetTimeLimit(int(time_limit_s * 1000))
            x = [[solver.BoolVar("") for _ in range(3)] for _ in need]
            for j in range(len(need)):
                solver.Add(solver.Sum(x[j]) == 1)
            solver.Add(solver.Sum([cost[need[j]] * opts[o][j] * x[j][o] for j in range(len(need)) for o in (1, 2)]) <= budget)
            solver.Add(solver.Sum([opts[o][j] * x[j][o] for j in range(len(need)) for o in (1, 2)]) <= room)
            solver.Minimize(solver.Sum([costs[o][j] * x[j][o] for j in range(len(need)) for o in range(3)]))
            r = solver.Solve()
            if r not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
                raise RuntimeError("optimizer found no feasible plan")
            for j in range(len(need)):
                choice[need[j]] = int(np.argmax([x[j][o].solution_value() for o in range(3)]))
            status = "budget or storage binds: some orders were cut" + ("" if r == pywraplp.Solver.OPTIMAL else
                                                                      " (time limit reached, best plan found)")
        q = np.select([choice == 2, choice == 1], [full, mini], 0.0)
        cover = ip[need] + q[need]
        p_out = np.zeros(len(idx)); p_out[need] = (D > cover[None]).mean(0)
    else:
        q = np.zeros(len(idx)); p_out = np.zeros(len(idx))
    return {"idx": idx, "q": q, "full": full, "choice": choice, "p_stockout_after": p_out,
            "budget": budget, "budget_used": float(cost @ q), "storage_room": room, "storage_used": float(q.sum()),
            "status": status}
