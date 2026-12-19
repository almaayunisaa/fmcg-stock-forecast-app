"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export const API_READY = "restock:api-ready";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public suggestions: string[] = []) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit & { timeoutMs?: number }): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init?.timeoutMs ?? 120000); // room for a cold start
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      signal: ctrl.signal,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  } catch {
    throw new ApiError(0, "unreachable", "Can't reach the data server. Check your connection and try again.");
  } finally {
    clearTimeout(timer);
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg =
      body?.message ||
      (Array.isArray(body?.detail) ? "Some inputs are out of range." : `The server answered ${res.status}.`);
    throw new ApiError(res.status, body?.error || "error", msg, body?.suggestions || []);
  }
  return body as T;
}

export function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** GET with loading/error state; refetches when path changes. path = null skips the call. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const seq = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const d = await api<T>(path);
      if (id === seq.current) setData(d);
    } catch (e) {
      if (id === seq.current) setError(e as ApiError);
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    load();
  }, [load]);

  // When the server finishes waking up, retry anything that failed while it was asleep.
  useEffect(() => {
    const onReady = () => {
      if (error) load();
    };
    window.addEventListener(API_READY, onReady);
    return () => window.removeEventListener(API_READY, onReady);
  }, [error, load]);

  return { data, error, loading, reload: load };
}

// ------------------------------------------------------------------ response types
export type Status = "order now" | "below reorder point, order deferred (budget or storage)" | "stock sufficient";

export interface SkuRow {
  sid: string;
  store_nbr: number;
  item_nbr: number;
  family: string;
  supplier: string;
  on_hand: number;
  on_order: number;
  reorder_point: number;
  recommended_order: number;
  max_stockout_probability_before_next_delivery: number;
  status: Status;
  order_value: number;
}

export interface SkuList {
  as_of_week: string;
  matches: number;
  offset: number;
  shown: number;
  skus: SkuRow[];
}

export interface Overview {
  as_of_week: string;
  horizon_weeks: number;
  skus: number;
  stores: number[];
  families: string[];
  suppliers: { supplier: string; lead_time_mean?: number; [k: string]: unknown }[];
  orders_this_week: number;
  order_value_this_week: number;
  skus_at_risk: number;
  skus_deferred: number;
  data_note: string;
  backtest: Record<string, number | string>[];
}

export interface StoreRow {
  store_nbr: number;
  skus: number;
  orders: number;
  order_value: number;
  budget: number;
  order_units: number;
  storage_room_units: number;
  at_risk: number;
  held_back: number;
}

export interface SkuStatus {
  as_of_week: string;
  sku: SkuRow & {
    segment: string;
    lead_time_mean: number;
    unit_cost: number;
    case_pack: number;
    moq: number;
    inventory_position_before_order: number;
    order_up_to: number;
    safety_stock: number;
    expected_protection_demand: number;
  };
  weeks_ahead: {
    h: number;
    target_week: string;
    demand_p50: number;
    demand_p90: number;
    projected_stock_p50: number;
    stockout_probability: number;
    within_protection: boolean;
  }[];
}

export interface Forecast {
  model: string;
  weeks: { h: number; target_week: string; p50: number; p90: number }[];
}

export interface Explain {
  drivers_overall: { driver: string; share: number; direction: "raises" | "lowers" }[];
}

export interface ScenarioResult {
  summary: {
    skus_in_scope: number;
    at_risk_now: number;
    at_risk_scenario: number;
    newly_at_risk: number;
    lost_sales_cost_now: number;
    lost_sales_cost_scenario: number;
    extra_units_needed: number;
  };
  top_skus: {
    sid: string;
    store_nbr: number;
    family: string;
    supplier: string;
    stockout_probability_now: number;
    stockout_probability_scenario: number;
    extra_units_needed: number;
    lost_sales_cost_scenario: number;
  }[];
}

export interface OptimizeResult {
  store: number;
  status: string;
  limits: { budget: number; storage_room_units: number };
  summary: {
    skus_needing_order: number;
    orders_placed: number;
    orders_full: number;
    orders_minimal: number;
    orders_dropped: number;
    budget_used: number;
    storage_used_units: number;
    order_value: number;
  };
  orders: {
    sid: string;
    family: string;
    supplier: string;
    wanted: number;
    decision: string;
    order_qty: number;
    order_value: number;
    stockout_probability_after: number;
    cut: boolean;
  }[];
}

export interface ChatReply {
  answer: string;
  grounded: boolean;
  ungrounded_numbers: string[];
  tool_calls: { tool: string; arguments: Record<string, unknown>; ok: boolean }[];
  latency_ms: number;
  cached: boolean;
  precomputed?: boolean;
  model?: string;
}
