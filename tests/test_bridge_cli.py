"""Bridge CLI 인자 파싱 검증 — 라이브 게이트웨이를 요구하지 않는다.

게이트웨이가 없어도 통과해야 한다 (help/인자 오류/파일 오류만 검증).
라이브 게이트웨이성 테스트가 생기면 GEMO_GATEWAY_URL 가용 여부로 skip 한다.
"""
import json
import os
import re
import socket
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest
from typer.testing import CliRunner

from gemo_bridge import __version__
from gemo_bridge.constants import PROTOCOL_VERSION
from gemo_bridge.main import app

runner = CliRunner()

GATEWAY_BASE = "http://127.0.0.1:8765"  # 프로세스 없음 — 파싱/오류 경로 전용


def gateway_available() -> bool:
    """라이브 게이트웨이가 떠 있는지 — 없으면 라이브 테스트를 skip 한다."""
    url = os.environ.get("GEMO_GATEWAY_URL")
    if not url:
        return False
    parsed = urlparse(url)
    host, port = parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


requires_gateway = pytest.mark.skipif(not gateway_available(), reason="gateway not available (GEMO_GATEWAY_URL)")


def _plain(text: str) -> str:
    """ANSI·공백 제거 — rich 렌더링과 줄바꿈 차이에 무관하게 검증한다."""
    return re.sub(r"\s+", "", re.sub(r"\x1b\[[0-9;]*m", "", text))


def test_root_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "pair" in result.output
    assert "run" in result.output
    assert "status" in result.output


def test_root_version_option() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert f"gemo-bridge {__version__}" in result.output


def test_status_reports_version_and_missing_device_file(tmp_path: Path) -> None:
    result = runner.invoke(app, ["status", "--device", str(tmp_path / "missing.json")])
    assert result.exit_code == 0
    assert f"gemo-bridge {__version__} (protocol v{PROTOCOL_VERSION})" in result.output
    assert "not found" in result.output


def test_status_never_prints_token_contents(tmp_path: Path) -> None:
    device = tmp_path / "device.json"
    device.write_text(json.dumps({"device_token": "secret-token-value"}), encoding="utf-8")
    result = runner.invoke(app, ["status", "--device", str(device)])
    assert result.exit_code == 0
    assert "found" in result.output
    assert "secret-token-value" not in result.output


def test_pair_help() -> None:
    result = runner.invoke(app, ["pair", "--help"])
    assert result.exit_code == 0
    assert "--server" in _plain(result.output)
    assert "--out" in _plain(result.output)


def test_run_help() -> None:
    result = runner.invoke(app, ["run", "--help"])
    assert result.exit_code == 0
    assert "--server" in _plain(result.output)
    assert "--config" in _plain(result.output)
    assert "--device" in _plain(result.output)
    assert "--mounts" in _plain(result.output)


def test_pair_requires_server() -> None:
    result = runner.invoke(app, ["pair"])
    assert result.exit_code != 0


def test_pair_rejects_non_http_server() -> None:
    result = runner.invoke(app, ["pair", "--server", "ftp://example.com"])
    assert result.exit_code != 0


def test_pair_never_prints_poll_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        def __init__(self, payload: dict) -> None:
            self._payload = payload
            self.status_code = 200

        def json(self) -> dict:
            return self._payload

    responses = [
        FakeResponse({"data": {"code": "ABC123", "pollSecret": "secret-poll-value"}}),
        FakeResponse(
            {"data": {"status": "approved", "deviceId": "dev1", "deviceToken": "secret-device-token"}}
        ),
    ]
    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: responses.pop(0))
    monkeypatch.setattr("gemo_bridge.main.time.sleep", lambda _seconds: None)
    out = tmp_path / "device.json"
    result = runner.invoke(app, ["pair", "--server", GATEWAY_BASE, "--out", str(out)])
    assert result.exit_code == 0
    assert "ABC123" in result.output
    assert "secret-poll-value" not in result.output
    assert "secret-device-token" not in result.output
    assert out.exists()


def test_run_requires_required_options() -> None:
    result = runner.invoke(app, ["run"])
    assert result.exit_code != 0
    result = runner.invoke(app, ["run", "--server", GATEWAY_BASE])
    assert result.exit_code != 0  # --config/--device 누락


def test_run_rejects_bad_server_scheme(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        ["run", "--server", "not-a-url", "--config", str(tmp_path / "c.json"), "--device", str(tmp_path / "d.json")],
    )
    assert result.exit_code != 0


def test_run_rejects_invalid_mounts_json(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"servers": []}), encoding="utf-8")
    device = tmp_path / "device.json"
    device.write_text(json.dumps({"device_id": "d1", "device_token": "t1"}), encoding="utf-8")
    result = runner.invoke(
        app,
        [
            "run",
            "--server",
            GATEWAY_BASE,
            "--config",
            str(config),
            "--device",
            str(device),
            "--mounts",
            "{not-json",
        ],
    )
    assert result.exit_code != 0


def test_run_rejects_mounts_non_object(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"servers": []}), encoding="utf-8")
    device = tmp_path / "device.json"
    device.write_text(json.dumps({"device_id": "d1", "device_token": "t1"}), encoding="utf-8")
    result = runner.invoke(
        app,
        ["run", "--server", GATEWAY_BASE, "--config", str(config), "--device", str(device), "--mounts", '["a"]'],
    )
    assert result.exit_code != 0


def test_run_missing_config_file_exits_nonzero(tmp_path: Path) -> None:
    device = tmp_path / "device.json"
    device.write_text(json.dumps({"device_token": "t1"}), encoding="utf-8")
    result = runner.invoke(
        app,
        ["run", "--server", GATEWAY_BASE, "--config", str(tmp_path / "missing.json"), "--device", str(device)],
    )
    assert result.exit_code != 0


def test_run_missing_device_file_exits_nonzero(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"servers": []}), encoding="utf-8")
    result = runner.invoke(
        app,
        ["run", "--server", GATEWAY_BASE, "--config", str(config), "--device", str(tmp_path / "missing.json")],
    )
    assert result.exit_code != 0


def test_run_device_file_without_token_exits_nonzero(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"servers": []}), encoding="utf-8")
    device = tmp_path / "device.json"
    device.write_text(json.dumps({"device_id": "d1"}), encoding="utf-8")  # device_token 없음
    result = runner.invoke(app, ["run", "--server", GATEWAY_BASE, "--config", str(config), "--device", str(device)])
    assert result.exit_code != 0


@requires_gateway
def test_pair_bootstrap_reaches_live_gateway() -> None:
    """GEMO_GATEWAY_URL이 있을 때만: bootstrap 응답에 code/pollSecret이 있다.

    승인 대기(폴링)는 하지 않으므로 토큰 파일은 생기지 않는다.
    """
    base = os.environ["GEMO_GATEWAY_URL"].rstrip("/")
    resp = httpx.post(f"{base}/api/v1/device-pairings", json={"protocolVersion": 1}, timeout=10.0)
    assert resp.status_code in (200, 201)
    data = resp.json()["data"]
    assert data.get("code")
    assert data.get("pollSecret") or data.get("poll_secret")
