"""Bridge WSS client loop (see docs/PROTOCOL.md).

Connects outbound to the gateway, performs the hello handshake, sends
heartbeats and inventory, and dispatches tool.invoke to the LocalMcpManager.
Side-effecting calls are never replayed after a disconnect.
"""
import asyncio
import contextlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import websockets

from gemo_bridge import system_info
from gemo_bridge.runtime import LocalMcpManager
from gemo_bridge.storage import StorageManager

from .constants import HEARTBEAT_INTERVAL_S, PROTOCOL_VERSION, SUPPORTED_VERSIONS
from .rclone import RcloneError


class BridgeConnection:
    def __init__(
        self,
        ws_url: str,
        device_token: str,
        manager: LocalMcpManager,
        mounts: dict[str, str] | None = None,
        gateway_host: str | None = None,
        storage: StorageManager | None = None,
    ) -> None:
        self._ws_url = ws_url
        self._device_token = device_token
        self._manager = manager
        self._mounts = mounts or {}
        self._storage = storage
        # 에셋 HTTPS 허용 호스트: 명시 없으면 ws_url 호스트에서 유도
        self._gateway_host = gateway_host if gateway_host is not None else (urlparse(ws_url).hostname or None)
        self._pending: dict[str, asyncio.Future] = {}
        self._closed = False

    async def _send(self, ws, msg_type: str, payload: dict[str, Any], request_id: str | None = None) -> None:
        message: dict[str, Any] = {"v": PROTOCOL_VERSION, "type": msg_type, "payload": payload}
        if request_id is not None:
            message["request_id"] = request_id
        await ws.send(json.dumps(message))

    async def run(self) -> None:
        async with websockets.connect(
            self._ws_url, additional_headers={"Authorization": f"Bearer {self._device_token}"}
        ) as ws:
            await self._send(ws, "hello", {"supportedVersions": list(SUPPORTED_VERSIONS)})
            ack = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if ack.get("type") != "hello_ack":
                raise RuntimeError(f"handshake failed: {ack}")
            version = ack["payload"]["selectedVersion"]
            if version not in SUPPORTED_VERSIONS:
                raise RuntimeError(f"unsupported version selected: {version}")

            await self._send(
                ws,
                "inventory",
                {
                    "servers": self._manager.inventory(),
                    "storage": self._storage.inventory() if self._storage is not None else [],
                },
            )

            heartbeat = asyncio.create_task(self._heartbeat_loop(ws))
            try:
                await self._receive_loop(ws)
            finally:
                self._closed = True
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
                # 미완료 invoke는 명확히 실패 처리 (재실행 없음)
                for future in self._pending.values():
                    if not future.done():
                        future.set_exception(ConnectionError("BRIDGE_OFFLINE"))
                self._pending.clear()

    async def _heartbeat_loop(self, ws) -> None:
        seq = 0
        while not self._closed:
            await asyncio.sleep(HEARTBEAT_INTERVAL_S)
            seq += 1
            with contextlib.suppress(Exception):
                await self._send(ws, "heartbeat", {"seq": seq})

    async def _receive_loop(self, ws) -> None:
        async for raw in ws:
            message = json.loads(raw)
            msg_type = message.get("type")
            payload = message.get("payload") or {}
            request_id = message.get("request_id")

            if msg_type == "heartbeat_ack":
                continue
            if msg_type == "event.log":
                # 게이트웨이 event.log는 무시한다 — 응답하면 양쪽이 서로 UNSUPPORTED_TYPE을 주고받으며 루프된다
                continue
            if msg_type == "tool.cancel":
                future = self._pending.pop(request_id or "", None)
                if future is not None and not future.done():
                    future.set_exception(asyncio.CancelledError())
                # 알 수 없는 request_id는 조용히 무시 (응답 없음)
                continue
            if msg_type == "tool.invoke":
                asyncio.create_task(self._handle_invoke(ws, request_id, payload))
                continue
            if msg_type == "asset.fetch":
                asyncio.create_task(self._handle_fetch(ws, request_id, payload))
                continue
            if msg_type == "storage.list":
                asyncio.create_task(self._handle_storage_list(ws, request_id, payload))
                continue
            if msg_type == "storage.preview":
                asyncio.create_task(self._handle_storage_preview(ws, request_id, payload))
                continue
            if msg_type == "storage.download":
                asyncio.create_task(self._handle_storage_download(ws, request_id, payload))
                continue
            if msg_type == "system.info":
                asyncio.create_task(self._handle_system_info(ws, request_id))
                continue
            with contextlib.suppress(Exception):
                payload = {"level": "error", "eventCode": "UNSUPPORTED_TYPE", "details": {"type": msg_type}}
                await self._send(ws, "event.log", payload)

    async def _handle_system_info(self, ws, request_id: str | None) -> None:
        """Read local capacity numbers for the recommendation preset.

        Only CPU/RAM/GPU/storage capacities are returned; no hostname, serial,
        username, or filesystem path leaves the Bridge.
        """
        try:
            profile = await asyncio.to_thread(system_info.collect_system_profile)
            result = {"status": "ok", "result": profile}
        except asyncio.CancelledError:
            result = {"status": "unknown", "error": {"code": "OUTCOME_UNKNOWN"}}
        except Exception:  # noqa: BLE001 - detection failure stays a safe error
            result = {
                "status": "error",
                "error": {"code": "SYSTEM_INFO_FAILURE", "message": "사양을 읽지 못했습니다"},
            }
        await self._send(ws, "system.result", result, request_id)

    async def _handle_storage_list(self, ws, request_id: str | None, payload: dict[str, Any]) -> None:
        if self._storage is None:
            result = {"status": "error", "error": {"code": "STORAGE_DISABLED", "message": "storage is not configured"}}
            await self._send(ws, "storage.result", result, request_id)
            return
        try:
            raw_depth = payload.get("maxDepth")
            entries = await self._storage.list_entries(
                str(payload.get("mountKey") or ""),
                str(payload.get("path") or ""),
                recursive=bool(payload.get("recursive", False)),
                max_depth=int(raw_depth) if raw_depth is not None else None,
            )
            result = {"status": "ok", "result": {"entries": entries}}
        except PermissionError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_DENIED", "message": str(exc)[:200]}}
        except ValueError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_INVALID", "message": str(exc)[:200]}}
        except RcloneError as exc:
            result = {"status": "error", "error": {"code": exc.code, "message": str(exc)[:200]}}
        except asyncio.CancelledError:
            result = {"status": "unknown", "error": {"code": "OUTCOME_UNKNOWN"}}
        except Exception as exc:  # noqa: BLE001
            result = {"status": "error", "error": {"code": "STORAGE_FAILURE", "message": str(exc)[:200]}}
        await self._send(ws, "storage.result", result, request_id)

    async def _handle_storage_preview(self, ws, request_id: str | None, payload: dict[str, Any]) -> None:
        if self._storage is None:
            result = {"status": "error", "error": {"code": "STORAGE_DISABLED", "message": "storage is not configured"}}
            await self._send(ws, "storage.result", result, request_id)
            return
        try:
            preview = await self._storage.preview(
                str(payload.get("mountKey") or ""),
                str(payload.get("path") or ""),
            )
            result = {"status": "ok", "result": preview}
        except PermissionError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_DENIED", "message": str(exc)[:200]}}
        except ValueError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_INVALID", "message": str(exc)[:200]}}
        except RcloneError as exc:
            result = {"status": "error", "error": {"code": exc.code, "message": str(exc)[:200]}}
        except asyncio.CancelledError:
            result = {"status": "unknown", "error": {"code": "OUTCOME_UNKNOWN"}}
        except Exception as exc:  # noqa: BLE001
            result = {"status": "error", "error": {"code": "STORAGE_FAILURE", "message": str(exc)[:200]}}
        await self._send(ws, "storage.result", result, request_id)

    async def _handle_storage_download(self, ws, request_id: str | None, payload: dict[str, Any]) -> None:
        if self._storage is None:
            result = {"status": "error", "error": {"code": "STORAGE_DISABLED", "message": "storage is not configured"}}
            await self._send(ws, "storage.result", result, request_id)
            return
        try:
            local_mount_id = str(payload.get("localMountId") or "")
            root = self._mounts.get(local_mount_id)
            if root is None:
                raise PermissionError("local mount is not approved")
            raw_max = payload.get("maxBytes")
            copied = await self._storage.download_to_mount(
                str(payload.get("mountKey") or ""),
                str(payload.get("path") or ""),
                Path(root),
                str(payload.get("relativePath") or ""),
                max_bytes=int(raw_max) if raw_max is not None else None,
            )
            result = {"status": "ok", "result": copied}
        except PermissionError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_DENIED", "message": str(exc)[:200]}}
        except ValueError as exc:
            result = {"status": "error", "error": {"code": "STORAGE_INVALID", "message": str(exc)[:200]}}
        except RcloneError as exc:
            result = {"status": "error", "error": {"code": exc.code, "message": str(exc)[:200]}}
        except asyncio.CancelledError:
            result = {"status": "unknown", "error": {"code": "OUTCOME_UNKNOWN"}}
        except Exception as exc:  # noqa: BLE001
            result = {"status": "error", "error": {"code": "STORAGE_FAILURE", "message": str(exc)[:200]}}
        await self._send(ws, "storage.result", result, request_id)

    async def _handle_fetch(self, ws, request_id: str | None, payload: dict[str, Any]) -> None:
        """승인된 마운트로 에셋을 안전하게 저장한다."""
        import hashlib
        from pathlib import Path as _Path

        import httpx as _httpx

        from gemo_bridge.transfer import TransferError, write_atomic

        try:
            mount_id = payload.get("mountId", "")
            root = self._mounts.get(mount_id)
            if root is None:
                raise PermissionError("승인되지 않은 mount입니다")
            parsed = urlparse(payload.get("url", ""))
            host = parsed.hostname or ""
            # http는 loopback만, https는 게이트웨이 호스트만 (TLS는 httpx 기본 검증)
            allowed = (parsed.scheme == "http" and host in ("127.0.0.1", "localhost")) or (
                parsed.scheme == "https" and self._gateway_host is not None and host == self._gateway_host
            )
            if not allowed:
                raise PermissionError("transfer URL이 허용되지 않습니다")
            async with _httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.get(
                    payload.get("url", ""), headers={"Authorization": f"Bearer {payload.get('grant', '')}"}
                )
                resp.raise_for_status()
                data = resp.content
            expected_bytes = int(payload.get("bytes") or 0)
            if expected_bytes and len(data) != expected_bytes:
                raise TransferError("크기 불일치")
            expected_hash = payload.get("sha256") or ""
            if expected_hash and hashlib.sha256(data).hexdigest() != expected_hash:
                raise TransferError("sha256 불일치")
            write_atomic(_Path(root), payload.get("relativePath", ""), data)
            result = {
                "status": "ok",
                "relativePath": payload.get("relativePath", ""),
                "bytes": len(data),
                "sha256": expected_hash,
            }
            await self._send(ws, "asset.result", result, request_id)
        except (PermissionError, TransferError) as exc:
            out = {"status": "error", "error": {"code": "TRANSFER_DENIED", "message": str(exc)}}
            await self._send(ws, "asset.result", out, request_id)
        except Exception as exc:  # noqa: BLE001
            out = {"status": "error", "error": {"code": "TRANSFER_FAILURE", "message": str(exc)[:200]}}
            await self._send(ws, "asset.result", out, request_id)

    async def _handle_invoke(self, ws, request_id: str | None, payload: dict[str, Any]) -> None:
        server_key = payload.get("serverKey", "")
        tool_name = payload.get("toolName", "")
        arguments = payload.get("arguments") or {}
        try:
            result = await self._manager.invoke(server_key, tool_name, arguments)
            text = getattr(result, "content", None)
            summary = next((getattr(c, "text", "") for c in text or []), str(result))
            await self._send(ws, "tool.result", {"status": "ok", "result": {"content": summary}}, request_id)
        except PermissionError as exc:
            payload = {"status": "error", "error": {"code": "PERMISSION", "message": str(exc)}}
            await self._send(ws, "tool.result", payload, request_id)
        except asyncio.CancelledError:
            payload = {"status": "unknown", "error": {"code": "OUTCOME_UNKNOWN"}}
            await self._send(ws, "tool.result", payload, request_id)
        except Exception as exc:  # noqa: BLE001
            payload = {"status": "error", "error": {"code": "TOOL_FAILURE", "message": str(exc)[:200]}}
            await self._send(ws, "tool.result", payload, request_id)

    async def call_tool(
        self, request_id: str, server_key: str, tool_name: str, arguments: dict[str, Any], timeout: float = 15.0
    ) -> Any:
        """테스트 훅: 게이트웨이가 보내는 invoke를 기다리는 대신 직접 트리거할 때 사용."""
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[request_id] = future
        return await asyncio.wait_for(future, timeout)
