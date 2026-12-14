# MCP server and client

Code: [ai-service/app/mcp_server.py](../ai-service/app/mcp_server.py), Python SDK `mcp` 2.3.

## Server

The seven operational tools are exposed as an MCP server over **streamable HTTP**, mounted inside the AI service at `/mcp/`
(stateless, JSON responses).

| Tool | Purpose |
|---|---|
| `search_logs` | Log lines for a service and window, optional level and substring filter, plus matched failure signatures |
| `get_metrics` | Per-period metric series, compared with the same window one day earlier; each series classified (saturated, spike, high, elevated, drop, normal) with an onset time |
| `get_deployment_history` | Deployments and config changes in a window |
| `get_service_health` | Current health per service from the latest metrics |
| `get_service_dependencies` | Dependency graph, upstream and downstream of a service |
| `search_runbooks` | RAG over runbooks and service docs |
| `search_historical_incidents` | RAG over past incident reports |

Resources: `opspilot://services` (service catalogue) and `opspilot://runbooks/{name}`.

Each tool's input schema is generated from its Pydantic model ([tools.py](../ai-service/app/tools.py)): no extra fields, enumerated service
and metric names, bounded windows (≤ 48 h, ≤ 7 days back), bounded limits. Tools return a structured `ToolExecution`
(`status: ok | error | rejected | timeout`, summary, data, findings, sources, duration). A tool never raises to the caller; internal errors
are reported without details. Each call runs with a 10-second timeout.

## Authorization and tenancy

- The mount requires `X-Internal-Token` (constant-time compare). Without it: 401. The AI service has no published port in Compose.
- The organization and the incident's detection time come from the `X-Organization-Id` and `X-Detected-At` request headers,
  set by the trusted caller. They are **not** tool arguments, so a model cannot query another tenant. Tested in `tests/test_mcp_and_api.py`.
- All tools are read-only. Remediation is not an MCP tool; it runs only through the approval flow.

## Client

`execute_tool()` dispatches every tool call the investigation makes:

- `OPSPILOT_TOOL_TRANSPORT=mcp` (the Compose default): an MCP client (`Client` over `streamable_http_client`) calls the server at
  `OPSPILOT_MCP_URL` with the token and tenancy headers. Each execution is recorded with `transport = mcp`.
- `local`: calls the same function in process (used by unit tests and the benchmark for speed).

Verified on the Docker stack: after the E2E run, `ai.tool_executions` held 24 executions, all `transport = mcp`, all `ok`.

## Using it from another MCP client

The server is internal. To try it from outside, port-forward the AI service and send the headers, e.g. with the MCP Inspector:
URL `http://localhost:8000/mcp/`, headers `X-Internal-Token`, `X-Organization-Id`, optional `X-Detected-At`. *(Not verified with the Inspector;
verified with the Python client in tests.)*
