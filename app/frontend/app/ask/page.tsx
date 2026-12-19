"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { api, useApi, type ApiError, type ChatReply } from "@/lib/api";
import { TOOL_TEXT } from "@/lib/format";
import { Loading } from "@/components/ui";

type Turn = { role: "user" | "assistant"; content: string; meta?: ChatReply; error?: string };

/** Minimal, safe markdown: paragraphs, "- " bullets, **bold**, `code`; SKU ids become product links. */
function inline(text: string, key: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\b\d{1,3}_\d{5,8}\b)/g);
  return parts.map((p, i) => {
    const k = `${key}-${i}`;
    if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={k}>{p.slice(2, -2)}</strong>;
    if (/^`[^`]+`$/.test(p)) return <code key={k}>{p.slice(1, -1)}</code>;
    if (/^\d{1,3}_\d{5,8}$/.test(p)) return <Link key={k} href={`/products/${p}`}>{`item ${p.split("_")[1]} (store ${p.split("_")[0]})`}</Link>;
    return <Fragment key={k}>{p}</Fragment>;
  });
}

function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = (i: number) => {
    if (bullets.length) {
      blocks.push(<ul key={`u${i}`}>{bullets.map((b, j) => <li key={j}>{inline(b, `b${i}-${j}`)}</li>)}</ul>);
      bullets = [];
    }
  };
  text.split("\n").forEach((raw, i) => {
    const line = raw.trim();
    const m = line.match(/^([-*•]|\d+\.)\s+(.*)$/);
    if (m) bullets.push(m[2]);
    else {
      flush(i);
      if (line) blocks.push(<p key={`p${i}`}>{inline(line.replace(/^#+\s*/, ""), `p${i}`)}</p>);
    }
  });
  flush(-1);
  return <>{blocks}</>;
}

function Ask() {
  const sp = useSearchParams();
  const ex = useApi<{ examples: string[]; instant: boolean[]; llm_configured: boolean; quota_left_today: number }>("/chat/examples");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const asked = useRef(false);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, busy]);

  async function send(q: string) {
    const question = q.trim();
    if (!question || busy) return;
    const history = [...turns.filter((t) => !t.error), { role: "user" as const, content: question }];
    setTurns((t) => [...t, { role: "user", content: question }]);
    setText("");
    setBusy(true);
    try {
      const r = await api<ChatReply>("/chat", {
        method: "POST",
        timeoutMs: 90000,
        body: JSON.stringify({ messages: history.slice(-12).map(({ role, content }) => ({ role, content })) }),
      });
      setTurns((t) => [...t, { role: "assistant", content: r.answer, meta: r }]);
    } catch (e) {
      const err = e as ApiError;
      setTurns((t) => [...t, { role: "assistant", content: "", error: err.message }]);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    const q = sp.get("q");
    if (q && !asked.current) {
      asked.current = true;
      send(q);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sp]);

  const offline = ex.data && !ex.data.llm_configured;

  return (
    <div className="page" style={{ gap: 20 }}>
      <div className="stack">
        <h1 className="h1">Ask</h1>
        <p className="lead">
          Ask in plain words. The assistant looks up the same data as the rest of the app and shows which checks it ran.
        </p>
      </div>

      {offline && (
        <div className="callout warn">
          Live answers are switched off on this server{ex.data?.instant.some(Boolean) ? ", but the example questions still work" : ""}.
          Every other page works as usual.
        </div>
      )}

      <div className="chat" aria-live="polite">
        {turns.length === 0 && (
          <div className="suggest">
            <p className="h3">Try one of these</p>
            {ex.loading && <Loading lines={3} height={44} />}
            {(ex.data?.examples ?? []).map((q, i) => (
              <button key={q} onClick={() => send(q)} disabled={busy || (!!offline && !ex.data?.instant[i])}>
                {q}
              </button>
            ))}
          </div>
        )}

        {turns.map((t, i) =>
          t.role === "user" ? (
            <div key={i} className="msg user">{t.content}</div>
          ) : (
            <div key={i} className="msg bot">
              {t.error ? (
                <p style={{ color: "var(--risk)" }}>{t.error}</p>
              ) : (
                <>
                  <Markdown text={t.content} />
                  {t.meta && (
                    <div className="msg-meta">
                      {[...new Set(t.meta.tool_calls.filter((c) => c.ok).map((c) => c.tool))].map((tool) => (
                        <span key={tool} className="chip plain">{TOOL_TEXT[tool] ?? tool}</span>
                      ))}
                      {t.meta.grounded ? (
                        t.meta.tool_calls.length > 0 && <span className="chip ok">Figures checked against the data</span>
                      ) : (
                        <span className="chip hold" title={t.meta.ungrounded_numbers.join(", ")}>
                          Some figures could not be checked: {t.meta.ungrounded_numbers.join(", ")}
                        </span>
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          ),
        )}
        {busy && (
          <div className="msg bot" aria-label="Thinking">
            <span className="typing"><i /><i /><i /></span>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <textarea
          aria-label="Your question"
          placeholder="For example: what happens if DAIRY demand jumps 30%?"
          value={text}
          maxLength={800}
          rows={1}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(text);
            }
          }}
        />
        <button className="btn" type="submit" disabled={busy || !text.trim() || !!offline}>
          Send
        </button>
      </form>
      {turns.length > 0 && (
        <button className="back small" style={{ alignSelf: "flex-start", background: "none", border: 0, cursor: "pointer", padding: 0 }} onClick={() => setTurns([])}>
          Start a new conversation
        </button>
      )}
    </div>
  );
}

export default function AskPage() {
  return (
    <Suspense fallback={<Loading lines={3} />}>
      <Ask />
    </Suspense>
  );
}
