# Restock desk

Inventory and replenishment assistant for grocery stores: demand forecast (LightGBM, P50/P90), forecast-based
reorder points, an order optimizer that respects budget and shelf space, what-if scenarios, and an LLM agent
that answers with checked figures.

- `backend/`: FastAPI API and agent. See `backend/README.md`.
- `frontend/`: Next.js app. See `frontend/README.md`.

Windows: double-click `run_all.bat`. It opens the API and the app in two windows, then the browser.
Put an LLM key in `backend/.env` (created on first run) to enable the Ask page.

Deploy (Azure Container Apps + Vercel, free tiers): see `DEPLOY.md`.
