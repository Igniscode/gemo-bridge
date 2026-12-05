"""Safe local file transfer (see docs/PROTOCOL.md and SECURITY.md).

canonical root + relative path only. Rejects traversal, absolute/UNC/drive
paths, ADS, null bytes, symlink/junction escapes. temp file + atomic
rename; no overwrite without local approval.
"""
import os
import tempfile
from pathlib import Path


class TransferError(Exception):
    pass


def validate_relative_path(relative_path: str) -> str:
    if not relative_path or len(relative_path) > 1024:
        raise TransferError("경로 길이가 유효하지 않습니다")
    if "\x00" in relative_path:
        raise TransferError("null 바이트 거부")
    if ":" in relative_path:
        raise TransferError("ADS/드라이브 문자 거부")  # Windows ADS (file:stream) 및 C:\...
    if relative_path.startswith(("\\", "/")) or "\\\\" in relative_path or "//" in relative_path:
        raise TransferError("절대/UNC 경로 거부")
    parts = relative_path.replace("\\", "/").split("/")
    if any(p in ("..", "") for p in parts):
        raise TransferError("상위 경로(..) 거부")
    return "/".join(parts)


def resolve_under(root: Path, relative_path: str) -> Path:
    """root 하위에만 허용. symlink/junction으로의 탈출도 거부."""
    rel = validate_relative_path(relative_path)
    target = (root / rel).resolve()
    root_resolved = root.resolve()
    if not str(target).startswith(str(root_resolved) + os.sep) and target != root_resolved:
        raise TransferError("root 밖 경로 거부")
    # 조상 경로에 symlink가 있으면 거부 (junction은 resolve() 포함 검사로 커버)
    current = root_resolved
    for part in rel.split("/")[:-1]:
        current = current / part
        if current.is_symlink():
            raise TransferError("symlink/junction 경유 거부")
    return target


def write_atomic(root: Path, relative_path: str, data: bytes, *, allow_overwrite: bool = False) -> Path:
    target = resolve_under(root, relative_path)
    if target.exists() and not allow_overwrite:
        raise TransferError("기존 파일 덮어쓰기는 로컬 승인이 필요합니다")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=".gemo-tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, target)  # atomic rename
    except Exception:
        with __import__("contextlib").suppress(OSError):
            os.unlink(tmp)
        raise
    return target
