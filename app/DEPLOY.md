# Deploying Restock desk

Backend: Azure Container Apps (Consumption plan, scales to zero, image from GitHub Container Registry).
Frontend: Vercel. LLM: Groq first, Gemini Flash-Lite as fallback, both on their free tiers.

```
Visitor ── Vercel (Next.js) ──► Azure Container Apps (FastAPI) ──► Groq ─┐
                                   │  tables + demo answers in image     └► Gemini (fallback)
GitHub push ─► Actions: tests ─► image to GHCR ─► az containerapp update
```

## What keeps it fast and free

| Risk | What handles it |
|---|---|
| Server asleep after idle (cold start) | The frontend pings `/health` the moment the site opens and shows "Waking up the data server" if it takes more than 2.5 s; pages that failed meanwhile retry on their own. `deploy/keep-warm.sh on` removes cold starts entirely while you are actively applying. |
| LLM free quota | Answers to the 5 example questions are generated once and baked into the image: instant, no quota, survive scale-to-zero. Live questions go to Groq, then Gemini Flash-Lite on rate limits. A daily cap (`CHAT_DAILY_LLM_CALLS`) and a per-visitor limit stop one person from using it all up. |
| LLM down or quota gone | `/chat` answers within seconds with a clear message; every other page keeps working because it does not use the LLM. |
| Surprise bill | Max 1 replica, no Log Analytics workspace, and a $1 budget alert (step 5). |

## 1. Prepare on your computer

```bash
cd backend
python scripts/copy_tables.py <path to outputs/policy/tables>   # if the tables changed
# put GROQ_API_KEY and GEMINI_API_KEY in backend/.env (copy .env.example)
python scripts/copy_tables.py ..\..\outputs\policy\tables     # writes data/demo_answers.json
python eval/run_eval.py                   # optional but recommended: eval/results/report.md
pytest
```

`build_demo_answers.py` keeps only answers whose figures all match the data. Re-run it whenever the tables
change; the API ignores demo answers made from older data.

## 2. Push to GitHub

Create an empty public repository (for example `restock-desk`), then from this folder:

```bash
git init -b main
git add .
git commit -m "Restock desk"
git remote add origin https://github.com/<you>/restock-desk.git
git push -u origin main
```

Check that `backend/.env` was **not** committed (`git ls-files | grep .env` should print only `.env.example` files).

The **Backend** workflow runs the tests and pushes the image to `ghcr.io/<you>/restock-api`. The deploy job is
skipped for now because Azure is not set up yet.

## 3. Make the image public

GitHub > your profile > **Packages** > `restock-api` > **Package settings** > **Change visibility** > Public.
The image holds code and demo data only; the keys are added in Azure as secrets. (A private image also works,
but then Azure needs registry credentials.)

## 4. Create the backend on Azure

1. Sign in at portal.azure.com and open **Cloud Shell** (the `>_` icon), choose **Bash** and "No storage account
   required".
2. Get the scripts and run the setup:

```bash
git clone https://github.com/<you>/restock-desk.git && cd restock-desk/backend/deploy
GITHUB_OWNER=<you> bash azure-setup.sh
```

It asks for the Groq and Gemini keys (stored as Container Apps secrets) and prints the backend URL, for example
`https://restock-api.<random>.southeastasia.azurecontainerapps.io`. Open `<url>/health` and `<url>/docs`.

The first request after creation or after idle takes a while: that is the cold start.

## 5. Add a budget alert

Portal > **Cost Management** > **Budgets** > **Add**: scope = your subscription, amount = $1 per month, alert at
80% of actual cost to your email. Demo traffic should stay inside the monthly free grant; the alert tells you if
something changed.

## 6. Deploy the frontend on Vercel

1. vercel.com > **Add New** > **Project** > import the GitHub repo.
2. **Root Directory**: `frontend`. Framework: Next.js (detected).
3. **Environment Variables**: `NEXT_PUBLIC_API_URL` = the backend URL from step 4, no trailing slash.
4. Deploy, then allow the Vercel address on the backend (in Cloud Shell):

```bash
bash update-secrets.sh origin https://<your-project>.vercel.app
```

Without this the browser blocks the calls (CORS) and the site shows "Can't reach the data server".

## 7. Turn on auto-deploy (optional, recommended)

In Cloud Shell, create a deploy identity limited to the resource group:

```bash
az ad sp create-for-rbac --name restock-github --role contributor \
  --scopes "$(az group show -n rg-restock --query id -o tsv)" --json-auth
```

In GitHub > repo > **Settings** > **Secrets and variables** > **Actions**:

- Secret `AZURE_CREDENTIALS`: the whole JSON printed above.
- Variables `ACA_APP` = `restock-api`, `ACA_RG` = `rg-restock`.

From now on every push to `backend/` runs the tests, builds the image and rolls it out, then checks `/health`.
Vercel redeploys the frontend on every push by itself.

## 8. Before you send applications

```bash
bash keep-warm.sh on     # no cold starts; uses more of the free grant, so watch the budget alert
bash keep-warm.sh off    # back to scale-to-zero when you are done
```

Smoke test from your phone in a private window: open the site, wait for the data, open a product, run a What if,
click two example questions and ask one question of your own.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "Can't reach the data server" | Wrong `NEXT_PUBLIC_API_URL` (redeploy Vercel after changing it) or the Vercel URL is missing from `ALLOWED_ORIGINS` (step 6). |
| Banner "Waking up" every visit | Normal after idle. Use `keep-warm.sh on` during application weeks. |
| Ask says the quota is used up | Daily free LLM limit reached; it resets at 00:00 UTC. Example questions still work. Raise `CHAT_DAILY_LLM_CALLS` only if the providers' limits allow it. |
| Ask says the model is not reachable | Keys wrong or expired: `bash update-secrets.sh keys`. |
| Container app fails to pull the image | GHCR package still private (step 3). |
| Deploy job skipped | `ACA_APP` / `ACA_RG` variables not set (step 7). |

Useful commands: `az containerapp logs show -n restock-api -g rg-restock --follow` (live logs) and
`az containerapp revision list -n restock-api -g rg-restock -o table`.
