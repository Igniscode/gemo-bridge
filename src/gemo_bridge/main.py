"""GEMO Bridge CLI (Windows) — 기기 페어링과 게이트웨이 WSS 재접속 루프."""
import asyncio
import contextlib
import json
import os
import random
import time
from pathlib import Path
from typing import Annotated

import httpx
import typer

from gemo_bridge import __version__
from gemo_bridge.config import BridgeConfig, ConfigError, load_config
from gemo_bridge.connection import BridgeConnection
from gemo_bridge.constants import PROTOCOL_VERSION
from gemo_bridge.runtime import LocalMcpManager
from gemo_bridge.storage import StorageManager

app = typer.Typer(add_completion=False, no_args_is_help=True)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"gemo-bridge {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="버전을 출력하고 종료한다."),
    ] = False,
) -> None:
    """GEMO Bridge CLI (Windows)."""


BACKOFF_BASE_S = 1.0
BACKOFF_MAX_S = 30.0
BACKOFF_JITTER = 0.2  # ±20%
POLL_INTERVAL_S = 3.0
PAIR_TIMEOUT_S = 300.0  # 5분
DEFAULT_DEVICE_FILE = ".gemo-device.json"


def compute_backoff(attempt: int) -> float:
    """Exponential backoff (1s → 30s) with ±20% jitter, clamped to [1, 30]."""
    exp = min(max(attempt, 0), 16)  # 2^16이면 이미 상한 → 큰 attempt의 int 곱 폭발 방지
    base = min(BACKOFF_BASE_S * (2**exp), BACKOFF_MAX_S)
    delay = base * (1.0 + random.uniform(-BACKOFF_JITTER, BACKOFF_JITTER))
    return max(BACKOFF_BASE_S, min(delay, BACKOFF_MAX_S))


def _api_base(server: str) -> str:
    base = server.rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise typer.BadParameter("server must be an http(s) URL")
    return base


def _ws_url(server: str) -> str:
    base = server.rstrip("/")
    if base.startswith("https://"):
        base = "wss://" + base.removeprefix("https://")
    elif base.startswith("http://"):
        base = "ws://" + base.removeprefix("http://")
    elif not base.startswith(("ws://", "wss://")):
        raise typer.BadParameter("server must be an http(s) or ws(s) URL")
    if not base.endswith("/bridge/v1"):
        base += "/bridge/v1"
    return base


def _save_device(path: Path, device_id: str, device_token: str) -> None:
    """토큰 파일을 0600 권한으로 저장한다 (Windows에서는 chmod가 최선)."""
    payload = json.dumps({"device_id": device_id, "device_token": device_token}, ensure_ascii=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload)
    with contextlib.suppress(OSError):
        os.chmod(str(path), 0o600)


def _parse_mounts(raw: str | None) -> dict[str, str] | None:
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise typer.BadParameter(f"invalid --mounts JSON: {exc}") from exc
    if not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
        raise typer.BadParameter('--mounts must be an object like {"mountId": "/local/dir"}')
    return parsed


@app.command()
def status(
    device: Annotated[Path, typer.Option("--device", help="기기 토큰 파일 경로")] = Path(DEFAULT_DEVICE_FILE),
) -> None:
    """Bridge 버전과 기본 기기 파일 존재 여부를 출력한다 (토큰 내용은 출력하지 않는다)."""
    state = "found" if device.is_file() else "not found"
    typer.echo(f"gemo-bridge {__version__} (protocol v{PROTOCOL_VERSION})")
    typer.echo(f"device file: {device} ({state})")


@app.command()
def pair(
    server: Annotated[str, typer.Option("--server", help="Gateway base URL")],
    out: Annotated[Path, typer.Option("--out", help="기기 토큰 저장 경로")] = Path(DEFAULT_DEVICE_FILE),
) -> None:
    """게이트웨이와 기기를 페어링하고 토큰 파일을 저장한다."""
    base = _api_base(server)
    try:
        resp = httpx.post(f"{base}/api/v1/device-pairings", json={"protocolVersion": PROTOCOL_VERSION}, timeout=15.0)
    except httpx.HTTPError as exc:
        typer.echo(f"pairing bootstrap failed: {exc}", err=True)
        raise typer.Exit(1) from exc
    if resp.status_code not in (200, 201):
        typer.echo(f"pairing bootstrap failed: HTTP {resp.status_code}", err=True)
        raise typer.Exit(1)
    try:
        data = resp.json()["data"]
        code = data["code"]
        poll_secret = data.get("pollSecret") or data.get("poll_secret")
    except (ValueError, KeyError, TypeError) as exc:
        typer.echo(f"unexpected pairing response: {exc}", err=True)
        raise typer.Exit(1) from exc
    if not poll_secret:
        typer.echo("pairing response missing poll secret", err=True)
        raise typer.Exit(1)

    typer.echo(f"code: {code}")
    typer.echo(f"waiting for approval (up to {int(PAIR_TIMEOUT_S)}s)...")

    deadline = time.monotonic() + PAIR_TIMEOUT_S
    poll_url = f"{base}/api/v1/device-pairings/poll"
    while time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL_S)
        try:
            poll = httpx.post(poll_url, json={"pollSecret": poll_secret}, timeout=15.0)
        except httpx.HTTPError as exc:
            typer.echo(f"poll failed: {exc}; retrying", err=True)
            continue
        if poll.status_code != 200:
            typer.echo(f"poll failed: HTTP {poll.status_code}", err=True)
            raise typer.Exit(1)
        try:
            pdata = poll.json().get("data") or {}
        except ValueError as exc:
            typer.echo(f"poll returned invalid JSON: {exc}", err=True)
            raise typer.Exit(1) from exc
        status_value = pdata.get("status")
        if status_value == "approved":
            device_id = pdata.get("deviceId") or pdata.get("device_id") or ""
            device_token = pdata.get("deviceToken") or pdata.get("device_token")
            if not device_token:
                typer.echo("approved but device token missing", err=True)
                raise typer.Exit(1)
            _save_device(out, str(device_id), device_token)
            # 토큰은 저장 확인 시에도 절대 출력하지 않는다 (경로만 출력)
            typer.echo(f"paired device {device_id}; token saved to {out.resolve()}")
            return
        if status_value != "pending":
            typer.echo(f"unexpected pairing status: {status_value}", err=True)
            raise typer.Exit(1)
    typer.echo("pairing timed out after 5 minutes", err=True)
    raise typer.Exit(1)


async def _bridge_main(ws_url: str, device_token: str, cfg: BridgeConfig, mount_map: dict[str, str] | None) -> None:
    manager = LocalMcpManager(cfg)
    storage = StorageManager(cfg)
    try:
        await manager.start()
        attempt = 0
        while True:
            typer.echo(f"[bridge] connecting to {ws_url} ...")
            connection = BridgeConnection(ws_url, device_token, manager, mounts=mount_map, storage=storage)
            try:
                await connection.run()
                reason = "connection closed"
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — 재접속 루프가 모든 오류를 흡수한다
                reason = f"{type(exc).__name__}: {exc}"
            delay = compute_backoff(attempt)
            attempt += 1
            typer.echo(f"[bridge] {reason}; reconnect in {delay:.1f}s")
            await asyncio.sleep(delay)
    finally:
        await manager.shutdown()


@app.command()
def run(
    server: Annotated[str, typer.Option("--server", help="Gateway base URL")],
    config: Annotated[Path, typer.Option("--config", help="로컬 MCP 설정 JSON 경로")],
    device: Annotated[Path, typer.Option("--device", help="기기 토큰 파일 경로")],
    mounts: Annotated[
        str | None, typer.Option("--mounts", help='마운트 JSON: {"mountId": "/local/dir"}')
    ] = None,
) -> None:
    """로컬 MCP 서버를 시작하고 게이트웨이에 재접속하며 연결을 유지한다."""
    ws_url = _ws_url(server)
    mount_map = _parse_mounts(mounts)
    try:
        cfg = load_config(config)
    except ConfigError as exc:
        typer.echo(f"config error: {exc}", err=True)
        raise typer.Exit(1) from exc
    try:
        token_data = json.loads(device.read_text(encoding="utf-8"))
        device_token = token_data["device_token"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        typer.echo(f"device token file error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if not isinstance(device_token, str) or not device_token:
        typer.echo("device token file has no device_token", err=True)
        raise typer.Exit(1)

    try:
        asyncio.run(_bridge_main(ws_url, device_token, cfg, mount_map))
    except KeyboardInterrupt:
        typer.echo("[bridge] stopped")
    except Exception as exc:  # CLI 최상위 오류 메시지
        typer.echo(f"[bridge] failed: {exc}", err=True)
        raise typer.Exit(1) from exc


def main() -> None:
    app()


if __name__ == "__main__":
    main()
