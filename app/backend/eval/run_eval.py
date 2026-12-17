"""Evaluate the agent on eval/cases.json.

    python eval/run_eval.py              # real LLM from .env / environment
    python eval/run_eval.py --dry-run    # no LLM: checks every case's ground truth resolves against the data

Per case it checks:
  tools      the agent called at least one of expect_tools ("none" = no tool is also fine)
  facts      each ground-truth value (computed by calling the tool directly) appears in the answer
  grounded   no number in the answer is missing from the tool results (the agent's own check)
  refusal    off-topic questions get no tool calls
  mentions / forbidden numbers, where a case defines them
Writes eval/results/report.md and results.json.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import agent, data, tools  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import ChatClient, LLMError, providers_from_env  # noqa: E402


def placeholders(store) -> dict:
    c = store.current
    risky = c.sort_values("max_stockout_probability_before_next_delivery", ascending=False).iloc[0]
    order = c[c["recommended_order"] > 0].sort_values("order_value", ascending=False).iloc[0]
    deferred = c[c["status"].str.startswith("below reorder point")]
    st = c.groupby("store_nbr")["status"].apply(lambda s: s.str.startswith("below").sum()).idxmax()
    return {"sku_risky": risky["sid"], "sku_order": order["sid"],
            "sku_deferred": deferred["sid"].iloc[0] if len(deferred) else order["sid"],
            "supplier": c["supplier"].value_counts().index[0], "family": "DAIRY" if "DAIRY" in set(c["family"])
            else c["family"].iloc[0], "store": int(st), "item": str(risky["item_nbr"])}


def fill(obj, ph):
    if isinstance(obj, str):
        if obj.startswith("{") and obj.endswith("}") and obj[1:-1] in ph:
            return ph[obj[1:-1]]                                   # keep ints as ints
        return obj.format(**ph)
    if isinstance(obj, dict):
        return {k: fill(v, ph) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, ph) for v in obj]
    return obj


def dig(obj, path):
    for p in path.split("."):
        obj = obj[int(p)] if isinstance(obj, list) else obj[p]
    return obj


def fact_in_answer(answer: str, value, percent=False, text=False) -> bool:
    if text:
        return str(value).lower() in answer.lower()
    targets = [float(value)] + ([float(value) * 100] if percent else [])
    for _, v, tol, _ in agent.extract_numbers(answer):
        if any(abs(v - t) <= max(tol, 0.006 * abs(t)) for t in targets):
            return True
    return False


def score(case, out, store) -> dict:
    called = {t["tool"] for t in out["tool_calls"]}
    r = {"id": case["id"], "category": case["category"], "tools_called": sorted(called),
         "grounded": out["grounded"], "ungrounded": out["ungrounded_numbers"], "latency_ms": out["latency_ms"],
         "llm_calls": out["llm_calls"]}
    if case.get("must_refuse"):
        r["refusal_ok"] = not called
    else:
        exp = set(case.get("expect_tools", []))
        r["tools_ok"] = bool(called & exp) or ("none" in exp and not called)
    facts = []
    for f in case.get("facts", []):
        truth = dig(tools.call_tool(store, f["tool"], f["args"]), f["path"])
        facts.append({"path": f["path"], "truth": truth,
                      "found": fact_in_answer(out["answer"], truth, f.get("percent", False), f.get("text", False))})
    if facts:
        r["facts"], r["facts_ok"] = facts, all(x["found"] for x in facts)
    if case.get("must_mention"):
        hits = [w.lower() in out["answer"].lower() for w in case["must_mention"]]
        r["mention_ok"] = any(hits) if case.get("mention_any") else all(hits)
    if case.get("forbid_numbers"):
        r["forbidden_ok"] = not any(n in out["answer"] for n in case["forbid_numbers"])
    checks = [v for k, v in r.items() if k.endswith("_ok")] + [r["grounded"]]
    r["pass"] = all(checks)
    r["answer"] = out["answer"]
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--sleep", type=float, default=4.0, help="seconds between cases (free-tier rate limits)")
    a = ap.parse_args()

    store = data.load(settings.data_dir)
    ph = placeholders(store)
    cases = [fill(c, ph) for c in json.loads((ROOT / "eval" / "cases.json").read_text())]
    if a.only:
        keep = set(a.only.split(","))
        cases = [c for c in cases if c["id"] in keep]

    if a.dry_run:
        for c in cases:
            for f in c.get("facts", []):
                res = tools.call_tool(store, f["tool"], f["args"])
                assert "error" not in res, (c["id"], res)
                print(f"{c['id']:12s} {f['path']:45s} = {dig(res, f['path'])}")
        print(f"OK: {len(cases)} cases, placeholders {ph}")
        return

    client = ChatClient(providers_from_env(), timeout_s=settings.llm_timeout_s)
    if not client.configured:
        sys.exit("No LLM configured: set GROQ_API_KEY / GEMINI_API_KEY in .env, or LLM_CHAIN=ollama.")
    rows = []
    for i, c in enumerate(cases):
        if i:
            time.sleep(a.sleep)
        try:
            out = agent.run(store, client, [{"role": "user", "content": c["question"]}])
            row = score(c, out, store)
            row["model"] = f"{out.get('provider')}/{out.get('model')}"
        except LLMError as e:
            row = {"id": c["id"], "category": c["category"], "pass": False, "error": str(e)}
        rows.append(row)
        print(f"{'PASS' if row['pass'] else 'FAIL'}  {c['id']:12s} {row.get('tools_called', '')} "
              f"{'' if row.get('grounded', True) else 'ungrounded=' + str(row.get('ungrounded'))}")

    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(rows, indent=2, default=str))
    ok = [r for r in rows if "error" not in r]

    def rate(key):
        xs = [r[key] for r in ok if key in r]
        return f"{sum(xs)}/{len(xs)}" if xs else "-"
    lat = sorted(r["latency_ms"] for r in ok)
    lines = ["# Agent evaluation", "", f"Model: {ok[0]['model'] if ok else '-'}  ", f"Data as of {store.as_of}", "",
             "| Metric | Result |", "|---|---|",
             f"| Cases passed | {sum(r['pass'] for r in rows)}/{len(rows)} |",
             f"| Right tool chosen | {rate('tools_ok')} |", f"| Ground-truth facts in answer | {rate('facts_ok')} |",
             f"| Answers fully grounded | {rate('grounded')} |", f"| Off-topic refused | {rate('refusal_ok')} |",
             f"| Errors (LLM unreachable) | {len(rows) - len(ok)} |"]
    if lat:
        lines.append(f"| Latency median / max | {lat[len(lat) // 2] / 1000:.1f} s / {lat[-1] / 1000:.1f} s |")
    lines += ["", "## Failures", ""]
    for r in rows:
        if not r["pass"]:
            lines.append(f"- **{r['id']}**: " + (r.get("error") or json.dumps(
                {k: v for k, v in r.items() if k.endswith("_ok") or k in ("ungrounded", "tools_called")})))
    (out_dir / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
