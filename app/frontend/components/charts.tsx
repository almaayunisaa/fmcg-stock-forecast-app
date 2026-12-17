"use client";

import { useEffect, useRef, useState } from "react";
import { RISK_LINE, pct, shortDate, units } from "@/lib/format";

const PAD = { l: 44, r: 16, t: 12, b: 28 };

/** Draw charts at the container's real pixel width so text stays 12px on phones and wide screens. */
function useWidth(fallback = 640) {
  const ref = useRef<HTMLElement>(null);
  const [w, setW] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Show every label when there is room, otherwise every other one. */
const showLabel = (i: number, n: number, W: number) => W / n >= 56 || i % 2 === 0;

function ticks(max: number, min = 0) {
  const span = max - min || 1;
  const raw = span / 3;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(v);
  return out;
}

const short = (v: number) => (Math.abs(v) >= 1000 ? `${Math.round(v / 100) / 10}k` : units(v));

/** Weekly demand: the likely value (P50) and a high-demand week (P90) as a band above it. */
export function ForecastChart({ weeks }: { weeks: { target_week: string; p50: number; p90: number }[] }) {
  const [ref, W] = useWidth();
  const H = W < 480 ? 200 : 230;
  const max = Math.max(...weeks.map((w) => w.p90), 1) * 1.08;
  const iw = W - PAD.l - PAD.r;
  const ih = H - PAD.t - PAD.b;
  const x = (i: number) => PAD.l + (weeks.length === 1 ? iw / 2 : (i / (weeks.length - 1)) * iw);
  const y = (v: number) => PAD.t + ih - (v / max) * ih;
  const band =
    weeks.map((w, i) => `${i ? "L" : "M"}${x(i)},${y(w.p90)}`).join("") +
    weeks
      .slice()
      .reverse()
      .map((w, j) => `L${x(weeks.length - 1 - j)},${y(w.p50)}`)
      .join("") +
    "Z";
  const line = weeks.map((w, i) => `${i ? "L" : "M"}${x(i)},${y(w.p50)}`).join("");
  return (
    <figure style={{ margin: 0 }} ref={ref}>
      <svg className="chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Weekly demand forecast">
        {ticks(max).map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="var(--line)" />
            <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end">
              {short(t)}
            </text>
          </g>
        ))}
        <path d={band} fill="var(--ink)" opacity={0.1} />
        <path d={line} fill="none" stroke="var(--ink)" strokeWidth={2.5} />
        {weeks.map((w, i) => (
          <g key={w.target_week}>
            <circle cx={x(i)} cy={y(w.p50)} r={3.5} fill="var(--ink)">
              <title>{`${shortDate(w.target_week)}: likely ${units(w.p50)}, busy week up to ${units(w.p90)}`}</title>
            </circle>
            {showLabel(i, weeks.length, W) && (
              <text x={x(i)} y={H - 8} textAnchor={i === weeks.length - 1 ? "end" : i === 0 ? "start" : "middle"}>
                {shortDate(w.target_week)}
              </text>
            )}
          </g>
        ))}
      </svg>
      <figcaption className="legend">
        <span>
          <i style={{ background: "var(--ink)", height: 3 }} />
          Likely sales
        </span>
        <span>
          <i style={{ background: "var(--ink)", opacity: 0.15 }} />
          Up to this in a busy week (9 weeks in 10 stay below)
        </span>
      </figcaption>
    </figure>
  );
}

/** Stock expected at the end of each week if sales are as likely, with the chance of running out. */
export function StockChart({
  weeks,
}: {
  weeks: { target_week: string; projected_stock_p50: number; stockout_probability: number; within_protection: boolean }[];
}) {
  const [ref, W] = useWidth();
  const H = W < 480 ? 200 : 240;
  const vals = weeks.map((w) => w.projected_stock_p50);
  const max = Math.max(...vals, 1) * 1.1;
  const min = Math.min(0, ...vals) * 1.1;
  const iw = W - PAD.l - PAD.r;
  const ih = H - PAD.t - PAD.b;
  const bw = Math.min(56, (iw / weeks.length) * 0.62);
  const x = (i: number) => PAD.l + (i + 0.5) * (iw / weeks.length);
  const y = (v: number) => PAD.t + ((max - v) / (max - min)) * ih;
  return (
    <figure style={{ margin: 0 }} ref={ref}>
      <svg className="chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Expected stock by week">
        {ticks(max, min).map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke={t === 0 ? "var(--ink-2)" : "var(--line)"} />
            <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end">
              {short(t)}
            </text>
          </g>
        ))}
        {weeks.map((w, i) => {
          const v = w.projected_stock_p50;
          const risky = w.within_protection && w.stockout_probability > RISK_LINE;
          const fill = risky ? "var(--risk)" : "var(--ink-2)";
          return (
            <g key={w.target_week} opacity={w.within_protection ? 1 : 0.35}>
              <rect x={x(i) - bw / 2} y={Math.min(y(v), y(0))} width={bw} height={Math.max(1, Math.abs(y(v) - y(0)))} rx={3} fill={fill}>
                <title>{`${shortDate(w.target_week)}: about ${units(v)} left, ${pct(w.stockout_probability)} chance to run out`}</title>
              </rect>
              {showLabel(i, weeks.length, W) && (
                <text x={x(i)} y={H - 8} textAnchor="middle">
                  {shortDate(w.target_week)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <figcaption className="legend">
        <span>
          <i style={{ background: "var(--ink-2)" }} />
          Stock left at week end
        </span>
        <span>
          <i style={{ background: "var(--risk)" }} />
          Over 20% chance to run out
        </span>
        <span>
          <i style={{ background: "var(--ink-2)", opacity: 0.35 }} />
          After the next delivery could arrive (more orders will come)
        </span>
      </figcaption>
    </figure>
  );
}
