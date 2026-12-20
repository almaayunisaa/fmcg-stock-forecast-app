"""FastAPI app: REST endpoints over the precomputed tables and the scenario engine."""
from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import agent, data, tools
from .config import settings
from .llm import ChatClient, LLMError, providers_from_env

STATE: dict = {}
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    t0 = time.time()
    STATE["store"] = data.load(settings.data_dir)
    STATE["loaded_in_s"] = round(time.time() - t0, 2)
    STATE.setdefault("llm", ChatClient(providers_from_env(), timeout_s=settings.llm_timeout_s))
    STATE["demo"] = load_demo_answers(STATE["store"])
    log.info("Ready: %d SKUs as of %s loaded in %.2fs, %d demo answers, LLM %s",
             len(STATE["store"].current), STATE["store"].as_of, STATE["loaded_in_s"], len(STATE["demo"]),
             "on" if STATE["llm"].configured else "off")
    yield
    STATE.clear()


app = FastAPI(title="Inventory & Replenishment Agent API", version="1.0.0", lifespan=lifespan,
              description="Forecast-driven inventory policy for Favorita SKUs. Sales are real; suppliers, costs, "
                          "lead times, budgets and storage are synthetic.")

# ------------------------------------------------------------------ rate limiting (per client IP, sliding minute)
HEAVY = ("/scenario", "/optimize")
CHAT = "/chat"
_hits: dict = defaultdict(deque)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path in ("/health", "/docs", "/openapi.json"):
        return await call_next(request)
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
    path = request.url.path
    tier = "chat" if path == CHAT else "heavy" if path.startswith(HEAVY) else "light"
    limit = {"chat": settings.chat_rate_limit_per_min, "heavy": settings.heavy_rate_limit_per_min,
             "light": settings.rate_limit_per_min}[tier]
    q, now = _hits[(ip, tier)], time.time()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        log.warning("Rate limited: ip=%s %s %s (%s limit %d/min)", ip, request.method, path, tier, limit)
        return JSONResponse({"error": "rate_limited",
                             "message": f"Too many requests: the limit is {limit} per minute. Try again in a minute.",
                             "suggestions": []}, status_code=429, headers={"Retry-After": "60"})
    q.append(now)
    return await call_next(request)


# Added after rate_limit so CORS wraps it: a 429 then carries the CORS headers the browser needs to read it
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins,
                   allow_origin_regex=settings.allowed_origin_regex, allow_methods=["GET", "POST"],
                   allow_headers=["*"], expose_headers=["Retry-After"])


@app.exception_handler(tools.ToolError)
async def tool_error(_: Request, e: tools.ToolError):
    return JSONResponse(e.as_dict(), status_code=e.status)


def S():
    return STATE["store"]


# ------------------------------------------------------------------ request bodies
class ScenarioIn(BaseModel):
    supplier: Optional[str] = None
    family: Optional[str] = None
    store_nbr: Optional[int] = None
    lead_time_delta_weeks: int = Field(0, ge=-3, le=4)
    demand_shock_pct: float = Field(0.0, ge=-90, le=300)
    service_level: Optional[float] = Field(None, ge=0.5, le=0.995)
    top: int = Field(15, ge=1, le=50)


class OptimizeIn(BaseModel):
    store_nbr: int
    budget: Optional[float] = Field(None, ge=0)
    budget_factor: Optional[float] = Field(None, ge=0.1, le=5)
    capacity_weeks: Optional[float] = Field(None, ge=0.5, le=12)
    top: int = Field(20, ge=1, le=100)


# ------------------------------------------------------------------ endpoints
@app.get("/health")
def health():
    st = STATE.get("store")
    return {"status": "ok" if st else "loading", "as_of_week": st.as_of if st else None,
            "skus": int(len(st.current)) if st else 0, "loaded_in_s": STATE.get("loaded_in_s")}


@app.get("/overview")
def overview():
    return tools.get_overview(S())


@app.get("/tools")
def tool_specs():
    """JSON schemas of the agent tools (the same functions as the endpoints)."""
    return {"tools": tools.TOOL_SPECS}


@app.get("/skus")
def skus(store_nbr: Optional[int] = None, family: Optional[str] = None, supplier: Optional[str] = None,
         status: Optional[str] = None, at_risk_only: bool = False,
         sort_by: str = Query("risk", pattern="^(risk|order_value|stock)$"), limit: int = Query(20, ge=1, le=100),
         offset: int = Query(0, ge=0), search: Optional[str] = Query(None, max_length=40)):
    return tools.list_skus(S(), store_nbr, family, supplier, status, at_risk_only, sort_by, limit, offset, search)


@app.get("/stores")
def stores():
    return tools.store_summary(S())


@app.get("/sku/{sku}/status")
def sku_status(sku: str):
    return tools.get_inventory_status(S(), sku)


@app.get("/sku/{sku}/forecast")
def sku_forecast(sku: str):
    return tools.get_forecast(S(), sku)


@app.get("/sku/{sku}/explain")
def sku_explain(sku: str):
    return tools.explain_forecast(S(), sku)


@app.post("/scenario")
def scenario(body: ScenarioIn):
    return tools.run_scenario(S(), **body.model_dump())


@app.post("/optimize")
def optimize(body: OptimizeIn):
    return tools.optimize_replenishment(S(), **body.model_dump())


# ------------------------------------------------------------------ chat
EXAMPLES = [
    "Which SKUs are most at risk of running out before their next delivery?",
    "What happens if supplier {supplier} is 2 weeks late?",
    "Why is the forecast for {sku} what it is?",
    "Store {store} gets only half its usual budget this week. Which orders get cut?",
    "If DAIRY demand jumps 30%, how many SKUs become at risk?",
]
_MAX_LLM_CALLS_PER_CHAT = agent.MAX_TOOL_ROUNDS + 2
_quota = {"day": None, "used": 0}
_cache: OrderedDict = OrderedDict()
_lock = threading.Lock()


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1)


class ChatIn(BaseModel):
    messages: list[Turn] = Field(..., min_length=1)


def _reserve_quota() -> None:
    today = dt.datetime.now(dt.timezone.utc).date()
    with _lock:
        if _quota["day"] != today:
            _quota.update(day=today, used=0)
        if _quota["used"] + _MAX_LLM_CALLS_PER_CHAT > settings.chat_daily_llm_calls:
            raise tools.ToolError("quota_exhausted", "The demo's free LLM quota for today is used up. The dashboard "
                                  "and the REST endpoints still work; chat resets at 00:00 UTC.", [], 503)
        _quota["used"] += _MAX_LLM_CALLS_PER_CHAT


def _settle_quota(actual: int) -> None:
    with _lock:
        _quota["used"] -= _MAX_LLM_CALLS_PER_CHAT - actual


def example_questions(st) -> list[str]:
    c = st.current
    top = c.sort_values("max_stockout_probability_before_next_delivery", ascending=False).iloc[0]
    fill = {"supplier": c["supplier"].value_counts().index[0], "sku": top["sid"],
            "store": int(c["store_nbr"].value_counts().index[0])}
    return [e.format(**fill) for e in EXAMPLES]


def norm(q: str) -> str:
    return " ".join(q.lower().split())


def load_demo_answers(st) -> dict:
    """Answers to the example questions, generated once before deploy (scripts/build_demo_answers.py) and baked
    into the image. They survive scale-to-zero, cost no LLM quota and return instantly. Ignored if they were made
    from other data than the tables now loaded."""
    path = settings.data_dir / "demo_answers.json"
    if not path.exists():
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if d.get("as_of_week") != st.as_of:
        return {}
    return {norm(q): a for q, a in d.get("answers", {}).items() if a.get("grounded") and a.get("answer")}


@app.get("/chat/examples")
def chat_examples():
    st = S()
    llm = STATE["llm"]
    qs = example_questions(st)
    demo = STATE.get("demo", {})
    return {"examples": qs, "instant": [norm(q) in demo for q in qs], "llm_configured": llm.configured,
            "quota_left_today": max(0, settings.chat_daily_llm_calls - _quota["used"])
            if _quota["day"] == dt.datetime.now(dt.timezone.utc).date() else settings.chat_daily_llm_calls}


@app.post("/chat")
def chat(body: ChatIn):
    msgs = [t.model_dump() for t in body.messages][-settings.chat_max_turns:]
    if msgs[-1]["role"] != "user":
        raise tools.ToolError("bad_request", "The last message must come from the user.", [], 422)
    if any(len(m["content"]) > settings.chat_max_chars for m in msgs):
        raise tools.ToolError("too_long", f"Messages are limited to {settings.chat_max_chars} characters.", [], 422)
    key = norm(msgs[0]["content"]) if len(msgs) == 1 else None
    demo = STATE.get("demo", {})
    if key and key in demo:
        return {**demo[key], "cached": True, "precomputed": True}
    llm = STATE["llm"]
    if not llm.configured:
        raise tools.ToolError("llm_not_configured", "No LLM is configured on the server (set GROQ_API_KEY, "
                              "GEMINI_API_KEY or LLM_CHAIN=ollama).", [], 503)
    if key and key in _cache:
        with _lock:
            _cache.move_to_end(key)
        return {**_cache[key], "cached": True}
    _reserve_quota()
    used = _MAX_LLM_CALLS_PER_CHAT
    try:
        out = agent.run(S(), llm, msgs)
        used = out["llm_calls"]
    except LLMError as e:
        used = getattr(e, "llm_calls", 0)
        raise tools.ToolError("llm_unavailable", "The language model is not reachable right now. Try again in a "
                              "minute; the dashboard still works.", [str(e)[:300]], 503)
    finally:
        _settle_quota(used)
    if key and out["grounded"] and out["answer"]:
        with _lock:
            _cache[key] = out
            while len(_cache) > settings.chat_cache_size:
                _cache.popitem(last=False)
    return {**out, "cached": False}
