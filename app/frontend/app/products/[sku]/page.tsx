"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useApi, type Explain, type Forecast, type SkuStatus } from "@/lib/api";
import { DRIVER_TEXT, RISK_LINE, STATUS_HINT, familyName, money, pct, shortDate, units } from "@/lib/format";
import { ForecastChart, StockChart } from "@/components/charts";
import { DataNote, ErrorNote, Loading, Panel, RiskMeter, StatusChip } from "@/components/ui";

function planText(s: SkuStatus["sku"]) {
  const ip = s.inventory_position_before_order;
  const pos = `Stock plus what's on the way (${units(ip)})`;
  if (ip >= s.reorder_point) return `${pos} is above the safe level, so nothing is needed this week.`;
  const gap = Math.max(0, s.order_up_to - ip);
  const packs = Math.ceil(gap / s.case_pack) * s.case_pack;
  if (s.recommended_order <= 0)
    return `${pos} is below the safe level, but this week's budget or space went to products at greater risk. It will be checked again next week.`;
  let t = `${pos} is below the safe level, so the plan tops it up to ${units(s.order_up_to)}: ${units(gap)} more, in packs of ${units(s.case_pack)}.`;
  if (s.recommended_order > packs + 0.5 && s.recommended_order >= s.moq - 0.5)
    t += ` The supplier's minimum order is ${units(s.moq)}, so the order is raised to that.`;
  else if (s.recommended_order < packs - 0.5)
    t += ` Budget or space was short, so it was cut to ${units(s.recommended_order)}, enough to reach the safe level.`;
  return t;
}

export default function ProductPage() {
  const { sku } = useParams<{ sku: string }>();
  const st = useApi<SkuStatus>(`/sku/${encodeURIComponent(sku)}/status`);
  const fc = useApi<Forecast>(`/sku/${encodeURIComponent(sku)}/forecast`);
  const ex = useApi<Explain>(`/sku/${encodeURIComponent(sku)}/explain`);

  if (st.error) {
    return (
      <div className="page">
        <Link href="/products" className="back">Back to products</Link>
        <ErrorNote error={st.error} retry={st.error.status === 404 ? undefined : st.reload} />
        {st.error.suggestions.length > 0 && (
          <div className="stack">
            <p className="h3">Did you mean</p>
            <div className="filters">
              {st.error.suggestions.map((s) => (
                <Link key={s} href={`/products/${s}`} className="chip plain">
                  Item {s.split("_")[1]}, store {s.split("_")[0]}
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }
  if (!st.data) return <div className="page"><Loading lines={6} height={24} /></div>;

  const s = st.data.sku;
  const item = s.sid.split("_")[1];
  const ip = s.inventory_position_before_order;
  const ordering = s.recommended_order > 0;
  const nextWeek = st.data.weeks_ahead.find((w) => !w.within_protection);
  const lt = Math.round(s.lead_time_mean);

  return (
    <div className="page">
      <Link href="/products" className="back">Back to products</Link>

      <div className="stack" style={{ gap: 8 }}>
        <div className="row">
          <h1 className="h1">Item {item}</h1>
          <StatusChip status={s.status} />
        </div>
        <p className="lead">
          {familyName(s.family)}, store {s.store_nbr}. Supplied by {s.supplier}, usually delivers {lt} week{lt === 1 ? "" : "s"} after ordering.
        </p>
      </div>

      <section className="hero" style={{ alignItems: "stretch" }}>
        <div className="panel stack" style={{ gap: 14 }}>
          <p className="lead" style={{ color: "var(--ink)" }}>{STATUS_HINT[s.status]}</p>
          <dl className="dl">
            <dt>On the shelf</dt>
            <dd>{units(s.on_hand)}</dd>
            <dt>Already on the way</dt>
            <dd>{units(s.on_order)}</dd>
            <dt>Safe level until the next delivery</dt>
            <dd>{units(s.reorder_point)}</dd>
            <dt>Expected sales until then</dt>
            <dd>{units(s.expected_protection_demand)}</dd>
          </dl>
          <p className="note">{planText(s)}</p>
          <RiskMeter p={s.max_stockout_probability_before_next_delivery} label="Chance to run out before the next delivery" />
        </div>
        <div className={`tag ${ordering ? "" : "quiet"}`} style={{ alignSelf: "start" }}>
          <span className="tag-label">{ordering ? "Order this week" : "This week"}</span>
          <span className="tag-value">{ordering ? units(s.recommended_order) : "No order"}</span>
          <span className="tag-sub">{ordering ? `units, about ${money(s.order_value)}` : s.status === "stock sufficient" ? "stock is enough" : "held back by limits"}</span>
        </div>
      </section>

      <div className="grid-2">
        <Panel title="Expected sales per week">
          {fc.data ? <ForecastChart weeks={fc.data.weeks} /> : fc.error ? <ErrorNote error={fc.error} retry={fc.reload} /> : <Loading lines={4} />}
        </Panel>
        <Panel title="What moves this forecast">
          {ex.data ? (
            <div className="bars">
              {ex.data.drivers_overall.map((d) => (
                <div key={d.driver} className="bar-row">
                  <span>
                    {DRIVER_TEXT[d.driver] ?? d.driver}{" "}
                    <span className="muted small">{d.direction === "raises" ? "pushes it up" : "pulls it down"}</span>
                  </span>
                  <span className="r num" style={{ textAlign: "right" }}>{pct(d.share)}</span>
                  <div className="meter-track"><div className="meter-fill" style={{ width: `${d.share * 100}%` }} /></div>
                </div>
              ))}
              <p className="note">Share of the model&apos;s attention, compared with an average product. It shows what moved the number, not what causes sales.</p>
            </div>
          ) : ex.error ? (
            <ErrorNote error={ex.error} retry={ex.reload} />
          ) : (
            <Loading lines={5} />
          )}
        </Panel>
      </div>

      <Panel title="Stock in the coming weeks">
        <StockChart weeks={st.data.weeks_ahead} />
        <p className="note" style={{ marginTop: 8 }}>
          {st.data.weeks_ahead.some((w) => w.within_protection && w.stockout_probability > RISK_LINE)
            ? "Red weeks have more than a 20% chance of an empty shelf before the next order can land."
            : "No week before the next possible delivery has more than a 20% chance of an empty shelf."}
          {nextWeek ? ` From ${shortDate(nextWeek.target_week)} on, new orders can still arrive, so those weeks are lighter.` : ""}
        </p>
      </Panel>

      <div className="row">
        <Link className="btn" href={`/ask?q=${encodeURIComponent(`Why does item ${s.sid} need this order, and what drives its forecast?`)}`}>
          Ask about this product
        </Link>
        <Link className="btn ghost" href={`/what-if?supplier=${encodeURIComponent(s.supplier)}`}>
          What if {s.supplier} is late
        </Link>
      </div>

      <details className="panel">
        <summary>Numbers behind the plan</summary>
        <dl className="dl" style={{ marginTop: 14 }}>
          <dt>Safety stock (buffer above expected sales)</dt>
          <dd>{units(s.safety_stock)}</dd>
          <dt>Top-up level</dt>
          <dd>{units(s.order_up_to)}</dd>
          <dt>Pack size</dt>
          <dd>{units(s.case_pack)}</dd>
          <dt>Minimum order</dt>
          <dd>{units(s.moq)}</dd>
          <dt>Unit cost</dt>
          <dd>{money(s.unit_cost)}</dd>
          <dt>Forecast model</dt>
          <dd>{fc.data?.model ?? "–"}</dd>
        </dl>
      </details>

      <DataNote />
    </div>
  );
}
