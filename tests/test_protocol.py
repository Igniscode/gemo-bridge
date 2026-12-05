"""Standalone protocol constants contract tests."""

import re

from gemo_bridge.constants import (
    HEARTBEAT_INTERVAL_S,
    MOUNT_KEY_PATTERN,
    PROTOCOL_VERSION,
    SUPPORTED_VERSIONS,
)

_MOUNT_KEY_RE = re.compile(MOUNT_KEY_PATTERN)


def test_protocol_version_is_supported() -> None:
    assert PROTOCOL_VERSION == 1
    assert 1 in SUPPORTED_VERSIONS
    assert HEARTBEAT_INTERVAL_S == 20


def test_mount_key_pattern_accepts_expected_keys() -> None:
    for key in ("assets", "my-assets_1", "A.b-9", "a" * 80):
        assert _MOUNT_KEY_RE.match(key), key


def test_mount_key_pattern_rejects_unsafe_keys() -> None:
    for key in ("", "bad key", "../escape", "a/b", "a" * 81, "한글"):
        assert not _MOUNT_KEY_RE.match(key), key
