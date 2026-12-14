#!/usr/bin/env bash
# End-to-end investigations through the full stack (UI proxy -> Spring -> FastAPI/LangGraph -> MCP tools -> Postgres).
# For each scenario: open the incident from the simulator, investigate, check the root cause against ground truth,
# approve the proposed remediation, and wait for the incident to be RESOLVED with a complete audit trail.
# Usage: scripts/e2e.sh [base-url]
set -euo pipefail
B=${1:-http://localhost:3000}
J='Content-Type: application/json'
json() { python3 -c "import sys,json;d=json.load(sys.stdin);print($1)"; }
fail() { echo "  FAIL $1"; exit 1; }
wait_for() {  # url auth python-expr expected
  for _ in $(seq 1 60); do
    v=$(curl -s "$1" -H "$2" | json "$3" 2>/dev/null || true)
    [ "$v" = "$4" ] && return 0
    sleep 1
  done
  fail "timed out waiting for $3 == $4 (last: $v)"
}

run() {  # scenario expected-category expected-service
  local scenario=$1 category=$2 service=$3 started
  started=$(python3 -c "import time;print(time.time())")
  echo "Scenario $scenario"
  body="{\"organizationName\":\"E2E $scenario\",\"email\":\"e2e-$(date +%s)-$RANDOM@example.test\",\"displayName\":\"E2E Admin\",\"password\":\"correct-horse-battery\"}"
  local token; token=$(curl -sf -X POST "$B/api/auth/register" -H "$J" -d "$body" | json "d['token']")
  local auth="Authorization: Bearer $token"
  body="{\"scenarioId\":\"$scenario\"}"
  local id; id=$(curl -sf -X POST "$B/api/incidents/from-scenario" -H "$auth" -H "$J" -d "$body" | json "d['id']")
  body='{"tokenBudget":60000,"memoryStrategy":"banyan"}'
  curl -sf -X POST "$B/api/incidents/$id/investigations" -H "$auth" -H "$J" -d "$body" >/dev/null
  wait_for "$B/api/incidents/$id/investigation" "$auth" "d['status']" "AWAITING_APPROVAL"
  local inv; inv=$(curl -s "$B/api/incidents/$id/investigation" -H "$auth")
  local got; got=$(echo "$inv" | json "d['progress']['report']['category']+'@'+str(d['progress']['report']['root_cause_service'])")
  [ "$got" = "$category@$service" ] || fail "root cause $got, expected $category@$service"
  echo "  ok   root cause $got (confidence $(echo "$inv" | json "d['progress']['report']['confidence']"), $(echo "$inv" | json "d['tokensUsed']") tokens [$(echo "$inv" | json "d['provider']")], $(echo "$inv" | json "d['toolCalls']") tool calls, stop: $(echo "$inv" | json "d['completionReason']"))"
  local transports; transports=$(echo "$inv" | json "len(d['progress']['evidence'])")
  echo "  ok   $transports evidence items, report cites $(echo "$inv" | json "len({i for c in d['progress']['report']['claims'] for i in c['evidence_ids']})") of them"
  wait_for "$B/api/incidents/$id" "$auth" "d['status']" "AWAITING_APPROVAL"
  local action; action=$(curl -s "$B/api/incidents/$id/actions" -H "$auth" | json "d[0]['id']+' '+d[0]['actionType']+' '+d[0]['targetService']")
  echo "  ok   proposed: ${action#* }"
  body='{"approved":true,"reason":"E2E: matches evidence"}'
  curl -sf -X POST "$B/api/incidents/$id/actions/${action%% *}/decision" -H "$auth" -H "$J" -d "$body" >/dev/null
  wait_for "$B/api/incidents/$id" "$auth" "d['status']" "RESOLVED"
  echo "  ok   RESOLVED after approval: $(curl -s "$B/api/incidents/$id/actions" -H "$auth" | json "d[0]['status']+' '+d[0]['result'][:60]")"
  local audit; audit=$(curl -s "$B/api/incidents/$id/audit" -H "$auth" | json "','.join(e['action'] for e in d)")
  [ "$audit" = "INCIDENT_CREATED,INVESTIGATION_STARTED,INVESTIGATION_AWAITING_APPROVAL,REMEDIATION_APPROVED,REMEDIATION_EXECUTED,INVESTIGATION_COMPLETED" ] \
    || fail "audit trail: $audit"
  echo "  ok   audit trail complete ($(python3 -c "import time;print(round(time.time()-$started,1))")s end to end)"
}

run db-connection-pool-exhaustion connection_pool_exhaustion database-service
run deployment-regression deployment_regression order-service
run downstream-degradation downstream_degradation notification-service
echo "All 3 end-to-end scenarios passed."
