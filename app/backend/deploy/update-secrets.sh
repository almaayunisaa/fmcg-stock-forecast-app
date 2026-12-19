#!/usr/bin/env bash
# Change the LLM keys or the allowed frontend origin without rebuilding the image.
#
#   bash update-secrets.sh keys                         # asks for new Groq / Gemini keys
#   bash update-secrets.sh origin https://x.vercel.app  # sets ALLOWED_ORIGINS
set -euo pipefail
RG="${RG:-rg-restock}"
APP="${APP:-restock-api}"
case "${1:-}" in
  keys)
    read -rsp "New Groq API key (Enter to keep): " G; echo
    read -rsp "New Gemini API key (Enter to keep): " M; echo
    S=(); E=()
    [[ -n "$G" ]] && S+=("groq-key=$G") && E+=("GROQ_API_KEY=secretref:groq-key")
    [[ -n "$M" ]] && S+=("gemini-key=$M") && E+=("GEMINI_API_KEY=secretref:gemini-key")
    (( ${#S[@]} )) || { echo "Nothing to change"; exit 0; }
    az containerapp secret set -n "$APP" -g "$RG" --secrets "${S[@]}" -o none
    az containerapp update -n "$APP" -g "$RG" --set-env-vars "${E[@]}" -o none
    echo "Keys updated; a new revision is rolling out." ;;
  origin)
    : "${2:?Give the frontend URL, e.g. https://restock-desk.vercel.app}"
    az containerapp update -n "$APP" -g "$RG" --set-env-vars "ALLOWED_ORIGINS=$2,http://localhost:3000" -o none
    echo "ALLOWED_ORIGINS = $2,http://localhost:3000" ;;
  *) echo "Usage: bash update-secrets.sh keys | origin <url>"; exit 1 ;;
esac
