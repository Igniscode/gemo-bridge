# Changelog

All notable changes to GEMO Bridge are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Pre-1.0 versions are alpha and may change in incompatible ways; the wire protocol
version is negotiated explicitly.

## [Unreleased]

### Planned

- Signed Windows installer and checksum-published release artifacts (0.2).
- Unified web/CLI pairing so a web-issued pairing can be completed or imported
  by the CLI (0.2).
- Cancellation and deadline propagation across the gateway, Bridge, and local
  MCP call (0.3).
- OS credential store for the device token (0.3).
- Stable protocol v1 compatibility policy and 1.0 release gates.

## [0.1.0] - 2026-12-06

Initial extraction of the Bridge from the GEMO monorepo into a standalone
repository. This is an alpha source distribution. No signed installer or
production support is included.

### Added

- **CLI**: `gemo-bridge pair` for the device pairing bootstrap/approval/poll
  flow, and `gemo-bridge run` for the outbound gateway connection. `status`
  prints the version, protocol, and whether the device file exists.
- **Protocol v1 client**: outbound WSS connection to `/bridge/v1`, bearer device
  token authentication, `hello`/`hello_ack` version negotiation, 20-second
  heartbeats, inventory advertisement, and reconnection with jittered
  exponential backoff capped at 30 seconds.
- **Local MCP runtime**: approved stdio servers launched without a shell with a
  fixed executable/argv/cwd/environment allowlist, approved loopback HTTP
  servers, tool discovery through the official MCP Python SDK, and a local
  tool grant enforced at invocation time.
- **Asset transfer**: one-time, scoped gateway grants fetched over authenticated
  HTTPS (or loopback HTTP in development), with gateway-host allowlisting,
  size/SHA-256 verification, traversal/ADS/UNC/symlink protection, atomic
  writes, and no overwrite of an existing local file.
- **Local rclone storage**: user-configured mount keys mapped to rclone remote
  roots; read-only directory listing, raster-image preview, and explicit copy
  into an approved local folder. Recursive depth, preview size, and copy size
  are bounded. No delete, mirror, sync, or upload operation is exposed.
- **System profile**: `system.info` returns CPU cores/model, nominal RAM, GPU
  model, VRAM when `nvidia-smi` reports it, free storage, and heuristic CPU/GPU
  tiers. Hostnames, usernames, serial numbers, and paths are excluded.
- **Windows packaging inputs**: PyInstaller onedir build, Inno Setup script,
  PowerShell build script, and release metadata/secret checks. The produced
  executable and installer are unsigned development artifacts, not public
  releases.
- **Public documentation and examples**: architecture, protocol, installation,
  compatibility, roadmap, security, contribution, and example local configs.

### Security

- Outbound-only connection; no inbound listening port.
- Production transport is WSS over TLS with certificate verification.
- No protocol message can supply an executable, argv, working directory,
  environment variable, rclone flag, or remote URL outside the gateway-host
  allowlist.
- Loopback MCP HTTP is restricted to `127.0.0.1`, `localhost`, and `::1`.
- Device token file is written with mode `0600` where honored. On Windows this
  is not an ACL guarantee; an OS credential store is deferred to 0.3.
- Gateway-side pending calls fail with `BRIDGE_OFFLINE`/`OUTCOME_UNKNOWN` after
  disconnect; side-effecting calls are never automatically replayed.
- No telemetry is enabled by default.

### Known gaps

- Web-issued pairing and CLI-issued pairing are still separate flows. A
  web-issued code cannot yet be imported directly by the CLI; unified pairing
  token import is planned for 0.2.
- `status` is basic: it reports version/protocol and device-file presence only,
  not live connection, grant, or storage state.
- There is no deadline or cancellation propagation from the gateway through the
  Bridge to a running local MCP call. `tool.cancel` handling is best effort and
  does not stop arbitrary in-flight tool work. Planned for 0.3.
- There is no signed installer, no auto-update, and no Windows service or
  auto-start integration. The repository contains unsigned 0.1.0 packaging
  inputs; the signed public installer is planned for 0.2.
- Live GEMO gateway, cloud rclone providers, real MCP game-engine servers, and
  the Windows installer flow are **NOT_RUN** for this release. See
  [docs/ROADMAP.md](docs/ROADMAP.md).
- The alpha has no production support commitment.
