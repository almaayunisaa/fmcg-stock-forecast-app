#!/usr/bin/env bash
# Keep one replica running so nobody waits for a cold start (e.g. the weeks you are sending applications),
# or let it scale back to zero to stay inside the free grant.
#
#   bash keep-warm.sh on     # min replicas 1: no cold start, uses more of the monthly free grant
#   bash keep-warm.sh off    # min replicas 0: free for demo traffic, first visit after idle waits for start-up
set -euo pipefail
RG="${RG:-rg-restock}"
APP="${APP:-restock-api}"
case "${1:-}" in
  on)  MIN=1 ;;
  off) MIN=0 ;;
  *)   echo "Usage: bash keep-warm.sh on|off"; exit 1 ;;
esac
az containerapp update -n "$APP" -g "$RG" --min-replicas "$MIN" --max-replicas 1 -o none
echo "$APP: min replicas = $MIN"
