"""Bridge-side rclone storage browsing.

The gateway can only name a locally configured mount key; it cannot inject an
arbitrary remote path or rclone flag. rclone runs on the user's PC and stays
read-only here (list only) until an explicit copy flow is added.
"""
import base64
import hashlib
import mimetypes
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gemo_bridge.config import BridgeConfig, StorageMountConfig

from .rclone import (
    RcloneAdapter,
    RcloneConfig,
    join_remote_path,
    normalize_remote_path,
    remote_name,
)


class StorageManager:
    def __init__(
        self,
        config: BridgeConfig,
        *,
        adapter_factory: Callable[[StorageMountConfig], RcloneAdapter] | None = None,
    ) -> None:
        self._config = config
        self._adapter_factory = adapter_factory

    def inventory(self) -> list[dict[str, Any]]:
        # Remote paths stay local; the gateway sees only mount keys.
        return [{"mount_key": key, "kind": "rclone"} for key in sorted(self._config.storage)]

    def _adapter(self, mount: StorageMountConfig) -> RcloneAdapter:
        if self._adapter_factory is not None:
            return self._adapter_factory(mount)
        settings = self._config.rclone
        return RcloneAdapter(
            RcloneConfig(
                binary=settings.binary,
                config_path=settings.config_path,
                timeout_seconds=settings.timeout_seconds,
                allowed_remotes=frozenset({remote_name(mount.remote)}),
            )
        )

    async def list_entries(
        self,
        mount_key: str,
        path: str = "",
        *,
        recursive: bool = False,
        max_depth: int | None = None,
    ) -> list[dict[str, Any]]:
        mount = self._config.storage.get(mount_key)
        if mount is None:
            raise PermissionError(f"unknown storage mount: {mount_key}")
        # Bound traversal so one request cannot enumerate an entire cloud drive.
        if max_depth is not None and not 1 <= max_depth <= 10:
            raise ValueError("max_depth must be between 1 and 10")
        if recursive and max_depth is None:
            max_depth = 3
        adapter = self._adapter(mount)
        entries = await adapter.list_entries(
            join_remote_path(mount.remote, path),
            recursive=recursive,
            files_only=False,
            max_depth=max_depth,
        )
        return [asdict(entry) for entry in entries]

    async def preview(self, mount_key: str, path: str) -> dict[str, Any]:
        """Download one image into a temporary directory and return its bytes.

        Nothing is persisted on the server; the temporary file is removed before
        this method returns.
        """
        mount = self._config.storage.get(mount_key)
        if mount is None:
            raise PermissionError(f"unknown storage mount: {mount_key}")
        if not path:
            raise ValueError("preview path is required")
        mime_type, _ = mimetypes.guess_type(path)
        if not mime_type or not mime_type.startswith("image/"):
            raise ValueError("preview supports image files only")
        adapter = self._adapter(mount)
        spec = join_remote_path(mount.remote, path)
        with tempfile.TemporaryDirectory(prefix="gemo-preview-") as temporary:
            root = Path(temporary)
            destination = root / "preview"
            await adapter.download(
                spec,
                destination,
                max_bytes=self._config.rclone.preview_max_bytes,
                allowed_root=root,
            )
            data = destination.read_bytes()
        return {
            "mimeType": mime_type,
            "dataBase64": base64.b64encode(data).decode("ascii"),
            "bytes": len(data),
        }

    async def download_to_mount(
        self,
        mount_key: str,
        path: str,
        local_root: Path,
        relative_path: str,
        *,
        max_bytes: int | None = None,
    ) -> dict[str, Any]:
        """Explicitly copy one remote file into an approved local folder."""
        mount = self._config.storage.get(mount_key)
        if mount is None:
            raise PermissionError(f"unknown storage mount: {mount_key}")
        if not path:
            raise ValueError("copy source path is required")
        relative = normalize_remote_path(relative_path)
        if not relative:
            raise ValueError("copy destination path is required")
        root = local_root.resolve()
        if not root.is_dir():
            raise PermissionError("local destination root is not available")
        limit = min(max_bytes if max_bytes is not None else self._config.rclone.max_copy_bytes,
                    self._config.rclone.max_copy_bytes)
        if limit <= 0:
            raise ValueError("max_bytes must be positive")
        destination = _unique_destination(root, relative)
        adapter = self._adapter(mount)
        await adapter.download(
            join_remote_path(mount.remote, path),
            destination,
            max_bytes=limit,
            allowed_root=root,
        )
        digest = hashlib.sha256()
        size = 0
        with destination.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
                size += len(chunk)
        return {
            "relativePath": destination.relative_to(root).as_posix(),
            "bytes": size,
            "sha256": digest.hexdigest(),
        }


def _unique_destination(root: Path, relative: str) -> Path:
    """Never overwrite: add ' (n)' before the suffix when the target exists."""
    target = root / relative
    if not target.exists():
        return target
    suffix = "".join(target.suffixes)
    stem = target.name[: -len(suffix)] if suffix else target.name
    for index in range(1, 1000):
        candidate = target.with_name(f"{stem} ({index}){suffix}")
        if not candidate.exists():
            return candidate
    raise ValueError("could not choose a non-conflicting destination name")
