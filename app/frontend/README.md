# Restock desk (frontend)

Next.js app for store and sales teams: what to order this week, what may run out, what happens if a supplier is
late or the budget shrinks, and a chat assistant. It talks to the FastAPI backend in `../backend`.

## Pages

| Page | What it answers | API calls |
|---|---|---|
| This week (`/`) | How much to order, what may run out, what was held back, budget use per store | `/overview`, `/stores`, `/skus` |
| Products (`/products`) | Find a product by item number, category or status | `/skus` (paged, searchable) |
| Product (`/products/{store_item}`) | Order this week and why, expected sales, what drives the forecast, stock by week | `/sku/{id}/status`, `/forecast`, `/explain` |
| What if (`/what-if`) | Late delivery or demand change; smaller budget or space | `POST /scenario`, `POST /optimize` |
| Ask (`/ask`) | Plain-language questions; shows which checks ran and whether every figure matched the data | `/chat/examples`, `POST /chat` |

The store picker (sidebar on desktop, top bar on phones) filters every page and is remembered in the browser.

## Run locally

Windows: double-click `run_frontend.bat` (or `run_all.bat` one folder up to start backend and frontend together).

Any OS:

```bash
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
npm install
npm run dev                     # http://localhost:3000
```

Needs Node.js 20 or newer and the backend running.

## Deploy on Vercel

1. Push the repo to GitHub and import it in Vercel. Set **Root Directory** to `frontend`.
2. Add the environment variable `NEXT_PUBLIC_API_URL` = your backend URL (for example the Azure Container Apps URL),
   without a trailing slash.
3. On the backend, set `ALLOWED_ORIGINS` to the Vercel URL (for example `https://restock-desk.vercel.app`),
   otherwise the browser blocks the calls (CORS).

All data calls run in the visitor's browser, so the backend's per-IP rate limit applies to each visitor rather
than to Vercel's servers.

## Design notes

- One typeface (Archivo, self-hosted through Fontsource, so no call to Google Fonts) with its width axis: wider
  for headings, narrower for figures.
- Navy ink on cool shelf grey. Yellow is used for one thing only: the shelf tag that shows how much to order.
  Red means a product may run out, amber means held back, green means enough stock.
- Charts are plain SVG sized to the container, so labels stay readable on phones. No chart library.
- Copy avoids model terms: "safe level until the next delivery" instead of reorder point, "chance to run out"
  instead of stockout probability, "busy week" instead of P90.
