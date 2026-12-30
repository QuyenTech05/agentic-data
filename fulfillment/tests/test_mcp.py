import sys
from uuid import uuid4

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

from agents.factory import REGISTRY
from guardrails.policy import Actor, Denied, Role
from tools.mcp_client import MCPClient


def test_stdio_registers_all_enabled_tools_and_checks_request_on_server():
    async def exercise():
        params = StdioServerParameters(command=sys.executable, args=["-m", "tools.mcp_server"])
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert {tool.name for tool in (await session.list_tools()).tools} == REGISTRY.keys()
            ops = {"user_id": str(uuid4()), "role": "OPERATIONS"}
            finance = {**ops, "role": "FINANCE"}
            no_session = await session.call_tool("generate_chart", {"series": {"HN": 14}})
            assert no_session.isError
            invalid = await session.call_tool(
                "generate_chart", {"series": {"HN": "14"}}, meta=finance
            )
            assert invalid.isError and invalid.structuredContent == {"error": "invalid_tool_call"}
            denied = await session.call_tool("calculate_payroll_summary", {"rows": []}, meta=ops)
            assert denied.isError and denied.structuredContent == {"error": "forbidden"}
            chart = await session.call_tool("generate_chart", {"series": {"HN": 14}}, meta=finance)
            assert not chart.isError
            assert chart.structuredContent == {"value": {"chart": "bar", "series": {"HN": 14}}}

    anyio.run(exercise)


def test_client_rejects_invalid_calls_before_connecting():
    client = MCPClient()
    actor = Actor(uuid4(), Role.OPERATIONS)
    with pytest.raises(Denied):
        client.call(actor, "calculate_payroll_summary", rows=[])
    with pytest.raises(ValidationError):
        client.call(actor, "generate_chart", series={"HN": 14}, role="FINANCE")
    assert client.stack is None
