"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { ApiError, SkuRow, Status } from "@/lib/api";
import { RISK_LINE, STATUS_TEXT, STATUS_TONE, familyName, pct, skuName, units } from "@/lib/format";

export function StatusChip({ status }: { status: Status }) {
  return <span className={`chip ${STATUS_TONE[status]}`}>{STATUS_TEXT[status]}</span>;
}

export function RiskMeter({ p, label = "Chance to run out" }: { p: number; label?: string }) {
  const w = Math.max(2, Math.min(100, p * 100));
  return (
    <div className="meter" title={`${label}: ${pct(p)}`}>
      <span className="muted">
        {label} <b style={{ color: p > RISK_LINE ? "var(--risk)" : "var(--ink)" }}>{pct(p)}</b>
      </span>
      <div className="meter-track" role="presentation">
        <div className={`meter-fill ${p > RISK_LINE ? "warn" : ""}`} style={{ width: `${w}%` }} />
      </div>
    </div>
  );
}

export function UseMeter({ used, limit, unit }: { used: number; limit: number; unit: (v: number) => string }) {
  const share = limit > 0 ? used / limit : 0;
  return (
    <div className="meter">
      <span className="muted">
        <b style={{ color: "var(--ink)" }}>{unit(used)}</b> of {unit(limit)}
      </span>
      <div className="meter-track" role="presentation">
        <div className={`meter-fill ${share > 0.98 ? "over" : ""}`} style={{ width: `${Math.min(100, share * 100)}%`, background: share > 0.98 ? undefined : "var(--ink-2)" }} />
      </div>
    </div>
  );
}

export function OrderTag({ qty, size = "mini" }: { qty: number; size?: "mini" | "big" }) {
  if (size === "mini") {
    if (qty <= 0) return <span className="note">No order</span>;
    return (
      <span className="tag mini" aria-label={`Order ${units(qty)} units`}>
        <span className="tag-value">{units(qty)}</span>
      </span>
    );
  }
  return null;
}

export function SkuItem({ s, showStore = true }: { s: SkuRow; showStore?: boolean }) {
  const n = skuName(s.sid);
  return (
    <li>
      <Link href={`/products/${s.sid}`} className="item">
        <div>
          <div className="item-title">{n.label}</div>
          <div className="item-sub">
            {familyName(s.family)}
            {showStore ? `, store ${s.store_nbr}` : ""}. {units(s.on_hand)} on the shelf
          </div>
        </div>
        <div className="meter-cell">
          <RiskMeter p={s.max_stockout_probability_before_next_delivery} />
        </div>
        <div style={{ justifySelf: "end" }}>
          {s.recommended_order > 0 ? <OrderTag qty={s.recommended_order} /> : <StatusChip status={s.status} />}
        </div>
      </Link>
    </li>
  );
}

export function Loading({ lines = 3, height = 18 }: { lines?: number; height?: number }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: lines }).map((_, i) => (
        <div key={i} className="skeleton" style={{ height, width: `${90 - i * 12}%` }} />
      ))}
    </div>
  );
}

export function ErrorNote({ error, retry }: { error: ApiError; retry?: () => void }) {
  return (
    <div className="callout error row" role="alert" style={{ justifyContent: "space-between" }}>
      <span>{error.message}</span>
      {retry && (
        <button className="btn ghost" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Panel({ title, aside, children, flush }: { title?: ReactNode; aside?: ReactNode; children: ReactNode; flush?: boolean }) {
  return (
    <section className={`panel ${flush ? "panel-flush" : ""}`}>
      {(title || aside) && (
        <div className="panel-head">
          {title && <h2 className="h2">{title}</h2>}
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

export function DataNote() {
  return (
    <p className="foot">
      Sales come from real grocery stores (Corporación Favorita, Ecuador, 2017). Suppliers, prices, lead times, budgets
      and shelf space are made up for this demo.
    </p>
  );
}
