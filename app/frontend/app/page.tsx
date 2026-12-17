"use client";

import Link from "next/link";
import { qs, useApi, type Overview, type SkuList, type StoreRow } from "@/lib/api";
import { longDate, money, units } from "@/lib/format";
import { useStore } from "@/components/Shell";
import { DataNote, ErrorNote, Loading, Panel, SkuItem, UseMeter } from "@/components/ui";

export default function Today() {
  const { store, setStore } = useStore();
  const ov = useApi<Overview>("/overview");
  const st = useApi<{ stores: StoreRow[] }>("/stores");
  const risky = useApi<SkuList>(`/skus${qs({ at_risk_only: true, limit: 8, store_nbr: store })}`);
  const big = useApi<SkuList>(`/skus${qs({ status: "order now", sort_by: "order_value", limit: 6, store_nbr: store })}`);
  const fine = useApi<SkuList>(`/skus${qs({ status: "stock sufficient", limit: 1, store_nbr: store })}`);

  const rows = st.data?.stores ?? [];
  const scope = store == null ? null : rows.find((r) => r.store_nbr === store);
  const orders = scope ? scope.orders : ov.data?.orders_this_week;
  const value = scope ? scope.order_value : ov.data?.order_value_this_week;
  const atRisk = scope ? scope.at_risk : ov.data?.skus_at_risk;
  const held = scope ? scope.held_back : ov.data?.skus_deferred;
  const where = store == null ? `across ${rows.length || "all"} stores` : `for store ${store}`;

  if (ov.error) return <ErrorNote error={ov.error} retry={ov.reload} />;

  return (
    <div className="page">
      <section className="hero">
        <div>
          <p className="hero-week">{ov.data ? `Week of ${longDate(ov.data.as_of_week)}` : " "}</p>
          {orders == null ? (
            <Loading lines={2} height={40} />
          ) : (
            <>
              <h1 className="h1">
                Order {units(orders)} products this week {where}.
              </h1>
              <p className="lead" style={{ marginTop: 12 }}>
                Each order brings stock back to a safe level until the next delivery. Products are cut only when the
                budget or shelf space runs out.
              </p>
            </>
          )}
        </div>
        {value != null && (
          <div className="tag" aria-label={`Total order value ${money(value)}`}>
            <span className="tag-label">Order value</span>
            <span className="tag-value">{money(value, true)}</span>
            <span className="tag-sub">{units(orders)} products</span>
          </div>
        )}
      </section>

      <nav className="facts" aria-label="This week at a glance">
        <Link href="/products?view=risk" className="fact risk">
          <span className="fact-n">{atRisk ?? "–"}</span>
          <span className="fact-t">may run out before their next delivery arrives</span>
        </Link>
        <Link href="/products?view=held" className="fact hold">
          <span className="fact-n">{held ?? "–"}</span>
          <span className="fact-t">need stock but were held back by budget or shelf space</span>
        </Link>
        <Link href="/products?view=ok" className="fact ok">
          <span className="fact-n">{fine.data ? units(fine.data.matches) : "–"}</span>
          <span className="fact-t">have enough stock until the next delivery</span>
        </Link>
      </nav>

      <div className="grid-2">
        <Panel
          flush
          title="May run out"
          aside={
            <Link href="/products?view=risk" className="back small">
              See all
            </Link>
          }
        >
          {risky.error && <div style={{ padding: 20 }}><ErrorNote error={risky.error} retry={risky.reload} /></div>}
          {risky.loading && !risky.data && <div style={{ padding: 20 }}><Loading /></div>}
          {risky.data && risky.data.skus.length === 0 && (
            <p className="empty">Nothing is likely to run out before its next delivery.</p>
          )}
          {risky.data && risky.data.skus.length > 0 && (
            <ul className="list" style={{ marginTop: 12 }}>
              {risky.data.skus.map((s) => (
                <SkuItem key={s.sid} s={s} showStore={store == null} />
              ))}
            </ul>
          )}
        </Panel>

        {scope ? (
          <Panel title={`Store ${scope.store_nbr} limits this week`}>
            <div className="stack" style={{ gap: 18 }}>
              <div>
                <p className="h3" style={{ marginBottom: 6 }}>Budget</p>
                <UseMeter used={scope.order_value} limit={scope.budget} unit={(v) => money(v, true)} />
              </div>
              <div>
                <p className="h3" style={{ marginBottom: 6 }}>Shelf and storage space</p>
                <UseMeter used={scope.order_units} limit={scope.storage_room_units} unit={(v) => `${units(v)} units`} />
              </div>
              <p className="note">
                {scope.held_back > 0
                  ? `${scope.held_back} products were held back to stay within these limits.`
                  : "All needed orders fit within this week's limits."}
              </p>
              <Link href="/what-if?mode=budget" className="btn ghost">
                Try a smaller budget
              </Link>
            </div>
          </Panel>
        ) : (
          <Panel flush title="Stores">
            {st.loading && !st.data && <div style={{ padding: 20 }}><Loading /></div>}
            {st.error && <div style={{ padding: 20 }}><ErrorNote error={st.error} retry={st.reload} /></div>}
            {rows.length > 0 && (
              <div className="scroll-x">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Store</th>
                      <th>Budget used</th>
                      <th className="r">At risk</th>
                      <th className="r">Held back</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.store_nbr} className="click" onClick={() => setStore(r.store_nbr)}>
                        <td>
                          <button
                            onClick={() => setStore(r.store_nbr)}
                            style={{ all: "unset", cursor: "pointer", fontWeight: 620 }}
                            aria-label={`Show store ${r.store_nbr}`}
                          >
                            {r.store_nbr}
                          </button>
                          <div className="item-sub">{r.orders} orders</div>
                        </td>
                        <td style={{ minWidth: 150 }}>
                          <UseMeter used={r.order_value} limit={r.budget} unit={(v) => money(v, true)} />
                        </td>
                        <td className="r" style={{ color: r.at_risk ? "var(--risk)" : undefined, fontWeight: 650 }}>
                          {r.at_risk}
                        </td>
                        <td className="r" style={{ color: r.held_back ? "var(--hold)" : undefined, fontWeight: 650 }}>
                          {r.held_back}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        )}
      </div>

      <Panel
        flush
        title="Biggest orders"
        aside={
          <Link href="/products?view=order" className="back small">
            See all
          </Link>
        }
      >
        {big.loading && !big.data && <div style={{ padding: 20 }}><Loading /></div>}
        {big.error && <div style={{ padding: 20 }}><ErrorNote error={big.error} retry={big.reload} /></div>}
        {big.data && (
          <ul className="list" style={{ marginTop: 12 }}>
            {big.data.skus.map((s) => (
              <SkuItem key={s.sid} s={s} showStore={store == null} />
            ))}
          </ul>
        )}
      </Panel>

      <DataNote />
    </div>
  );
}
