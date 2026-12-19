#!/usr/bin/env bash
# One-time setup of the backend on Azure Container Apps (Consumption plan, scales to zero).
# Run it in Azure Cloud Shell (Bash) after the GitHub workflow has pushed the image and the GHCR package is public.
#
#   GITHUB_OWNER=your-github-name FRONTEND_URL=https://your-app.vercel.app bash azure-setup.sh
#
# Optional: RG, LOCATION, ENV_NAME, APP, IMAGE. Keys are asked for interactively and stored as Container Apps
# secrets, never in the image or the repo.
set -euo pipefail

: "${GITHUB_OWNER:?Set GITHUB_OWNER to your GitHub user or organization name}"
RG="${RG:-rg-restock}"
LOCATION="${LOCATION:-southeastasia}"
ENV_NAME="${ENV_NAME:-restock-env}"
APP="${APP:-restock-api}"
IMAGE="${IMAGE:-ghcr.io/${GITHUB_OWNER,,}/restock-api:latest}"
FRONTEND_URL="${FRONTEND_URL:-}"

read -rsp "Groq API key (Enter to skip): " GROQ_KEY; echo
read -rsp "Gemini API key (Enter to skip): " GEMINI_KEY; echo

echo "==> Preparing the subscription"
az extension add --name containerapp --upgrade -y --only-show-errors
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait

echo "==> Resource group $RG in $LOCATION"
az group create -n "$RG" -l "$LOCATION" -o none

echo "==> Container Apps environment $ENV_NAME (no Log Analytics workspace, so no log storage charges)"
az containerapp env create -n "$ENV_NAME" -g "$RG" -l "$LOCATION" --logs-destination none -o none

SECRETS=()
ENVS=("ALLOWED_ORIGINS=${FRONTEND_URL:+$FRONTEND_URL,}http://localhost:3000" "CHAT_DAILY_LLM_CALLS=300" "LLM_CHAIN=groq,gemini")
if [[ -n "$GROQ_KEY" ]]; then SECRETS+=("groq-key=$GROQ_KEY"); ENVS+=("GROQ_API_KEY=secretref:groq-key"); fi
if [[ -n "$GEMINI_KEY" ]]; then SECRETS+=("gemini-key=$GEMINI_KEY"); ENVS+=("GEMINI_API_KEY=secretref:gemini-key"); fi

echo "==> Container app $APP from $IMAGE (0.5 vCPU, 1 GiB, 0 to 1 replica)"
args=(-n "$APP" -g "$RG" --environment "$ENV_NAME" --image "$IMAGE"
      --ingress external --target-port 8000
      --cpu 0.5 --memory 1.0Gi --min-replicas 0 --max-replicas 1
      --env-vars "${ENVS[@]}" -o none)
if (( ${#SECRETS[@]} )); then args+=(--secrets "${SECRETS[@]}"); fi
az containerapp create "${args[@]}"

FQDN=$(az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv)
echo
echo "Backend URL: https://$FQDN"
echo "Check it:    curl https://$FQDN/health"
echo
echo "Next: set NEXT_PUBLIC_API_URL=https://$FQDN in Vercel, then see DEPLOY.md for auto-deploy from GitHub."
