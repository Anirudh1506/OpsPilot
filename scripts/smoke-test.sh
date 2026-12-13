#!/usr/bin/env bash
# End-to-end checks against a running stack (default: the Docker Compose UI on :3000).
# Usage: scripts/smoke-test.sh [base-url]
# Creates two throwaway organizations. Exits non-zero on the first failed check.
set -euo pipefail
B=${1:-http://localhost:3000}
J='Content-Type: application/json'
pass=0
# Bodies are built in variables first: macOS bash 3.2 brace-expands inline JSON nested in "$(...)",
# which split one request into two. check() also refuses extra args so such a split can't pass silently.
check() { [ $# -eq 3 ] || { echo "  FAIL $1: check got $# args (word-splitting bug)"; exit 1; }
  if [ "$2" = "$3" ]; then echo "  ok   $1"; pass=$((pass+1)); else echo "  FAIL $1: expected '$3', got '$2'"; exit 1; fi; }
json() { python3 -c "import sys,json;d=json.load(sys.stdin);print($1)"; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
register() {
  curl -sf -X POST "$B/api/auth/register" -H "$J" \
    -d "{\"organizationName\":\"$1\",\"email\":\"smoke-$(date +%s%N)-$RANDOM@example.test\",\"displayName\":\"Smoke\",\"password\":\"correct-horse-battery\"}" | json "d['token']"
}

echo "Health"
check "anonymous health is UP" "$(curl -s "$B/actuator/health" | json "d['status']")" "UP"
check "anonymous health hides components" "$(curl -s "$B/actuator/health" | json "'components' in d")" "False"
A=$(register "Smoke A"); AUTH_A="Authorization: Bearer $A"
OTHER=$(register "Smoke B"); AUTH_B="Authorization: Bearer $OTHER"
check "signed-in health shows aiService UP" "$(curl -s "$B/actuator/health" -H "$AUTH_A" | json "d['components']['aiService']['status']")" "UP"

echo "Auth"
check "no token -> 401" "$(code "$B/api/incidents")" "401"
check "bad token -> 401" "$(code "$B/api/incidents" -H 'Authorization: Bearer nope')" "401"

echo "Simulator (Spring -> FastAPI)"
check "6 scenarios" "$(curl -s "$B/api/simulation/scenarios" -H "$AUTH_A" | json "len(d)")" "6"
check "no ground truth exposed" "$(curl -s "$B/api/simulation/scenarios" -H "$AUTH_A" | json "any('ground_truth' in s for s in d)")" "False"
body='{"scenarioId":"db-connection-pool-exhaustion"}'
INC=$(curl -s -X POST "$B/api/incidents/from-scenario" -H "$AUTH_A" -H "$J" -H "X-Correlation-ID: smoke-$$" -d "$body")
check "incident from scenario is OPEN" "$(echo "$INC" | json "d.get('status')")" "OPEN"
check "incident linked to a simulation run" "$(echo "$INC" | json "d.get('simulationRunId') is not None")" "True"
ID=$(echo "$INC" | json "d['id']")
body='{"scenarioId":"nope"}'
check "unknown scenario -> 400" "$(code -X POST "$B/api/incidents/from-scenario" -H "$AUTH_A" -H "$J" -d "$body")" "400"

echo "Lifecycle"
for t in INVESTIGATING AWAITING_APPROVAL COMPLETED; do
  body="{\"targetStatus\":\"$t\",\"reason\":\"smoke\"}"
  check "-> $t" "$(code -X POST "$B/api/incidents/$ID/transitions" -H "$AUTH_A" -H "$J" -d "$body")" "200"
done
body='{"targetStatus":"INVESTIGATING"}'
check "COMPLETED is terminal -> 409" "$(code -X POST "$B/api/incidents/$ID/transitions" -H "$AUTH_A" -H "$J" -d "$body")" "409"
check "history has 4 entries" "$(curl -s "$B/api/incidents/$ID/history" -H "$AUTH_A" | json "len(d)")" "4"

echo "Tenant isolation"
check "other org gets 404" "$(code "$B/api/incidents/$ID" -H "$AUTH_B")" "404"
body='{"targetStatus":"CANCELLED"}'
check "other org cannot transition -> 404" "$(code -X POST "$B/api/incidents/$ID/transitions" -H "$AUTH_B" -H "$J" -d "$body")" "404"
check "other org list is empty" "$(curl -s "$B/api/incidents" -H "$AUTH_B" | json "d['totalItems']")" "0"

echo "Validation"
body='{"title":"x","severity":"SEV9","affectedServices":["a"],"startedAt":"2026-01-01T00:00:00Z"}'
check "bad severity -> 400" "$(code -X POST "$B/api/incidents" -H "$AUTH_A" -H "$J" -d "$body")" "400"
body='{"title":"Smoke","severity":"SEV3","affectedServices":["payment-api"],"startedAt":"2026-01-01T00:00:00Z"}'
check "valid manual incident -> 201" "$(code -X POST "$B/api/incidents" -H "$AUTH_A" -H "$J" -d "$body")" "201"

echo "Frontend"
check "SPA served" "$(code "$B/incidents/some-id")" "200"

echo "All $pass checks passed. Correlation id for the scenario call: smoke-$$"
