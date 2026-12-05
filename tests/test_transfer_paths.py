"""Local path safety: traversal, ADS, UNC, overwrite, symlink."""
from pathlib import Path

import pytest

from gemo_bridge.transfer import TransferError, resolve_under, validate_relative_path, write_atomic


def test_validate_rejects_hostile_paths() -> None:
    for bad in (
        "../etc/passwd",
        "a/../../b",
        "C:/Windows/system32",
        "file:stream",  # ADS
        "\\\\server\\share\\x",  # UNC
        "/absolute/path",
        "a//b",
        "a\x00b",
        "",
        "x" * 2000,
    ):
        with pytest.raises(TransferError):
            validate_relative_path(bad)
    assert validate_relative_path("assets/hero.png") == "assets/hero.png"
    assert validate_relative_path("assets\\hero.png") == "assets/hero.png"


def test_resolve_under_root(tmp_path: Path) -> None:
    target = resolve_under(tmp_path, "a/b.png")
    assert str(target).startswith(str(tmp_path.resolve()))
    with pytest.raises(TransferError):
        resolve_under(tmp_path, "../outside.png")


def test_symlink_escape_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    try:
        (root / "link").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink 생성에 권한이 필요하다 (Windows)")  # resolve 포함 검사는 별도로 수행됨
    with pytest.raises(TransferError):
        resolve_under(root, "link/evil.png")


def test_write_atomic_no_overwrite_without_approval(tmp_path: Path) -> None:
    first = write_atomic(tmp_path, "x.png", b"data-1")
    assert first.read_bytes() == b"data-1"
    with pytest.raises(TransferError):
        write_atomic(tmp_path, "x.png", b"data-2")  # 덮어쓰기 거부
    second = write_atomic(tmp_path, "x.png", b"data-2", allow_overwrite=True)
    assert second.read_bytes() == b"data-2"
