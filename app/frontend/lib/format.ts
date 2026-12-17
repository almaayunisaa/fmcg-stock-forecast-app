import type { Status } from "./api";

const n0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const n1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

export const units = (v: number | null | undefined) => (v == null ? "–" : n0.format(Math.round(v)));
export const num1 = (v: number) => n1.format(v);

export function money(v: number | null | undefined, compact = false) {
  if (v == null) return "–";
  if (!compact && Math.abs(v) < 100) return "$" + v.toFixed(2);
  if (compact && Math.abs(v) >= 10000) {
    return "$" + new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
  }
  return "$" + n0.format(Math.round(v));
}

export function pct(p: number | null | undefined) {
  if (p == null) return "–";
  const v = p * 100;
  if (v > 0 && v < 1) return "<1%";
  return `${Math.round(v)}%`;
}

export function shortDate(iso: string) {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export function longDate(iso: string) {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}

export function familyName(f: string) {
  return f
    .toLowerCase()
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace(/ i$/i, "");
}

export function skuName(sid: string) {
  const [store, item] = sid.split("_");
  return { item, store, label: `Item ${item}` };
}

export const STATUS_TEXT: Record<Status, string> = {
  "order now": "Order now",
  "below reorder point, order deferred (budget or storage)": "Held back",
  "stock sufficient": "Enough stock",
};

export const STATUS_HINT: Record<Status, string> = {
  "order now": "Stock will fall below the safe level before the next delivery.",
  "below reorder point, order deferred (budget or storage)":
    "Stock is below the safe level, but this week's budget or shelf space went to products that need it more.",
  "stock sufficient": "Current stock plus open orders covers demand until the next delivery.",
};

export const STATUS_TONE: Record<Status, "order" | "hold" | "ok"> = {
  "order now": "order",
  "below reorder point, order deferred (budget or storage)": "hold",
  "stock sufficient": "ok",
};

export const RISK_LINE = 0.2;

export const DRIVER_TEXT: Record<string, string> = {
  "recent sales (lags)": "Sales in the last few weeks",
  "sales level and trend": "Usual sales level and trend",
  "same week last year": "Same week last year",
  "calendar and holidays": "Calendar and holidays",
  "promotion": "Promotions",
  "item and store": "Product and store",
  "weeks ahead": "How far ahead the week is",
};

export const TOOL_TEXT: Record<string, string> = {
  get_overview: "Read the weekly summary",
  list_skus: "Searched products",
  get_inventory_status: "Checked stock",
  get_forecast: "Read the forecast",
  explain_forecast: "Read what drives the forecast",
  run_scenario: "Ran a what-if",
  optimize_replenishment: "Planned the orders",
};
