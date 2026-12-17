"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, qs, useApi, type ApiError, type Overview, type SkuList, type SkuRow } from "@/lib/api";
import { familyName, units } from "@/lib/format";
import { useStore } from "@/components/Shell";
import { ErrorNote, Loading, SkuItem } from "@/components/ui";

const VIEWS = [
  { key: "all", label: "All" },
  { key: "order", label: "Order now", params: { status: "order now", sort_by: "order_value" } },
  { key: "risk", label: "May run out", params: { at_risk_only: true } },
  { key: "held", label: "Held back", params: { status: "below reorder point, order deferred (budget or storage)" } },
  { key: "ok", label: "Enough stock", params: { status: "stock sufficient", sort_by: "stock" } },
] as const;

const PAGE = 25;

function Products() {
  const router = useRouter();
  const sp = useSearchParams();
  const { store } = useStore();
  const view = VIEWS.find((v) => v.key === sp.get("view")) ?? VIEWS[0];
  const [family, setFamily] = useState<string>("");
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [rows, setRows] = useState<SkuRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const ov = useApi<Overview>("/overview");

  useEffect(() => {
    const t = setTimeout(() => setTerm(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  const base = { ...("params" in view ? view.params : {}), store_nbr: store, family: family || undefined, search: term || undefined };
  const key = JSON.stringify(base);

  async function load(offset: number) {
    setLoading(true);
    setError(null);
    try {
      const d = await api<SkuList>(`/skus${qs({ ...base, limit: PAGE, offset })}`);
      setRows((r) => (offset ? [...r, ...d.skus] : d.skus));
      setTotal(d.matches);
    } catch (e) {
      setError(e as ApiError);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const setView = (k: string) => router.replace(k === "all" ? "/products" : `/products?view=${k}`, { scroll: false });

  return (
    <div className="page">
      <div className="stack">
        <h1 className="h1">Products</h1>
        <p className="lead">{store == null ? "All stores." : `Store ${store}.`} Tap a product to see its stock, forecast and why.</p>
      </div>

      <div className="stack" style={{ gap: 14 }}>
        <div className="filters" role="group" aria-label="Show">
          {VIEWS.map((v) => (
            <button key={v.key} aria-pressed={v.key === view.key} onClick={() => setView(v.key)}>
              {v.label}
            </button>
          ))}
        </div>
        <div className="fields">
          <label className="field">
            <span>Find an item number</span>
            <input className="input" inputMode="numeric" placeholder="e.g. 1047679" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <label className="field">
            <span>Category</span>
            <select className="select" value={family} onChange={(e) => setFamily(e.target.value)}>
              <option value="">All categories</option>
              {(ov.data?.families ?? []).map((f) => (
                <option key={f} value={f}>
                  {familyName(f)}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <section className="panel panel-flush">
        <div className="panel-head">
          <h2 className="h2">{view.label === "All" ? "All products" : view.label}</h2>
          <span className="note">{total == null ? "" : `${units(total)} products`}</span>
        </div>
        {error && <div style={{ padding: 20 }}><ErrorNote error={error} retry={() => load(0)} /></div>}
        {loading && rows.length === 0 && <div style={{ padding: 20 }}><Loading lines={5} /></div>}
        {!loading && !error && total === 0 && (
          <p className="empty">No products match. Clear the search or pick another category.</p>
        )}
        {rows.length > 0 && (
          <ul className="list" style={{ marginTop: 12 }}>
            {rows.map((s) => (
              <SkuItem key={s.sid} s={s} showStore={store == null} />
            ))}
          </ul>
        )}
        {total != null && rows.length < total && (
          <div style={{ padding: 16, display: "flex", justifyContent: "center", borderTop: "1px solid var(--line)" }}>
            <button className="btn ghost" disabled={loading} onClick={() => load(rows.length)}>
              {loading ? "Loading" : `Show ${Math.min(PAGE, total - rows.length)} more`}
            </button>
          </div>
        )}
      </section>
    </div>
  );
}

export default function ProductsPage() {
  return (
    <Suspense fallback={<Loading lines={4} />}>
      <Products />
    </Suspense>
  );
}
