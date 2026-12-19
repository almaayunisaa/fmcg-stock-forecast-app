"""LLM agent: answers inventory questions by calling the backend tools, then checks every number it wrote.

Design rules
- The model never sees raw tables, only tool results. Every figure in an answer must come from a tool result,
  the user's message, or a difference between two figures of the same result; anything else is flagged.
- The client can send only user/assistant turns, so it cannot inject system or tool messages.
- Tools are read-only. The worst a prompt injection can do is make the agent call a tool with odd arguments.
"""
from __future__ import annotations

import json
import re
import time
from itertools import combinations

from . import tools
from .data import DataStore
from .llm import ChatClient, LLMError

MAX_TOOL_ROUNDS = 5
MAX_TOOL_CALLS = 8
AGENT_DEFAULTS = {"list_skus": {"limit": 10}, "run_scenario": {"top": 10}, "optimize_replenishment": {"top": 10}}

OPENAI_TOOLS = [{"type": "function", "function": t} for t in tools.TOOL_SPECS]


def system_prompt(store: DataStore) -> str:
    c = store.current
    return f"""You are the Inventory & Replenishment Agent for a grocery chain (Corporacion Favorita sales data).
Data is as of week {store.as_of}; forecasts cover the next {store.horizon} weeks.
Stores: {", ".join(str(int(s)) for s in sorted(c["store_nbr"].unique()))}.
Product families: {", ".join(sorted(c["family"].unique()))}.
Suppliers: {", ".join(sorted(c["supplier"].unique()))}.
SKUs are written store_item, for example {c["sid"].iloc[0]}.

Rules:
1. Use the tools for every fact. Never state a number that is not in a tool result or in the user's message.
   Do not do your own arithmetic beyond simple differences; if the user asks for something the tools cannot
   compute, say so.
2. If a tool returns an error, read its message and suggestions, then retry with corrected arguments or ask the
   user which option they mean.
3. Only answer questions about this inventory system: stock, forecasts, risk, orders, scenarios, the policy and
   how it works. For anything else, say in one sentence that you only handle inventory questions for this demo,
   and do not call any tool.
4. Suppliers, costs, lead times, budgets and storage limits are synthetic; mention this when you quote money.
5. Be brief: lead with the answer, then at most 5 bullets. Use the exact SKU ids, supplier names and dates from
   the tools. Probabilities may be shown as percentages.
6. Reply in the language of the user's latest message."""


# ------------------------------------------------------------------------------------------------ grounding
_THINK = re.compile(r"<think>.*?</think>", re.S)
_SKIP = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d+_\d+\b|\b[A-Z]{2,}-\d+\b")
_NUM = re.compile(r"(?<![\w.])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)\s*(%|[kKmM]\b)?")


def extract_numbers(text: str) -> list[tuple[str, float, float, bool]]:
    """(token, value, tolerance, is_percent) for each number in text, ignoring dates, SKU ids and supplier ids."""
    out = []
    for m in _NUM.finditer(_SKIP.sub(" ", text or "")):
        raw, suf = m.group(1), m.group(2) or ""
        val = float(raw.replace(",", ""))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        tol = 0.5 * 10 ** -dec
        mult = {"k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6}.get(suf, 1.0)
        out.append((raw + suf, val * mult, tol * mult, suf == "%"))
    return out


def _leaves(obj, acc: list, groups: list):
    if isinstance(obj, dict):
        local = []
        for v in obj.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                local.append(float(v))
            _leaves(v, acc, groups)
        acc.extend(local)
        if 1 < len(local) <= 25:
            groups.append(local)
    elif isinstance(obj, list):
        for v in obj:
            _leaves(v, acc, groups)
    elif isinstance(obj, str):
        acc.extend(v for _, v, _, _ in extract_numbers(obj))
        acc.extend(_sku_parts(obj))


_SKU = re.compile(r"\b(\d+)_(\d+)\b")


def _sku_parts(text: str) -> list[float]:
    """Store and item numbers inside SKU ids (44_1047679 -> 44, 1047679), so an answer may name them on their own."""
    return [float(x) for m in _SKU.finditer(text or "") for x in m.groups()]


def evidence_pool(tool_results: list, user_text: str) -> list[float]:
    acc, groups = [], []
    for r in tool_results:
        _leaves(r, acc, groups)
    for g in groups:                                        # differences within one result object (e.g. now vs scenario)
        acc.extend(abs(a - b) for a, b in combinations(g, 2))
    acc.extend(v for _, v, _, _ in extract_numbers(user_text))
    acc.extend(_sku_parts(user_text))
    acc.extend(v * 100 for v in list(acc) if -1 <= v <= 1)  # probabilities and shares shown as percentages
    return acc


def ungrounded_numbers(answer: str, tool_results: list, user_text: str) -> list[str]:
    pool = evidence_pool(tool_results, user_text)
    bad = []
    for tok, val, tol, is_pct in extract_numbers(answer):
        if not is_pct and float(val).is_integer() and 0 <= val <= 10:
            continue                                        # small counts ("top 3", "2 weeks") are not checked
        if not any(abs(abs(val) - abs(v)) <= max(tol, 0.006 * abs(v)) for v in pool):
            bad.append(tok)
    return bad


# ------------------------------------------------------------------------------------------------ loop
def _run_tool(store: DataStore, call: dict) -> tuple[dict, dict]:
    fn = call.get("function", {})
    name = fn.get("name", "")
    t0 = time.perf_counter()
    try:
        args = json.loads(fn.get("arguments") or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except (ValueError, TypeError):
        result = {"error": "bad_arguments", "message": "Arguments must be a JSON object.", "suggestions": []}
        args = {}
    else:
        args = {**AGENT_DEFAULTS.get(name, {}), **args}
        result = tools.call_tool(store, name, args)
    trace = {"tool": name, "arguments": args, "ok": "error" not in result,
             "ms": round((time.perf_counter() - t0) * 1000)}
    if "error" in result:
        trace["error"] = result["error"]
    return result, trace


def run(store: DataStore, client: ChatClient, history: list[dict]) -> dict:
    """history: [{"role": "user"|"assistant", "content": str}, ...] ending with a user turn."""
    counter = {"n": 0}
    try:
        return _run(store, client, history, counter)
    except LLMError as e:
        e.llm_calls = counter["n"]                          # successful calls before the failure, for quota
        raise


def _run(store: DataStore, client: ChatClient, history: list[dict], counter: dict) -> dict:
    t0 = time.perf_counter()
    msgs = [{"role": "system", "content": system_prompt(store)}] + [
        {"role": h["role"], "content": h["content"]} for h in history]
    user_text = " ".join(h["content"] for h in history if h["role"] == "user")
    results, trace, llm_calls, used = [], [], 0, {}
    answer = None

    for _ in range(MAX_TOOL_ROUNDS):
        resp = client.complete(msgs, OPENAI_TOOLS)
        llm_calls += 1
        counter["n"] = llm_calls
        used = {"provider": resp["provider"], "model": resp["model"]}
        m = resp["message"]
        calls = (m.get("tool_calls") or [])[: max(0, MAX_TOOL_CALLS - len(trace))]
        if not calls:
            answer = m.get("content") or ""
            break
        msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        for c in calls:
            result, tr = _run_tool(store, c)
            results.append(result)
            trace.append(tr)
            msgs.append({"role": "tool", "tool_call_id": c.get("id", ""),
                         "content": json.dumps(result, separators=(",", ":"), default=str)})
        if len(trace) >= MAX_TOOL_CALLS:
            break
    if answer is None:                                      # out of tool budget: answer with what we have
        msgs.append({"role": "user", "content": "Answer now using only the tool results above. Do not call tools."})
        resp = client.complete(msgs, None)
        llm_calls += 1
        counter["n"] = llm_calls
        answer = resp["message"].get("content") or ""

    answer = _THINK.sub("", answer)                          # some local models (Qwen3) print their reasoning
    bad = ungrounded_numbers(answer, results, user_text)
    repaired = False
    if bad:                                                 # one repair round
        msgs += [{"role": "assistant", "content": answer},
                 {"role": "user", "content": "These numbers in your answer do not appear in any tool result: "
                                             + ", ".join(bad) + ". Rewrite the answer using only numbers from the "
                                             "tool results, or drop them. Do not call tools."}]
        resp = client.complete(msgs, None)
        llm_calls += 1
        counter["n"] = llm_calls
        fixed = _THINK.sub("", resp["message"].get("content") or "")
        bad2 = ungrounded_numbers(fixed, results, user_text)
        if len(bad2) < len(bad):
            answer, bad, repaired = fixed, bad2, True

    return {"answer": answer.strip(), "grounded": not bad, "ungrounded_numbers": bad, "repaired": repaired,
            "tool_calls": trace, "llm_calls": llm_calls, **used,
            "latency_ms": round((time.perf_counter() - t0) * 1000), "as_of_week": store.as_of}
