"""Wire-protocol constants for the standalone GEMO Bridge package."""

PROTOCOL_VERSION = 1
SUPPORTED_VERSIONS = (1,)
MOUNT_KEY_PATTERN = r"^[A-Za-z0-9_.-]{1,80}$"
HEARTBEAT_INTERVAL_S = 20
