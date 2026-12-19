# Deploying Restock desk

Backend: Render free web service (Docker). Frontend: Vercel. LLM: Gemini Flash-Lite free tier.

## What keeps it fast and free

| Risk | What handles it |
|---|---|
| Free service sleeps after 15 min idle (about a minute to wake) | The frontend pings `/health` as soon as the site opens and shows "Waking up the data server"; pages that failed meanwhile retry on their own. An uptime pinger every 10 minutes keeps it awake while you are applying. |
| 512 MB memory on the free plan | Monte Carlo runs in chunks of 256 SKUs; peak memory about 300 MB. |
| LLM free quota and per-minute limits | Example questions are answered from `data/demo_answers.json` (no LLM call). Live questions wait out short rate limits and retry; a daily cap stops one visitor from using it all. |
| LLM down | `/chat` answers with a clear message within seconds; other pages do not use the LLM. |

## 1. Prepare locally

```bash
cd app/backend
# app/backend/.env: LLM_CHAIN=gemini and GEMINI_API_KEY=...
python scripts/build_demo_answers.py --sleep 20
python eval/run_eval.py --sleep 20
pytest
```

Commit `data/demo_answers.json`. Never commit `.env`.

## 2. Backend on Render

New > Web Service > pick the repo.

- Root Directory: `app/backend`
- Runtime: Docker
- Instance type: Free
- Health Check Path: `/health`
- Environment variables:

| Key | Value |
|---|---|
| `LLM_CHAIN` | `gemini` |
| `GEMINI_API_KEY` | your key |
| `CHAT_DAILY_LLM_CALLS` | `400` (keep below your daily Gemini limit) |
| `LLM_RETRY_429` | `2` |
| `LLM_RETRY_MAX_WAIT_S` | `25` |
| `ALLOWED_ORIGINS` | `http://localhost:3000` for now |

Render sets `PORT` itself. Check `https://<name>.onrender.com/health` and `/chat/examples`
(`llm_configured` should be `true`). Every push to `main` redeploys.

## 3. Frontend on Vercel

Add New > Project > same repo. Root Directory: `app/frontend`. Environment variable
`NEXT_PUBLIC_API_URL` = the Render URL, no trailing slash.

## 4. Connect them

In Render > Environment, set `ALLOWED_ORIGINS` to
`https://<project>.vercel.app,http://localhost:3000` and save (the service restarts).

## 5. Keep it awake while applying (optional)

Create a free monitor on cron-job.org or UptimeRobot that calls `https://<name>.onrender.com/health`
every 10 minutes. One free service running all month stays within Render's 750 free hours.
Turn it off if you add more free services to the same workspace.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Can't reach the data server" | Wrong `NEXT_PUBLIC_API_URL` (redeploy Vercel after changing it) or the Vercel URL missing from `ALLOWED_ORIGINS`. |
| Render log shows "Out of memory" | `engine.py` chunking change missing. |
| Ask says the quota is used up | Daily free limit reached; example questions still work. |
| Ask says the model is not reachable | Check `GEMINI_API_KEY` in Render > Environment. |
