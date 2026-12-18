#!/usr/bin/env bash
# Populate a running instance with demo data so the dashboard has something to show.
# Usage: scripts/seed_demo.sh [BASE_URL]   (default http://localhost:8000)
set -euo pipefail

BASE="${1:-http://localhost:8000}"
CID="${MASTER_CLIENT_ID:-admin}"
SECRET="${MASTER_CLIENT_SECRET:-dev-master-secret-change-me}"

TOKEN=$(curl -sf -X POST "$BASE/auth/token?client_id=$CID&client_secret=$SECRET" \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

post() {
  curl -sf -X POST "$BASE/resources/" \
    -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "$1" \
    | python3 -c "import sys,json; r=json.load(sys.stdin); print(r['id'], r['name'], r['status'])"
}

post '{"name":"prod-api-vm","type":"vm","owner":"alice@example.com","region":"us-east-1","ttl_hours":720,"policy_tags":{"env":"prod","cost-centre":"eng-platform"}}'
post '{"name":"ml-training-db","type":"database","owner":"bob@example.com","region":"eu-west-2","ttl_hours":48,"policy_tags":{"env":"staging","cost-centre":"data-science"}}'
post '{"name":"log-archive-bucket","type":"bucket","owner":"carol@example.com","region":"ap-southeast-1","policy_tags":{"env":"prod","cost-centre":"finops"}}'
post '{"name":"resize-function","type":"function","owner":"dave@example.com","region":"us-east-1","ttl_hours":2,"policy_tags":{"env":"dev","cost-centre":"ml-infra"}}'
post '{"name":"staging-db","type":"database","owner":"alice@example.com","region":"us-east-1","policy_tags":{"env":"staging","cost-centre":"eng-platform"}}'
STOP_ID=$(post '{"name":"old-test-vm","type":"vm","owner":"bob@example.com","region":"us-east-1","policy_tags":{"env":"dev","cost-centre":"data-science"}}' | cut -d' ' -f1)

curl -sf -X PATCH "$BASE/resources/$STOP_ID/policy" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"status":"stopped"}' > /dev/null

curl -sf -X POST "$BASE/cost/budgets?cost_centre=eng-platform&monthly_limit=200&alert_threshold=0.8" > /dev/null
curl -sf -X POST "$BASE/cost/budgets?cost_centre=data-science&monthly_limit=300&alert_threshold=0.75" > /dev/null
curl -sf -X POST "$BASE/cost/budgets?cost_centre=finops&monthly_limit=50&alert_threshold=0.9" > /dev/null

echo "Done. Open $BASE/dashboard/ui"
