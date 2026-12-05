"""Restricted rclone adapter for GEMO's desktop resource manager.

Vendored and adapted from the GEMO rclone adapter and licensed under the MIT
license. This module is intentionally self-contained so the Bridge package has
no dependency on GEMO server packages.

The desktop owns the rclone binary and remote credentials. GEMO never exposes
rclone's RC API over the network; this adapter runs the CLI as a subprocess with
an argument list (no shell), validates remote/path inputs, and confines local
writes to an allowed root.

Supported operations are deliberately narrow: list, stat, explicit download and
explicit upload. There is deliberately no delete, mirror, or bulk-sync method.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_REMOTE_RE = re.compile(r"^(?::local|[A-Za-z0-9_.-]+)$")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class RcloneError(Exception):
    """Normalized rclone failure. Messages are bounded and contain no secrets."""

    def __init__(self, message: str, *, code: str = "RCLONE_FAILED", retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class RcloneConfig:
    binary: str
    config_path: str | None = None
    timeout_seconds: float = 60.0
    # Empty means "allow every remote"; production should list the approved remotes.
    allowed_remotes: frozenset[str] = frozenset()
    # Local writes (downloads) must stay under this root.
    allowed_local_root: Path | None = None


@dataclass(frozen=True)
class RemoteEntry:
    path: str
    name: str
    size: int
    mod_time: str | None = None
    is_dir: bool = False
    mime_type: str | None = None


Runner = Callable[[Sequence[str], float], Awaitable[str]]


def _split_spec(spec: str) -> tuple[str, str]:
    """Return (remote, path) for ``remote:path`` or ``:local:path``."""
    if not spec or "\x00" in spec or "\n" in spec or "\r" in spec:
        raise RcloneError("invalid rclone path", code="UNSAFE_PATH")
    if spec.startswith(":local:"):
        remote, path = ":local", spec[len(":local:") :]
    else:
        remote, sep, path = spec.partition(":")
        if not sep or not _REMOTE_RE.match(remote):
            raise RcloneError("rclone path must be remote:path", code="UNSAFE_PATH")
    segments = re.split(r"[\\/]+", path)
    if any(segment == ".." for segment in segments):
        raise RcloneError("path traversal is not allowed", code="UNSAFE_PATH")
    return remote, path


def split_remote_spec(spec: str) -> tuple[str, str]:
    """Public wrapper: return (remote, path) for a validated rclone spec."""
    return _split_spec(spec)


def remote_name(spec: str) -> str:
    return _split_spec(spec)[0]


def join_remote_path(root: str, relative: str) -> str:
    """Join a configured remote root with a client-supplied relative path."""
    remote, base = _split_spec(root)
    normalized = normalize_remote_path(relative)
    if normalized:
        base = f"{base.rstrip('/')}/{normalized}" if base else normalized
    return f"{remote}:{base}"


class RcloneAdapter:
    def __init__(self, config: RcloneConfig, *, runner: Runner | None = None) -> None:
        if not config.binary:
            raise RcloneError("rclone binary is not configured", code="CONFIG")
        self._config = config
        self._runner = runner or self._run_subprocess

    # --- process boundary ---------------------------------------------

    async def _run_subprocess(self, args: Sequence[str], timeout: float) -> str:
        command = [self._config.binary, *args]
        if self._config.config_path:
            command.extend(["--config", self._config.config_path])
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise RcloneError(f"rclone could not start: {exc.__class__.__name__}", code="RCLONE_MISSING") from exc
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except asyncio.TimeoutError as exc:  # noqa: UP041 - Python 3.10 keeps this distinct from TimeoutError
            process.kill()
            await process.wait()
            raise RcloneError("rclone timed out", code="TIMEOUT", retryable=True) from exc
        if process.returncode != 0:
            detail = stderr.decode("utf-8", "replace").strip().splitlines()
            message = detail[-1][:240] if detail else f"exit {process.returncode}"
            raise RcloneError(f"rclone failed: {message}", code="RCLONE_FAILED", retryable=False)
        return stdout.decode("utf-8", "replace")

    async def _run(self, args: Sequence[str], *, timeout: float | None = None) -> str:
        return await self._runner(args, self._config.timeout_seconds if timeout is None else timeout)

    # --- validation ----------------------------------------------------

    def _check_remote_allowed(self, remote: str) -> None:
        allowed = self._config.allowed_remotes
        if allowed and remote not in allowed:
            raise RcloneError(f"remote '{remote}' is not approved", code="REMOTE_NOT_ALLOWED")

    def _safe_destination(self, destination: Path, root: Path | None = None) -> Path:
        root = self._config.allowed_local_root if root is None else root
        if root is None:
            raise RcloneError("local destination root is not configured", code="CONFIG")
        resolved_root = root.resolve()
        resolved = destination.resolve()
        try:
            resolved.relative_to(resolved_root)
        except ValueError as exc:
            raise RcloneError("destination escapes the allowed root", code="UNSAFE_PATH") from exc
        if resolved == resolved_root:
            raise RcloneError("destination must name a file", code="UNSAFE_PATH")
        return resolved

    # --- read operations ----------------------------------------------

    async def version(self) -> str:
        return (await self._run(["version"])).splitlines()[0].strip()

    async def list_remotes(self) -> list[str]:
        output = await self._run(["listremotes"])
        return [line.strip() for line in output.splitlines() if line.strip()]

    async def list_entries(
        self,
        spec: str,
        *,
        recursive: bool = False,
        dirs_only: bool = False,
        files_only: bool = True,
        max_depth: int | None = None,
    ) -> list[RemoteEntry]:
        remote, path = _split_spec(spec)
        self._check_remote_allowed(remote)
        args: list[str] = ["lsjson", f"{remote}:{path}", "--no-mimetype"]
        if dirs_only:
            args.append("--dirs-only")
        elif files_only:
            args.append("--files-only")
        if recursive:
            args.append("--recursive")
        if max_depth is not None:
            if max_depth < 1:
                raise RcloneError("max_depth must be positive", code="INVALID_ARGUMENT")
            args.extend(["--max-depth", str(max_depth)])
        payload = json.loads(await self._run(args) or "[]")
        entries: list[RemoteEntry] = []
        for item in payload:
            entries.append(
                RemoteEntry(
                    path=str(item.get("Path", "")),
                    name=str(item.get("Name", "")),
                    size=int(item.get("Size", 0) or 0),
                    mod_time=item.get("ModTime"),
                    is_dir=bool(item.get("IsDir", False)),
                )
            )
        return entries

    async def stat(self, spec: str) -> RemoteEntry:
        remote, path = _split_spec(spec)
        self._check_remote_allowed(remote)
        item = json.loads(await self._run(["lsjson", f"{remote}:{path}", "--stat", "--no-mimetype"]))
        return RemoteEntry(
            path=str(item.get("Path", path)),
            name=str(item.get("Name", "")),
            size=int(item.get("Size", 0) or 0),
            mod_time=item.get("ModTime"),
            is_dir=bool(item.get("IsDir", False)),
        )

    # --- explicit transfers -------------------------------------------

    async def download(
        self,
        spec: str,
        destination: Path,
        *,
        max_bytes: int,
        allowed_root: Path | None = None,
    ) -> Path:
        """Download one file atomically, rejecting anything above max_bytes."""
        remote, path = _split_spec(spec)
        self._check_remote_allowed(remote)
        resolved = self._safe_destination(destination, allowed_root)
        if max_bytes <= 0:
            raise RcloneError("max_bytes must be positive", code="INVALID_ARGUMENT")
        entry = await self.stat(spec)
        if entry.is_dir:
            raise RcloneError("download source must be a file", code="INVALID_ARGUMENT")
        if entry.size > max_bytes:
            raise RcloneError("remote file exceeds the size limit", code="FILE_TOO_LARGE")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        temporary = resolved.with_name(f".{resolved.name}.part")
        temporary.unlink(missing_ok=True)
        try:
            await self._run(["copyto", f"{remote}:{path}", str(temporary), "--no-check-dest"])
            if not temporary.is_file():
                raise RcloneError("rclone reported success but produced no file", code="RCLONE_FAILED")
            if temporary.stat().st_size > max_bytes:
                raise RcloneError("downloaded file exceeds the size limit", code="FILE_TOO_LARGE")
            os.replace(temporary, resolved)
        finally:
            temporary.unlink(missing_ok=True)
        return resolved

    async def upload(self, source: Path, spec: str, *, allowed_root: Path | None = None) -> None:
        """Explicit upload of one local file. Never mirrors or deletes."""
        remote, path = _split_spec(spec)
        self._check_remote_allowed(remote)
        resolved = source.resolve()
        if allowed_root is not None:
            try:
                resolved.relative_to(allowed_root.resolve())
            except ValueError as exc:
                raise RcloneError("source escapes the allowed root", code="UNSAFE_PATH") from exc
        if not resolved.is_file():
            raise RcloneError("upload source must be a file", code="INVALID_ARGUMENT")
        await self._run(["copyto", str(resolved), f"{remote}:{path}", "--no-check-dest"])


def is_absolute_remote_path(spec: str) -> bool:
    """True for Windows drive paths (used only for local-backend tests)."""
    _, path = _split_spec(spec)
    return bool(_DRIVE_RE.match(path) or path.startswith(("/", "\\")))


def normalize_remote_path(path: str) -> str:
    """Normalize a POSIX-style remote path without allowing escapes."""
    if not path:
        return ""
    if "\x00" in path:
        raise RcloneError("invalid remote path", code="UNSAFE_PATH")
    normalized = str(PurePosixPath(path.replace("\\", "/")))
    if normalized.startswith("../") or normalized == "..":
        raise RcloneError("path traversal is not allowed", code="UNSAFE_PATH")
    return normalized.lstrip("/")
