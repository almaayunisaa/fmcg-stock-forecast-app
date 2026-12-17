"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, useApi, type ApiError, type OptimizeResult, type Overview, type ScenarioResult, type StoreRow } from "@/lib/api";
import { familyName, money, pct, units } from "@/lib/format";
import { useStore } from "@/components/Shell";
import { DataNote, ErrorNote, Loading, Panel, UseMeter } from "@/components/ui";

function delayText(w: number) {
  if (w === 0) return "On time";
  return w > 0 ? `${w} week${w > 1 ? "s" : ""} late` : `${-w} week${w < -1 ? "s" : ""} early`;
}
function demandText(p: number) {
  if (p === 0) return "No change";
  return p > 0 ? `${p}% more` : `${-p}% less`;
}

function SupplyDemand({ initialSupplier }: { initialSupplier: string }) {
  const ov = useApi<Overview>("/overview");
  const { store } = useStore();
  const [supplier, setSupplier] = useState(initialSupplier);
  const [family, setFamily] = useState("");
  const [delay, setDelay] = useState(initialSupplier ? 2 : 0);
  const [demand, setDemand] = useState(0);
  const [res, setRes] = useState<ScenarioResult | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      const body = {
        supplier: supplier || null, family: family || null, store_nbr: store,
        lead_time_delta_weeks: delay, demand_shock_pct: demand, top: 10,
      };
      setRes(await api<ScenarioResult>("/scenario", { method: "POST", body: JSON.stringify(body) }));
    } catch (e) {
      setErr(e as ApiError);
    } finally {
      setBusy(false);
    }
  }

  const s = res?.summary;
  const unchanged = delay === 0 && demand === 0;
  return (
    <div className="stack" style={{ gap: 24 }}>
      <Panel>
        <div className="stack" style={{ gap: 18 }}>
          <div className="fields">
            <label className="field">
              <span>Supplier</span>
              <select className="select" value={supplier} onChange={(e) => setSupplier(e.target.value)}>
                <option value="">All suppliers</option>
                {(ov.data?.suppliers ?? []).map((x) => (
                  <option key={x.supplier} value={x.supplier}>{x.supplier}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Category</span>
              <select className="select" value={family} onChange={(e) => setFamily(e.target.value)}>
                <option value="">All categories</option>
                {(ov.data?.families ?? []).map((f) => (
                  <option key={f} value={f}>{familyName(f)}</option>
                ))}
              </select>
            </label>
            <div className="field">
              <span>Store</span>
              <p style={{ padding: "10px 0" }}>{store == null ? "All stores" : `Store ${store}`} <span className="note">(change it in the menu)</span></p>
            </div>
          </div>
          <div className="fields">
            <label className="slider">
              <span className="slider-top"><span className="h3">Delivery</span><b>{delayText(delay)}</b></span>
              <input type="range" min={-3} max={4} step={1} value={delay} onChange={(e) => setDelay(Number(e.target.value))} />
            </label>
            <label className="slider">
              <span className="slider-top"><span className="h3">Customers buy</span><b>{demandText(demand)}</b></span>
              <input type="range" min={-50} max={100} step={5} value={demand} onChange={(e) => setDemand(Number(e.target.value))} />
            </label>
          </div>
          <div className="row">
            <button className="btn" onClick={run} disabled={busy}>{busy ? "Working it out" : "See the impact"}</button>
            {unchanged && <span className="note">Move a slider to change delivery or demand.</span>}
          </div>
        </div>
      </Panel>

      {err && <ErrorNote error={err} retry={run} />}
      {busy && !res && <Loading lines={3} height={28} />}
      {s && res && (
        <>
          <div className="compare" aria-live="polite">
            <div>
              <p className="muted">Products that may run out</p>
              <p className="big">
                <span className="from">{s.at_risk_now} now, </span>
                <span style={{ color: s.at_risk_scenario > s.at_risk_now ? "var(--risk)" : "var(--ok)" }}>{s.at_risk_scenario}</span>
              </p>
              <p className="note">out of {units(s.skus_in_scope)} products checked</p>
            </div>
            <div>
              <p className="muted">Sales likely lost</p>
              <p className="big">{money(s.lost_sales_cost_scenario, true)}</p>
              <p className="note">{money(s.lost_sales_cost_now, true)} if nothing changes</p>
            </div>
            <div>
              <p className="muted">Extra units to order to stay safe</p>
              <p className="big">{units(s.extra_units_needed)}</p>
              <p className="note">on top of this week&apos;s orders</p>
            </div>
          </div>

          <Panel flush title="Hit hardest">
            {res.top_skus.length === 0 ? (
              <p className="empty">No product is affected.</p>
            ) : (
              <div className="scroll-x">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th className="r">Chance to run out now</th>
                      <th className="r">With this change</th>
                      <th className="r">Extra units</th>
                    </tr>
                  </thead>
                  <tbody>
                    {res.top_skus.map((r) => (
                      <tr key={r.sid}>
                        <td>
                          <Link href={`/products/${r.sid}`} style={{ fontWeight: 620 }}>Item {r.sid.split("_")[1]}</Link>
                          <div className="item-sub">{familyName(r.family)}, store {r.store_nbr}</div>
                        </td>
                        <td className="r">{pct(r.stockout_probability_now)}</td>
                        <td className="r" style={{ color: r.stockout_probability_scenario > 0.2 ? "var(--risk)" : undefined, fontWeight: 650 }}>
                          {pct(r.stockout_probability_scenario)}
                        </td>
                        <td className="r">{units(r.extra_units_needed)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
          <p className="note">
            &quot;May run out&quot; means more than a 20% chance of an empty shelf before the next delivery. Both columns use the
            same simulated weeks, so the difference comes only from your change.
          </p>
        </>
      )}
    </div>
  );
}

function BudgetSqueeze() {
  const { store, setStore, stores } = useStore();
  const st = useApi<{ stores: StoreRow[] }>("/stores");
  const target = store ?? stores[0] ?? null;
  const row = st.data?.stores.find((r) => r.store_nbr === target);
  const [share, setShare] = useState(50);
  const [weeks, setWeeks] = useState(3);
  const [res, setRes] = useState<OptimizeResult | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    if (!row) return;
    setBusy(true);
    setErr(null);
    try {
      const body = { store_nbr: row.store_nbr, budget: Math.round((row.budget * share) / 100), capacity_weeks: weeks, top: 15 };
      setRes(await api<OptimizeResult>("/optimize", { method: "POST", body: JSON.stringify(body) }));
    } catch (e) {
      setErr(e as ApiError);
    } finally {
      setBusy(false);
    }
  }

  const s = res?.summary;
  return (
    <div className="stack" style={{ gap: 24 }}>
      <Panel>
        <div className="stack" style={{ gap: 18 }}>
          <div className="fields">
            <label className="field">
              <span>Store</span>
              <select className="select" value={target ?? ""} onChange={(e) => setStore(Number(e.target.value))}>
                {stores.map((x) => (
                  <option key={x} value={x}>Store {x}</option>
                ))}
              </select>
            </label>
            <label className="slider">
              <span className="slider-top">
                <span className="h3">Budget</span>
                <b>{share}% of normal{row ? `, ${money((row.budget * share) / 100, true)}` : ""}</b>
              </span>
              <input type="range" min={10} max={150} step={5} value={share} onChange={(e) => setShare(Number(e.target.value))} />
            </label>
            <label className="slider">
              <span className="slider-top">
                <span className="h3">Space</span>
                <b>{weeks} week{weeks === 1 ? "" : "s"} of sales{weeks === 3 ? " (normal)" : ""}</b>
              </span>
              <input type="range" min={1} max={6} step={0.5} value={weeks} onChange={(e) => setWeeks(Number(e.target.value))} />
            </label>
          </div>
          <div>
            <button className="btn" onClick={run} disabled={busy || !row}>{busy ? "Planning" : "Plan the orders"}</button>
          </div>
        </div>
      </Panel>

      {err && <ErrorNote error={err} retry={run} />}
      {s && res && (
        <>
          <div className="compare" aria-live="polite">
            <div>
              <p className="muted">Orders kept in full</p>
              <p className="big">{s.orders_full} <span className="from">of {s.skus_needing_order}</span></p>
              <p className="note">{s.orders_minimal} cut down, {s.orders_dropped} dropped</p>
            </div>
            <div>
              <p className="muted">Budget</p>
              <div style={{ marginTop: 10 }}>
                <UseMeter used={s.budget_used} limit={res.limits.budget} unit={(v) => money(v, true)} />
              </div>
            </div>
            <div>
              <p className="muted">Space</p>
              <div style={{ marginTop: 10 }}>
                <UseMeter used={s.storage_used_units} limit={res.limits.storage_room_units} unit={(v) => `${units(v)} units`} />
              </div>
            </div>
          </div>
          <Panel flush title={s.orders_full === s.skus_needing_order ? "Every order fits" : "What gets cut first"}>
            <div className="scroll-x">
              <table className="table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Decision</th>
                    <th className="r">Wanted</th>
                    <th className="r">Ordered</th>
                    <th className="r">Chance to run out after</th>
                  </tr>
                </thead>
                <tbody>
                  {res.orders.map((o) => (
                    <tr key={o.sid}>
                      <td>
                        <Link href={`/products/${o.sid}`} style={{ fontWeight: 620 }}>Item {o.sid.split("_")[1]}</Link>
                        <div className="item-sub">{familyName(o.family)}</div>
                      </td>
                      <td>
                        <span className={`chip ${o.decision.startsWith("full") ? "ok" : o.decision === "none" ? "risk" : "hold"}`}>
                          {o.decision.startsWith("full") ? "Full order" : o.decision === "none" ? "Dropped" : "Cut to safe level"}
                        </span>
                      </td>
                      <td className="r">{units(o.wanted)}</td>
                      <td className="r" style={{ fontWeight: 650 }}>{units(o.order_qty)}</td>
                      <td className="r" style={{ color: o.stockout_probability_after > 0.2 ? "var(--risk)" : undefined }}>
                        {pct(o.stockout_probability_after)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <p className="note">
            When money or space is short, each product gets a full order, a smaller order up to its safe level, or none.
            The plan picks the mix with the lowest expected cost of lost sales, ordering and storage, so it can drop an
            order even when money is left if the product is unlikely to run out anyway.
          </p>
        </>
      )}
    </div>
  );
}

function WhatIf() {
  const sp = useSearchParams();
  const [mode, setMode] = useState<"supply" | "budget">(sp.get("mode") === "budget" ? "budget" : "supply");
  useEffect(() => {
    if (sp.get("mode") === "budget") setMode("budget");
  }, [sp]);
  return (
    <div className="page">
      <div className="stack">
        <h1 className="h1">What if</h1>
        <p className="lead">Test a late delivery, a jump in demand, or a tighter budget before it happens.</p>
      </div>
      <div className="seg" role="group" aria-label="Kind of change">
        <button aria-pressed={mode === "supply"} onClick={() => setMode("supply")}>Delivery and demand</button>
        <button aria-pressed={mode === "budget"} onClick={() => setMode("budget")}>Budget and space</button>
      </div>
      {mode === "supply" ? <SupplyDemand initialSupplier={sp.get("supplier") ?? ""} /> : <BudgetSqueeze />}
      <DataNote />
    </div>
  );
}

export default function WhatIfPage() {
  return (
    <Suspense fallback={<Loading lines={4} />}>
      <WhatIf />
    </Suspense>
  );
}
