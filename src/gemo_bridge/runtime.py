"""Local MCP runtime (see docs/PROTOCOL.md).

Spawns only user-approved stdio servers (shell=False) or connects to
loopback HTTP via the official MCP SDK. Tool results are untrusted data.
"""
import contextlib
import os
from dataclasses import dataclass
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

from gemo_bridge.config import BridgeConfig, HttpServer, StdioServer


@dataclass
class ToolInfo:
    name: str
    description: str
    input_schema: dict[str, Any]


class LocalServerConnection:
    """One approved local MCP server (stdio child or loopback HTTP)."""

    def __init__(self, server_key: str) -> None:
        self.server_key = server_key
        self.tools: list[ToolInfo] = []
        self._session_cm = None
        self._stack: contextlib.AsyncExitStack | None = None
        self._session: ClientSession | None = None

    async def start_stdio(self, server: StdioServer) -> None:
        # shell=False (SDK는 shell을 사용하지 않음), env는 allowlist만 전달
        params = StdioServerParameters(
            command=server.executable,
            args=list(server.argv),
            cwd=server.cwd,
            env={k: v for k, v in os.environ.items() if k in server.env_allowlist} or None,
        )
        self._stack = contextlib.AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self._session = await self._stack.enter_async_context(ClientSession(read, write))
        await self._session.initialize()
        await self._refresh_tools()

    async def start_http(self, server: HttpServer) -> None:
        self._stack = contextlib.AsyncExitStack()
        streams = await self._stack.enter_async_context(streamable_http_client(server.url))
        self._session = await self._stack.enter_async_context(ClientSession(streams[0], streams[1]))
        await self._session.initialize()
        await self._refresh_tools()

    async def _refresh_tools(self) -> None:
        assert self._session is not None
        result = await self._session.list_tools()
        self.tools = [
            ToolInfo(name=t.name, description=t.description or "", input_schema=dict(t.input_schema))
            for t in result.tools
        ]

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        if self._session is None:
            raise RuntimeError(f"{self.server_key} not connected")
        return await self._session.call_tool(tool_name, arguments)

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()  # child process 종료 보장
            self._stack = None
            self._session = None


class LocalMcpManager:
    """Runs approved local servers and enforces the local tool grant."""

    def __init__(self, config: BridgeConfig) -> None:
        self._config = config
        self._connections: dict[str, LocalServerConnection] = {}

    async def start(self) -> None:
        for key, server in self._config.stdio_servers.items():
            conn = LocalServerConnection(key)
            await conn.start_stdio(server)
            self._connections[key] = conn
        for http_key, http_server in self._config.http_servers.items():
            conn = LocalServerConnection(http_key)
            await conn.start_http(http_server)
            self._connections[http_key] = conn

    def inventory(self) -> list[dict[str, Any]]:
        servers = []
        for key, conn in self._connections.items():
            approved = self._config.approved_tools.get(key, [])
            servers.append(
                {
                    "server_key": key,
                    "status": "connected",
                    "tools": [
                        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                        for t in conn.tools
                        if t.name in approved
                    ],
                }
            )
        return servers

    async def invoke(self, server_key: str, tool_name: str, arguments: dict[str, Any]) -> Any:
        # 로컬 grant: 승인된 서버/도구만 (cloud가 임의 지정 불가)
        if server_key not in self._connections:
            raise PermissionError(f"unknown server_key: {server_key}")
        approved = self._config.approved_tools.get(server_key, [])
        if tool_name not in approved:
            raise PermissionError(f"tool not approved locally: {tool_name}")
        conn = self._connections[server_key]
        if tool_name not in {t.name for t in conn.tools}:
            raise PermissionError(f"tool mismatch: {tool_name} not offered by {server_key}")
        return await conn.call(tool_name, arguments)

    async def shutdown(self) -> None:
        for conn in self._connections.values():
            with contextlib.suppress(Exception):
                await conn.close()
        self._connections.clear()
