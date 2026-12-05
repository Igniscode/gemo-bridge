"""Bridge 재접속/프로토콜 단위 테스트 — 게이트웨이 없이 동작해야 한다."""
import json

import pytest

from gemo_bridge.config import parse_config
from gemo_bridge.connection import BridgeConnection
from gemo_bridge.main import compute_backoff
from gemo_bridge.runtime import LocalMcpManager


class FakeWs:
    """수신 큐 + 보낸 메시지 기록용 가짜 WebSocket (_receive_loop 테스트용)."""

    def __init__(self, incoming: list[str]) -> None:
        self._incoming = list(incoming)
        self.sent: list[dict] = []

    def __aiter__(self) -> "FakeWs":
        return self

    async def __anext__(self) -> str:
        if not self._incoming:
            raise StopAsyncIteration
        return self._incoming.pop(0)

    async def send(self, raw: str) -> None:
        self.sent.append(json.loads(raw))


def _bridge() -> BridgeConnection:
    manager = LocalMcpManager(parse_config({"servers": []}))
    return BridgeConnection("ws://127.0.0.1:8765/bridge/v1", "test-token", manager)


def _msg(msg_type: str, payload: dict | None = None, request_id: str | None = None) -> str:
    message: dict = {"v": 1, "type": msg_type, "payload": payload or {}}
    if request_id is not None:
        message["request_id"] = request_id
    return json.dumps(message)


@pytest.mark.asyncio
async def test_event_log_from_gateway_produces_no_response() -> None:
    """event.log를 응답으로 되받으면 양쪽이 무한 루프에 빠진다 — 무시해야 한다."""
    ws = FakeWs(
        [
            _msg("event.log", {"level": "info", "eventCode": "INVENTORY_RECEIVED"}),
            _msg("event.log", {"level": "error", "eventCode": "UNSUPPORTED_TYPE", "details": {"type": "x"}}),
        ]
    )
    await _bridge()._receive_loop(ws)
    assert ws.sent == []


@pytest.mark.asyncio
async def test_unknown_type_still_gets_unsupported_response() -> None:
    """알 수 없는 타입은 기존대로 UNSUPPORTED_TYPE으로 거부한다 (성공 위장 금지)."""
    ws = FakeWs([_msg("totally.unknown", {"a": 1})])
    await _bridge()._receive_loop(ws)
    assert len(ws.sent) == 1
    assert ws.sent[0]["type"] == "event.log"
    assert ws.sent[0]["payload"]["eventCode"] == "UNSUPPORTED_TYPE"


@pytest.mark.asyncio
async def test_tool_cancel_unknown_request_id_gets_no_response() -> None:
    ws = FakeWs([_msg("tool.cancel", {}, request_id="does-not-exist")])
    await _bridge()._receive_loop(ws)
    assert ws.sent == []


@pytest.mark.asyncio
async def test_heartbeat_ack_gets_no_response() -> None:
    ws = FakeWs([_msg("heartbeat_ack", {"seq": 1})])
    await _bridge()._receive_loop(ws)
    assert ws.sent == []


def test_compute_backoff_bounds() -> None:
    """지연은 항상 1s..30s 사이고, 시도가 오르면 상한(30s)에 수렴한다."""
    for attempt in range(40):
        delay = compute_backoff(attempt)
        assert isinstance(delay, float)
        assert 1.0 <= delay <= 30.0, f"attempt={attempt} delay={delay}"
    # 상한 도달 후에도 30 * (1 ± 0.2) 이내로 유지 (클램프)
    for _ in range(50):
        assert compute_backoff(10) <= 30.0
        assert compute_backoff(10) >= 1.0


def test_compute_backoff_grows_with_attempt() -> None:
    """지터를 고려해도 attempt 0은 ~1s, attempt 5는 상한 근처여야 한다."""
    samples0 = [compute_backoff(0) for _ in range(100)]
    assert max(samples0) <= 1.2 * 1.0 + 1e-9  # 1s ±20%
    assert min(samples0) >= 1.0  # 클램프 하한
    samples5 = [compute_backoff(5) for _ in range(100)]
    assert max(samples5) <= 30.0
    assert min(samples5) >= 30.0 * 0.8 - 1e-9  # 30s ±20%


def test_backoff_rejects_negative_attempt() -> None:
    assert 1.0 <= compute_backoff(-5) <= 30.0


@pytest.mark.parametrize("attempt", [0, 1, 2, 3, 4, 5, 6, 100, 10_000])
def test_compute_backoff_never_explodes(attempt: int) -> None:
    """매우 큰 attempt에서도 int 곱 폭발/OverflowError 없이 상한 내로 반환."""
    delay = compute_backoff(attempt)
    assert 1.0 <= delay <= 30.0
