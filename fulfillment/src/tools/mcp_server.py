"""Private stdio entry point. Only the authenticated backend supplies request metadata."""

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from guardrails.analytics import StopAnalysis
from guardrails.policy import Denied
from tools.mcp_contract import HANDLERS, Principal, error_payload, execute, input_schema

server = Server("agentic-data")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [types.Tool(name=name, inputSchema=input_schema(name)) for name in HANDLERS]


@server.call_tool(validate_input=False)
async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
    try:
        meta = server.request_context.meta
        principal = Principal.model_validate(
            meta.model_dump(exclude={"progressToken"}) if meta else {}
        )
        value = await anyio.to_thread.run_sync(execute, principal.actor(), name, arguments)
    except (ValidationError, StopAnalysis, Denied, KeyError, ValueError) as exc:
        return types.CallToolResult(content=[], structuredContent=error_payload(exc), isError=True)
    return types.CallToolResult(content=[], structuredContent={"value": value})


async def main():
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
