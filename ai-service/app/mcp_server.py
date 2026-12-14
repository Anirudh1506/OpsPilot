"""MCP server for the operational tools, and the transport the investigation uses to call them.

Internal vs MCP: app/tools.py is the tool implementation (validation, timeouts, typed results). This module
publishes the same registry over MCP (Streamable HTTP at /mcp, behind the internal token) with discovery
(tools/list), invocation (tools/call) and resources. With OPSPILOT_TOOL_TRANSPORT=mcp the investigation calls
tools through an MCP client instead of in-process, so the agent depends only on the MCP contract.

Tenancy: the organization and incident anchor travel in X-Organization-Id / X-Detected-At headers set by the
trusted caller (the AI service itself, authenticated by X-Internal-Token), never as model-chosen arguments.
"""

import asyncio
import inspect
import os
from datetime import UTC, datetime

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import Context, MCPServer

from app import db, tools
from app.rag import KNOWLEDGE_DIR
from app.simulator import store
from app.simulator.environment import DEPENDENCIES, SERVICES

mcp = MCPServer(name="opspilot-ops-tools", version="1.0.0",
                instructions="Read-only operational tools over the OpsPilot simulated estate. Scope comes from request headers.")


def _context(ctx: Context) -> tools.ToolContext:
    headers = {k.lower(): v for k, v in (ctx.headers or {}).items()}
    org, detected = headers.get("x-organization-id"), headers.get("x-detected-at")
    if not org or not detected:
        raise ValueError("missing X-Organization-Id / X-Detected-At headers")
    with db.connect() as conn:
        runs = store.runs_for(conn, org)
    return tools.ToolContext(organization_id=org, runs=runs, now=datetime.now(UTC), detected_at=datetime.fromisoformat(detected))


def _register(tool: tools.Tool) -> None:
    def handler(ctx: Context, **arguments) -> tools.ToolExecution:
        # Arguments arrive already validated by MCP against the schema below; execute() validates again (defence in depth).
        args = {k: v for k, v in arguments.items() if v is not None}
        return tools.execute(tool.name, args, _context(ctx))

    params = [inspect.Parameter("ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Context)]
    for name, field in tool.args_model.model_fields.items():
        default = inspect.Parameter.empty if field.is_required() else field.default
        params.append(inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=field.annotation))
    handler.__signature__ = inspect.Signature(params, return_annotation=tools.ToolExecution)
    handler.__annotations__ = {p.name: p.annotation for p in params} | {"return": tools.ToolExecution}
    handler.__name__ = tool.name
    mcp.add_tool(handler, name=tool.name, description=tool.description, structured_output=True)


for _tool in tools.TOOLS.values():
    _register(_tool)


@mcp.resource("opspilot://services", mime_type="application/json")
def services_resource() -> dict:
    """Service catalog with dependencies."""
    return {"services": [{"name": s, "calls": DEPENDENCIES[s]} for s in SERVICES]}


@mcp.resource("opspilot://runbooks/{name}", mime_type="text/markdown")
def runbook_resource(name: str) -> str:
    """A runbook's markdown by file name (e.g. db-connection-exhaustion)."""
    path = KNOWLEDGE_DIR / "runbooks" / f"{name}.md"
    if not path.is_file():
        raise ValueError(f"unknown runbook: {name}")
    return path.read_text()


# ---------- client side ----------

def transport() -> str:
    return os.environ.get("OPSPILOT_TOOL_TRANSPORT", "local")


async def _call_mcp(url: str, name: str, arguments: dict, ctx: tools.ToolContext) -> tools.ToolExecution:
    headers = {"X-Internal-Token": os.environ.get("INTERNAL_API_TOKEN", "dev-internal-token"),
               "X-Organization-Id": ctx.organization_id, "X-Detected-At": ctx.detected_at.isoformat()}
    async with httpx2.AsyncClient(headers=headers, timeout=tools.TOOL_TIMEOUT_SECONDS + 5) as http:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            result = await client.call_tool(name, arguments)
    if result.is_error:
        text = " ".join(getattr(c, "text", "") for c in result.content)
        return tools.ToolExecution(tool=name, arguments=arguments, status="rejected", latency_ms=0, error=text[:500])
    return tools.ToolExecution.model_validate(result.structured_content)


def execute_tool(name: str, arguments: dict, ctx: tools.ToolContext) -> tuple[tools.ToolExecution, str]:
    """Run a tool through the configured transport. Returns the execution and the transport used."""
    if transport() != "mcp":
        return tools.execute(name, arguments, ctx), "local"
    url = os.environ.get("OPSPILOT_MCP_URL", "http://127.0.0.1:8000/mcp/")
    try:
        return asyncio.run(_call_mcp(url, name, arguments, ctx)), "mcp"
    except Exception as e:  # transport failure is a tool failure the agent can reason about, not a crash
        return tools.ToolExecution(tool=name, arguments=arguments, status="error", latency_ms=0,
                                   error=f"MCP transport error ({type(e).__name__})"), "mcp"
