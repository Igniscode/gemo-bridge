"""Bridge rclone storage config and manager contract tests."""

import base64
import hashlib
from pathlib import Path
from typing import Any

import pytest

from gemo_bridge.config import ConfigError, parse_config
from gemo_bridge.rclone import RcloneError, RemoteEntry
from gemo_bridge.storage import StorageManager


def _config():
    return parse_config(
        {
            "rclone": {"binary": "rclone-test", "timeoutSeconds": 12},
            "storage": [{"mountKey": "assets", "remote": "gdrive:assets"}],
        }
    )


def test_parse_storage_and_rclone_settings() -> None:
    config = _config()
    assert config.storage["assets"].remote == "gdrive:assets"
    assert config.rclone.binary == "rclone-test"
    assert config.rclone.timeout_seconds == 12
    assert config.rclone.preview_max_bytes == 8_388_608


@pytest.mark.parametrize(
    "raw",
    [
        {"storage": [{"mountKey": "a", "remote": "gdrive:a"}, {"mountKey": "a", "remote": "gdrive:b"}]},
        {"storage": [{"mountKey": "bad key", "remote": "gdrive:a"}]},
        {"storage": [{"mountKey": "a", "remote": "gdrive:../etc"}]},
        {"storage": [{"mountKey": "a", "remote": ""}]},
        {"rclone": {"timeoutSeconds": 0}},
        {"rclone": {"previewMaxBytes": 0}},
        {"rclone": {"previewMaxBytes": "large"}},
        {"rclone": {"binary": ""}},
    ],
)
def test_invalid_storage_config_rejected(raw: dict[str, Any]) -> None:
    with pytest.raises(ConfigError):
        parse_config(raw)


class FakeAdapter:
    def __init__(self, calls: list[dict[str, Any]]) -> None:
        self.calls = calls

    async def list_entries(
        self,
        spec: str,
        *,
        recursive: bool = False,
        dirs_only: bool = False,
        files_only: bool = True,
        max_depth: int | None = None,
    ) -> list[RemoteEntry]:
        self.calls.append({"spec": spec, "recursive": recursive, "max_depth": max_depth})
        return [RemoteEntry(path="box.glb", name="box.glb", size=12, mod_time="2026-12-04T00:00:00Z")]


@pytest.mark.asyncio
async def test_storage_manager_joins_root_and_bounds_depth() -> None:
    calls: list[dict[str, Any]] = []
    manager = StorageManager(_config(), adapter_factory=lambda mount: FakeAdapter(calls))

    entries = await manager.list_entries("assets", "models", recursive=True, max_depth=2)
    assert entries[0]["name"] == "box.glb"
    assert entries[0]["size"] == 12
    assert calls[0] == {"spec": "gdrive:assets/models", "recursive": True, "max_depth": 2}

    await manager.list_entries("assets", recursive=True)
    assert calls[1]["max_depth"] == 3  # recursive without maxDepth is bounded

    assert manager.inventory() == [{"mount_key": "assets", "kind": "rclone"}]


@pytest.mark.asyncio
async def test_storage_manager_rejects_unknown_mount_and_bad_depth() -> None:
    manager = StorageManager(_config(), adapter_factory=lambda mount: FakeAdapter([]))
    with pytest.raises(PermissionError):
        await manager.list_entries("unknown")
    with pytest.raises(ValueError):
        await manager.list_entries("assets", max_depth=11)


class PreviewAdapter(FakeAdapter):
    async def download(
        self,
        spec: str,
        destination,
        *,
        max_bytes: int,
        allowed_root=None,
    ):
        self.calls.append({"download": spec, "max_bytes": max_bytes, "root": str(allowed_root)})
        destination.write_bytes(b"PNGDATA")
        return destination


@pytest.mark.asyncio
async def test_storage_manager_previews_images_and_rejects_other_types() -> None:
    calls: list[dict[str, Any]] = []
    manager = StorageManager(_config(), adapter_factory=lambda mount: PreviewAdapter(calls))

    preview = await manager.preview("assets", "images/a.png")
    assert preview["mimeType"] == "image/png"
    assert base64.b64decode(preview["dataBase64"]) == b"PNGDATA"
    assert preview["bytes"] == 7
    assert calls[0]["download"] == "gdrive:assets/images/a.png"
    assert calls[0]["max_bytes"] == 8_388_608

    with pytest.raises(ValueError):
        await manager.preview("assets", "models/a.glb")
    with pytest.raises(PermissionError):
        await manager.preview("unknown", "a.png")


class CopyAdapter(PreviewAdapter):
    async def download(
        self,
        spec: str,
        destination,
        *,
        max_bytes: int,
        allowed_root=None,
    ):
        self.calls.append({"download": spec, "max_bytes": max_bytes, "root": str(allowed_root)})
        destination.write_bytes(b"COPYDATA")
        return destination


@pytest.mark.asyncio
async def test_storage_manager_copies_without_overwriting(tmp_path: Path) -> None:
    local_root = tmp_path / "local"
    local_root.mkdir()
    calls: list[dict[str, Any]] = []
    manager = StorageManager(_config(), adapter_factory=lambda mount: CopyAdapter(calls))

    copied = await manager.download_to_mount("assets", "models/a.glb", local_root, "a.glb")
    assert copied["relativePath"] == "a.glb"
    assert copied["bytes"] == 8
    assert copied["sha256"] == hashlib.sha256(b"COPYDATA").hexdigest()
    assert (local_root / "a.glb").read_bytes() == b"COPYDATA"
    assert calls[0]["download"] == "gdrive:assets/models/a.glb"

    second = await manager.download_to_mount("assets", "models/a.glb", local_root, "a.glb")
    assert second["relativePath"] == "a (1).glb"
    assert (local_root / "a (1).glb").exists()

    with pytest.raises(RcloneError):
        await manager.download_to_mount("assets", "a.glb", local_root, "../escape")
    with pytest.raises(PermissionError):
        await manager.download_to_mount("unknown", "a.glb", local_root, "a.glb")
