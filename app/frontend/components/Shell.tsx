"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { API_READY, api, useApi, type Overview } from "@/lib/api";

// ------------------------------------------------------------------ store filter shared by every page
type StoreCtx = { store: number | null; setStore: (s: number | null) => void; stores: number[] };
const Ctx = createContext<StoreCtx>({ store: null, setStore: () => {}, stores: [] });
export const useStore = () => useContext(Ctx);

const KEY = "restock.store";

function StoreProvider({ children }: { children: ReactNode }) {
  const [store, setStoreState] = useState<number | null>(null);
  const { data } = useApi<Overview>("/overview");
  useEffect(() => {
    try {
      const v = localStorage.getItem(KEY);
      if (v) setStoreState(Number(v));
    } catch {}
  }, []);
  const setStore = (s: number | null) => {
    setStoreState(s);
    try {
      if (s == null) localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, String(s));
    } catch {}
  };
  return <Ctx.Provider value={{ store, setStore, stores: data?.stores ?? [] }}>{children}</Ctx.Provider>;
}

function StoreSelect({ id }: { id: string }) {
  const { store, setStore, stores } = useStore();
  return (
    <select
      id={id}
      aria-label="Store"
      value={store ?? ""}
      onChange={(e) => setStore(e.target.value ? Number(e.target.value) : null)}
    >
      <option value="">All stores</option>
      {stores.map((s) => (
        <option key={s} value={s}>
          Store {s}
        </option>
      ))}
    </select>
  );
}

// ------------------------------------------------------------------ server wake-up
// The API scales to zero when nobody uses it. Ping it as soon as the app opens, so it is awake by the time the
// visitor clicks, and say what is happening if it takes more than a moment.
function ServerStatus() {
  const [state, setState] = useState<"checking" | "slow" | "ready" | "down">("checking");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let done = false;
    setState("checking");
    const slow = setTimeout(() => !done && setState("slow"), 2500);
    api<{ status: string }>("/health", { timeoutMs: 120000 })
      .then(() => {
        setState("ready");
        window.dispatchEvent(new Event(API_READY));
      })
      .catch(() => setState("down"))
      .finally(() => {
        done = true;
        clearTimeout(slow);
      });
    return () => clearTimeout(slow);
  }, [attempt]);

  if (state === "slow")
    return (
      <div className="wake" role="status">
        <span className="typing" aria-hidden="true"><i /><i /><i /></span>
        Waking up the data server. The first visit after a quiet spell takes up to half a minute.
      </div>
    );
  if (state === "down")
    return (
      <div className="wake down" role="alert">
        The data server isn&apos;t answering.
        <button className="btn ghost" onClick={() => setAttempt((a) => a + 1)}>Try again</button>
      </div>
    );
  return null;
}

// ------------------------------------------------------------------ navigation
const NAV = [
  { href: "/", label: "This week", icon: "week" },
  { href: "/products", label: "Products", icon: "box" },
  { href: "/what-if", label: "What if", icon: "dial" },
  { href: "/ask", label: "Ask", icon: "chat" },
] as const;

function Icon({ name }: { name: (typeof NAV)[number]["icon"] }) {
  const p = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      {name === "week" && (
        <g {...p}>
          <rect x="3.5" y="5" width="17" height="15" rx="2" />
          <path d="M3.5 10h17M8 3v4M16 3v4M8 14h3" />
        </g>
      )}
      {name === "box" && (
        <g {...p}>
          <path d="M4 8l8-4 8 4v8l-8 4-8-4z" />
          <path d="M4 8l8 4 8-4M12 12v8" />
        </g>
      )}
      {name === "dial" && (
        <g {...p}>
          <path d="M4 7h10M18 7h2M4 17h4M12 17h8" />
          <circle cx="16" cy="7" r="2" />
          <circle cx="10" cy="17" r="2" />
        </g>
      )}
      {name === "chat" && (
        <g {...p}>
          <path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v9A1.5 1.5 0 0 1 19 17h-8l-4.5 3.5V17H5a1.5 1.5 0 0 1-1.5-1.5v-9A1.5 1.5 0 0 1 5 5z" />
          <path d="M8 10h8M8 13h5" />
        </g>
      )}
    </svg>
  );
}

function isActive(path: string, href: string) {
  return href === "/" ? path === "/" : path.startsWith(href);
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname() || "/";
  return (
    <StoreProvider>
      <div className="shell">
        <aside className="rail">
          <Link href="/" className="brand">
            <span className="brand-mark" aria-hidden="true" />
            <span className="brand-name">Restock desk</span>
          </Link>
          <nav aria-label="Main">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className="navlink" aria-current={isActive(path, n.href) ? "page" : undefined}>
                <Icon name={n.icon} />
                {n.label}
              </Link>
            ))}
          </nav>
          <div className="rail-foot">
            <label htmlFor="store-desktop">Showing</label>
            <StoreSelect id="store-desktop" />
          </div>
        </aside>

        <header className="topbar">
          <Link href="/" className="brand">
            <span className="brand-mark" aria-hidden="true" />
            <span className="brand-name">Restock desk</span>
          </Link>
          <StoreSelect id="store-mobile" />
        </header>

        <main className="main">
          <ServerStatus />
          {children}
        </main>

        <nav className="tabbar" aria-label="Main">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} aria-current={isActive(path, n.href) ? "page" : undefined}>
              <Icon name={n.icon} />
              {n.label}
            </Link>
          ))}
        </nav>
      </div>
    </StoreProvider>
  );
}
