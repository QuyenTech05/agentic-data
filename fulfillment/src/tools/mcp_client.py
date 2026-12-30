"""Backend-owned client for the dedicated stdio process."""

import sys
from contextlib import ExitStack
from datetime import timedelta
from threading import Lock

import anyio
from anyio.from_thread import start_blocking_portal
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

from agents.factory import REGISTRY
from guardrails.analytics import StopAnalysis
from guardrails.policy import Denied, require_tool
from tools.mcp_contract import Principal, validated_args

TIMEOUT = timedelta(seconds=10)


class MCPUnavailable(RuntimeError):
    pass


class MCPClient:
    def __init__(self):
        self.lock = Lock()
        self.stack = None

    async def _connect(self, *, task_status):
        params = StdioServerParameters(command=sys.executable, args=["-m", "tools.mcp_server"])
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer, read_timeout_seconds=TIMEOUT) as session,
        ):
            await session.initialize()
            stop = anyio.Event()
            task_status.started((session, stop))
            await stop.wait()

    def _session(self):
        with self.lock:
            if self.stack is not None and self.task.done():
                self.stack.close()
                self.stack = None
            if self.stack is None:
                with ExitStack() as stack:
                    portal = stack.enter_context(start_blocking_portal())
                    task, (session, stop) = portal.start_task(self._connect)
                    stack.callback(portal.call, stop.set)
                    self.stack = stack.pop_all()
                    self.portal, self.session, self.task = portal, session, task
            return self.portal, self.session

    def call(self, actor, name, **args):
        require_tool(actor, name, REGISTRY)
        payload = validated_args(name, args).model_dump(mode="json", exclude_unset=True)
        principal = Principal(user_id=str(actor.user_id), role=str(actor.role))
        try:
            portal, session = self._session()
            response = portal.call(
                self._call_tool, session, name, payload, principal.model_dump(mode="json")
            )
        except (
            McpError,
            OSError,
            RuntimeError,
            anyio.BrokenResourceError,
            anyio.ClosedResourceError,
        ) as exc:
            raise MCPUnavailable("mcp_transport") from exc
        data = response.structuredContent or {}
        if response.isError:
            status = data.get("error")
            if status == "forbidden":
                raise Denied()
            if status in {"insufficient_data", "ambiguous_source", "conflict"}:
                raise StopAnalysis(status, **data.get("details", {}))
            raise ValueError("invalid_mcp_tool_call")
        return data["value"]

    @staticmethod
    async def _call_tool(session, name, payload, meta):
        return await session.call_tool(name, payload, meta=meta)

    def close(self):
        with self.lock:
            if self.stack is not None:
                self.stack.close()
                self.stack = None
