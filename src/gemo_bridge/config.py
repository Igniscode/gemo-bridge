"""Bridge local configuration (see docs/PROTOCOL.md).

Only user-approved local entries: stdio (executable + argv + cwd + env
allowlist) or loopback HTTP URL. Cloud-supplied commands are structurally
impossible — the config lives on the local machine and is validated here.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .constants import MOUNT_KEY_PATTERN
from .rclone import RcloneError, split_remote_spec


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class StdioServer:
    server_key: str
    executable: str
    argv: tuple[str, ...]
    cwd: str | None = None
    env_allowlist: tuple[str, ...] = ()


@dataclass(frozen=True)
class HttpServer:
    server_key: str
    url: str  # loopback only


@dataclass(frozen=True)
class StorageMountConfig:
    mount_key: str
    remote: str  # user-approved rclone root, e.g. gdrive:assets


@dataclass(frozen=True)
class RcloneSettings:
    binary: str = "rclone"
    config_path: str | None = None
    timeout_seconds: float = 60.0
    preview_max_bytes: int = 8_388_608
    max_copy_bytes: int = 52_428_800


@dataclass
class BridgeConfig:
    stdio_servers: dict[str, StdioServer] = field(default_factory=dict)
    http_servers: dict[str, HttpServer] = field(default_factory=dict)
    approved_tools: dict[str, list[str]] = field(default_factory=dict)  # server_key → tool names
    storage: dict[str, StorageMountConfig] = field(default_factory=dict)
    rclone: RcloneSettings = field(default_factory=RcloneSettings)

    def server_keys(self) -> list[str]:
        return [*self.stdio_servers, *self.http_servers]


_MOUNT_KEY_RE = re.compile(MOUNT_KEY_PATTERN)


def _validate_loopback(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "http":
        raise ConfigError("loopback HTTP 서버는 http:// 만 허용됩니다")
    host = parsed.hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError("loopback HTTP 서버는 127.0.0.1/localhost만 허용됩니다")


def parse_config(raw: dict[str, Any]) -> BridgeConfig:
    config = BridgeConfig()

    raw_rclone = raw.get("rclone") or {}
    if not isinstance(raw_rclone, dict):
        raise ConfigError("rclone 설정은 객체여야 합니다")
    binary = raw_rclone.get("binary", "rclone")
    config_path = raw_rclone.get("configPath", raw_rclone.get("config_path"))
    timeout = raw_rclone.get("timeoutSeconds", raw_rclone.get("timeout_seconds", 60))
    preview_max = raw_rclone.get("previewMaxBytes", raw_rclone.get("preview_max_bytes", 8_388_608))
    max_copy = raw_rclone.get("maxCopyBytes", raw_rclone.get("max_copy_bytes", 52_428_800))
    if not isinstance(binary, str) or not binary:
        raise ConfigError("rclone.binary는 문자열이어야 합니다")
    if config_path is not None and not isinstance(config_path, str):
        raise ConfigError("rclone.configPath는 문자열이어야 합니다")
    if timeout is None:
        raise ConfigError("rclone.timeoutSeconds는 숫자여야 합니다")
    try:
        timeout_seconds = float(timeout)
    except (TypeError, ValueError) as exc:
        raise ConfigError("rclone.timeoutSeconds는 숫자여야 합니다") from exc
    if timeout_seconds <= 0:
        raise ConfigError("rclone.timeoutSeconds는 0보다 커야 합니다")
    if isinstance(preview_max, bool) or not isinstance(preview_max, int) or not 1 <= preview_max <= 52_428_800:
        raise ConfigError("rclone.previewMaxBytes는 1..52428800 사이의 정수여야 합니다")
    if isinstance(max_copy, bool) or not isinstance(max_copy, int) or not 1 <= max_copy <= 52_428_800:
        raise ConfigError("rclone.maxCopyBytes는 1..52428800 사이의 정수여야 합니다")
    config.rclone = RcloneSettings(
        binary=binary,
        config_path=config_path,
        timeout_seconds=timeout_seconds,
        preview_max_bytes=preview_max,
        max_copy_bytes=max_copy,
    )

    storage_entries = raw.get("storage") or []
    if not isinstance(storage_entries, list):
        raise ConfigError("storage는 배열이어야 합니다")
    for entry in storage_entries:
        if not isinstance(entry, dict):
            raise ConfigError("storage 항목은 객체여야 합니다")
        key = entry.get("mountKey") or entry.get("mount_key")
        remote = entry.get("remote")
        if not isinstance(key, str) or not _MOUNT_KEY_RE.match(key):
            raise ConfigError("storage mountKey가 유효하지 않습니다")
        if key in config.storage:
            raise ConfigError(f"중복 storage mountKey: {key}")
        if not isinstance(remote, str) or not remote:
            raise ConfigError(f"storage '{key}' remote가 필요합니다")
        try:
            split_remote_spec(remote)
        except RcloneError as exc:
            raise ConfigError(f"storage '{key}' remote가 유효하지 않습니다: {exc}") from exc
        config.storage[key] = StorageMountConfig(mount_key=key, remote=remote)

    for entry in raw.get("servers", []):
        key = entry.get("server_key") or entry.get("serverKey")
        if not key or not isinstance(key, str):
            raise ConfigError("server_key가 필요합니다")
        if key in config.stdio_servers or key in config.http_servers:
            raise ConfigError(f"중복 server_key: {key}")
        if "executable" in entry:
            executable = entry["executable"]
            if not isinstance(executable, str) or not executable:
                raise ConfigError("executable은 문자열이어야 합니다")
            argv = entry.get("argv") or []
            if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
                raise ConfigError("argv는 문자열 배열이어야 합니다")
            env_allow = entry.get("envAllowlist") or entry.get("env_allowlist") or []
            if not isinstance(env_allow, list) or not all(isinstance(a, str) for a in env_allow):
                raise ConfigError("envAllowlist는 문자열 배열이어야 합니다")
            config.stdio_servers[key] = StdioServer(
                server_key=key,
                executable=executable,
                argv=tuple(argv),
                cwd=entry.get("cwd"),
                env_allowlist=tuple(env_allow),
            )
        elif "httpUrl" in entry or "http_url" in entry:
            url = entry.get("httpUrl") or entry.get("http_url")
            _validate_loopback(url)
            config.http_servers[key] = HttpServer(server_key=key, url=url)
        else:
            raise ConfigError(f"'{key}'에 executable 또는 httpUrl이 필요합니다")
        tools = entry.get("approvedTools") or entry.get("approved_tools") or []
        if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
            raise ConfigError("approvedTools는 문자열 배열이어야 합니다")
        config.approved_tools[key] = tools
    return config


def load_config(path: Path) -> BridgeConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"설정 파일을 읽을 수 없습니다: {exc}") from exc
    return parse_config(raw)
