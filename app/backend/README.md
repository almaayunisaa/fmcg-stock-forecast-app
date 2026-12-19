# Inventory & Replenishment API

FastAPI backend for the Inventory & Replenishment Agent. It serves the tables written by
`inventory_policy.ipynb` and recomputes two things live:

- **what-if scenarios** (supplier delay, demand shock, service level) with Monte Carlo demand over lead time + review
- **this week's order plan** for a store under a custom budget and storage limit (MIP, OR-Tools SCIP)

Sales are real (Corporación Favorita). Suppliers, costs, lead times, budgets and storage are synthetic.

## Run locally

**Windows, one click:** double-click `run_backend.bat`. It checks Python (3.11+), creates `.venv`, installs
packages (only when `requirements*.txt` change), asks for the notebook's tables folder if `data/` is incomplete,
runs the tests, starts the API and opens http://127.0.0.1:8000/docs. Set `RUN_TESTS=0` or `PORT=8001` before
running it to skip tests or change port.

**Any OS, by hand:**

```bash
pip install -r requirements-dev.txt
python scripts/copy_tables.py /path/to/outputs/policy/tables   # once, after each notebook run
uvicorn app.main:app --reload
pytest                                                           # 44 tests, no API key needed
```

Open http://localhost:8000/docs for the interactive docs.

## Endpoints

| Method | Path | What it returns |
|---|---|---|
| GET | `/health` | load status, as-of week, SKU count |
| GET | `/overview` | stores, families, suppliers, orders this week, SKUs at risk, store limits, policy backtest |
| GET | `/tools` | JSON schemas of the agent tools (same functions as these endpoints) |
| GET | `/skus` | filter by `store_nbr`, `family`, `supplier`, `status`, `at_risk_only`; sort by `risk`, `order_value`, `stock` |
| GET | `/sku/{sku}/status` | stock, open orders, reorder point, recommended order, week-by-week projection |
| GET | `/sku/{sku}/forecast` | P50 and calibrated P90 per week |
| GET | `/sku/{sku}/explain` | grouped SHAP drivers of the forecast |
| POST | `/scenario` | risk now vs under the scenario; body: `supplier`, `family`, `store_nbr`, `lead_time_delta_weeks` (−3..4), `demand_shock_pct` (−90..300), `service_level` (0.5..0.995), `top` |
| POST | `/chat` | agent answer + tools it called + grounding check; body: `messages` (user/assistant turns) |
| GET | `/chat/examples` | example questions, whether an LLM is configured, quota left today |
| POST | `/optimize` | order plan for one store; body: `store_nbr`, `budget` or `budget_factor`, `capacity_weeks`, `top` |

SKUs are written `store_item`, e.g. `44_1047679`. Errors come back as
`{"error", "message", "suggestions"}` (404 unknown SKU/store/supplier, 422 out of range, 429 rate limited).

"At risk" means a stockout probability above 20% before the next delivery can arrive.

## Chat agent

`POST /chat` runs an LLM that answers by calling the same 7 functions as the endpoints (schemas at `/tools`).

- **Providers:** any OpenAI-compatible API. `LLM_CHAIN=groq,gemini` tries Groq first and falls back to Gemini on
  rate limits or outages; `LLM_CHAIN=ollama` runs locally with Qwen. Keys live only on the server (`.env`).
- **Grounding check:** every number in the answer must appear in a tool result, the user's message, or be a
  difference of two figures in one result. Otherwise the agent gets one chance to rewrite; the response reports
  `grounded` and `ungrounded_numbers` so the UI can show a warning.
- **Guardrails:** the client can send only user/assistant turns (no system or tool messages), at most
  `CHAT_MAX_TURNS` turns of `CHAT_MAX_CHARS` characters. Tools are read-only. Off-topic questions are declined.
- **Free-quota protection:** answers to the example questions are generated once
  (`python scripts/build_demo_answers.py`, saved to `data/demo_answers.json` and baked into the image), so they
  return instantly, cost no quota and survive scale-to-zero; they are ignored if they were made from other data.
  `CHAT_DAILY_LLM_CALLS` caps LLM calls per UTC day for the whole demo, `/chat` has its own per-IP limit, and other
  first-turn answers are cached in memory.

Response shape:

```json
{"answer": "...", "grounded": true, "ungrounded_numbers": [], "repaired": false,
 "tool_calls": [{"tool": "run_scenario", "arguments": {"supplier": "GROC-1", "lead_time_delta_weeks": 2}, "ok": true, "ms": 160}],
 "llm_calls": 2, "provider": "groq", "model": "openai/gpt-oss-120b", "latency_ms": 2100, "cached": false}
```

### Evaluation

`eval/cases.json` has 26 questions: status, forecast, explanation, risk, scenarios, optimizer, policy, an unknown
SKU, a prompt injection, an Indonesian question and 3 off-topic questions. Ground truth is computed by calling the
tools directly, so the checks stay valid when the data is refreshed.

```bash
python eval/run_eval.py --dry-run     # check the cases resolve (no LLM)
python eval/run_eval.py               # run with the LLM in .env; writes eval/results/report.md
```

Scored per case: right tool chosen, ground-truth facts present in the answer, answer fully grounded, off-topic
refused. Put the report table in the project README.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `DATA_DIR` | `./data` | folder with the notebook tables |
| `ALLOWED_ORIGINS` | `http://localhost:3000` | comma-separated frontend origins (set to the Vercel URL in production) |
| `RATE_LIMIT_PER_MIN` | 120 | requests per minute per IP |
| `HEAVY_RATE_LIMIT_PER_MIN` | 20 | same, for `/scenario` and `/optimize` |
| `MC_PATHS` | 1000 | Monte Carlo paths |
| `MIP_TIME_LIMIT_S` | 5 | solver time limit |
| `SEED` | 42 | random seed (results are reproducible) |
| `PORT` | 8000 | port in the container |
| `LLM_CHAIN` | `groq,gemini` | provider order; `ollama` for local |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | – | provider keys (server only) |
| `GROQ_MODEL`, `GEMINI_MODEL`, `OLLAMA_MODEL` | see `.env.example` | model overrides |
| `CHAT_DAILY_LLM_CALLS` | 300 | LLM calls per UTC day, whole demo |
| `CHAT_RATE_LIMIT_PER_MIN` | 6 | chat requests per minute per IP |

Settings can also go in a `.env` file next to `app/` (copy `.env.example`); real environment variables win.

The rate limiter is in memory, per replica. Keep Azure Container Apps at max 1 replica, or move it to Redis.

## Deploy

See `../DEPLOY.md` (Azure Container Apps + GitHub Actions) and the scripts in `deploy/`.

## Docker

```bash
docker build -t inventory-api .
docker run -p 8000:8000 -e ALLOWED_ORIGINS=http://localhost:3000 inventory-api
```

The tables (about 3 MB) are baked into the image, so the container needs no storage account.

## Measured latency (real tables, 1,596 SKUs, 2 CPU)

| Call | Median |
|---|---|
| `/sku/{sku}/status` | 4 ms |
| `/scenario`, all SKUs, +2 weeks lead time | 0.67 s |
| `/optimize`, store 45 (limits bind) | 0.12 s |

## How the numbers are computed

- Protection demand: log-normal per week (median = P50, spread from P90/P50), shared shock between weeks
  (`rho` from `engine_config.json`), lead time drawn from each SKU's distribution, summed over lead time + review.
- Reorder point = the target service-level quantile of that demand. Baseline and scenario use the same random
  draws, so any difference comes from the scenario.
- Optimizer: per SKU, choose none / minimal (up to the reorder point) / full (up to order-up-to), minimizing
  order cost + expected lost sales + holding, within budget and storage. Storage counts the stock expected on the
  shelf when the orders land.
