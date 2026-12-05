# Architecture

This document describes the 0.1.0 architecture of GEMO Bridge. It is an alpha
implementation; where behavior is incomplete or partial, that is stated
explicitly.

## Purpose and non-goals

GEMO Bridge is a local capability agent that lets a GEMO-compatible gateway use
a user's PC in a narrow, locally approved way:

- run approved local MCP servers;
- receive approved asset files;
- browse and copy from approved local rclone mounts;
- read capacity numbers for the PC.

It is not:

- an inbound server, reverse proxy, or remote shell;
- an MCP gateway or a replacement for the GEMO gateway;
- a game engine, game editor, or game-making agent;
- a sandbox for untrusted MCP servers;
- a general local file browser;
- a telemetry or auto-update agent.

## Component overview

```
+----------------------------- user's PC ------------------------------+
|                                                                      |
|  gemo-bridge CLI (one foreground process)                            |
|    |                                                                 |
|    +-- Pairing client (HTTPS, short-lived command)                   |
|    |                                                                 |
|    +-- BridgeConnection (outbound WSS client)                        |
|    |     hello / heartbeat / inventory / request dispatch            |
|    |                                                                 |
|    +-- LocalMcpManager                                               |
|    |     +-- approved stdio MCP child (one or more)                  |
|    |     +-- approved loopback HTTP MCP server (one or more)         |
|    |                                                                 |
|    +-- StorageManager -> rclone subprocess (transient, read-only)    |
|    |                                                                 |
|    +-- Transfer writer -> approved local mount root                  |
|                                                                      |
+------------------------------|---------------------------------------+
                               | outbound WSS (TLS in production)
                               v
                    GEMO-compatible gateway
```

The local configuration file is the root of trust for process execution and
local paths. The gateway is trusted for its own authorization decisions and for
the content it serves, but it is **not** trusted to name a local executable,
argv, working directory, environment variable, rclone binary, or arbitrary
local path.

## Process and connection lifecycle

### Startup

1. The user starts `gemo-bridge run` with `--server`, `--config`, `--device`,
   and optionally `--mounts`.
2. The CLI validates the server URL, parses the mount map, loads and validates
   the local config, and reads the device token from the device file.
3. `LocalMcpManager.start()` starts every approved stdio server (shell-free,
   explicit argv, optional cwd, environment allowlist) and connects to every
   approved loopback HTTP server. Each server is initialized and its tool list
   is fetched.
4. If any approved local server fails to start, startup fails and the process
   exits. The Bridge does not silently skip a broken approved server.
5. The Bridge enters the reconnect loop and dials the gateway. It does not open
   a listening socket at any point.

### Connection

1. The WebSocket URL is derived from `--server`: `https://` becomes `wss://`,
   `http://` becomes `ws://`, and `/bridge/v1` is appended unless already
   present. Only loopback development should use the plain-text path.
2. The device token is sent in the `Authorization: Bearer ...` header. It is
   never placed in the URL or protocol payload.
3. The Bridge sends `hello` with `supportedVersions: [1]` and waits up to 15
   seconds for `hello_ack`.
4. The gateway selects protocol version 1 and binds the socket to the device
   identity. A non-1 selection or a malformed ack fails the connection.
5. The Bridge sends `inventory` with the approved tools and storage mount keys.
6. A heartbeat task sends `heartbeat` every 20 seconds. The gateway acknowledges
   with `heartbeat_ack`. The GEMO gateway marks the device offline after 60
   seconds without traffic; the connection may remain open while it does so.
7. The receive loop dispatches `tool.invoke`, `asset.fetch`, `storage.*`, and
   `system.info` requests concurrently. `heartbeat_ack` is ignored. Gateway
   `event.log` messages are ignored to avoid diagnostic loops. Unknown message
   types receive an `event.log` with `UNSUPPORTED_TYPE`.

### Disconnect and reconnect

- A connection error, close, or failed handshake is caught by the outer
  reconnect loop. The loop waits with exponential backoff from 1 second to 30
  seconds and applies +/-20% jitter, clamped to 1-30 seconds.
- `inventory` is re-sent after every successful handshake. The local MCP
  servers are not restarted for a gateway reconnect; their tool lists are
  reused.
- Gateway-side pending calls are failed with `BRIDGE_OFFLINE`; a call that may
  have crossed a side-effect boundary is reported as `OUTCOME_UNKNOWN`. The
  Bridge never automatically replays `tool.invoke`, `asset.fetch`, or
  `storage.download`.
- The gateway is responsible for deciding whether a read-only request is safe
  to retry with a new request ID. A one-time asset grant must not be reused.
- Ctrl+C stops the process. The finally block shuts down approved MCP children
  and clears the active connections. There is no service, tray agent, or
  auto-start behavior in 0.1.0.

## Pairing

Pairing is a separate short-lived command, not part of the long-running run
loop.

1. `pair` posts `{"protocolVersion": 1}` to
   `POST <server>/api/v1/device-pairings`.
2. The gateway returns a short code, a poll secret, and an expiry. The GEMO
   gateway rate-limits this public bootstrap endpoint and uses a five-minute
   pairing lifetime.
3. The CLI prints only the code and asks the user to approve the device in the
   web UI (or the compatible gateway's approval flow). The poll secret stays in
   process memory for polling and is never printed. The user submits the code, a
   device label, and project grants in that authenticated flow.
4. While waiting, the CLI polls `POST /api/v1/device-pairings/poll` every three
   seconds, up to five minutes, using the in-memory poll secret.
5. On approval, the gateway returns the device ID and a one-time device token.
   The CLI writes `{"device_id": ..., "device_token": ...}` to `--out` with a
   best-effort `0600` mode and never prints the poll secret or the token.
6. The token file is a bearer credential. See [SECURITY.md](../SECURITY.md) for
   the Windows ACL caveat and storage recommendations.

The web-issued and CLI-issued pairing flows are still separate in 0.1.0. The
unified import flow is planned for 0.2.

## Local MCP runtime

### stdio servers

- Only servers listed in the local config are started.
- The executable and argv are fixed by the local config; neither is supplied by
  the gateway.
- The official MCP Python SDK starts the child without a shell. The child
  receives the configured argv and working directory.
- The configured environment allowlist selects variables from the parent
  environment. Set it explicitly. In the current SDK path, an empty allowlist
  falls back to inheriting the parent environment; do not rely on an empty list
  as isolation.
- The Bridge lists tools after initialization and caches the result for the
  process lifetime. Restart the Bridge after adding tools or changing a server.
- A child that dies after startup is not automatically restarted. Calls routed
  to it fail as `TOOL_FAILURE`.

### Loopback HTTP servers

- Only `http://` URLs with hostname `127.0.0.1`, `localhost`, or `::1` are
  accepted.
- The official MCP SDK's Streamable HTTP client is used to initialize a session
  and list tools.
- The Bridge does not start or install the HTTP server; the user does.
- The endpoint is a local trust decision. A local service can be malicious or
  misconfigured just like a stdio executable.

### Tool grant

The local config contains `approvedTools` for each server. The inventory sent to
the gateway includes only tools that are both offered by the server and present
in that list. At invocation time the Bridge checks again:

1. the server key is currently connected;
2. the tool name is in the local approved list;
3. the server still offers that tool.

Failure is a `PERMISSION` tool result. Gateway-side permissions are separate;
the local grant cannot be expanded by the gateway. Tool results are treated as
untrusted data. The 0.1 bridge forwards a short text summary of the first MCP
content block, not arbitrary local files or full structured content.

### Process privilege

Approved MCP servers and rclone run with the user's privileges. The Bridge is a
capability reducer, not a sandbox. A malicious approved server can read or write
anything the user can. Review before approving.

## Local grants and configuration

The local config is a JSON document with these sections:

- `rclone`: binary, optional config path, timeout, preview cap, and copy cap.
- `storage`: an array of `mountKey` to rclone remote-root mappings.
- `servers`: stdio entries with `executable`, `argv`, optional `cwd`,
  `envAllowlist`, and `approvedTools`, or loopback entries with `httpUrl` and
  `approvedTools`.

The `--mounts` command-line argument is a separate map from a gateway mount ID
to an existing local directory. It authorizes asset writes and storage copies
for this run. A mount ID that is not in this map is denied.

The gateway cannot write this configuration, add a server, add a tool, change a
path, or add an rclone remote. All of those require a local user edit and a
restart. The local grant is intentionally independent of gateway project
permissions.

## Asset transfer

Asset transfer is out-of-band: JSON protocol messages never carry file bytes.

1. The gateway issues a short-lived, single-purpose transfer grant scoped to the
   device, project, asset, and intended destination.
2. The gateway sends `asset.fetch` with a mount ID, relative path, expected
   size, SHA-256, and a URL. The current GEMO gateway uses camelCase fields such
   as `mountId`, `relativePath`, and `grant`.
3. The Bridge resolves the mount ID from the local `--mounts` map. Unknown IDs
   are denied.
4. The URL is checked: `http://` is allowed only for loopback hosts, and
   `https://` is allowed only for the gateway host derived from `--server`.
   Certificate verification is the HTTP client's default.
5. The grant is sent as a bearer token for that one request. The Bridge does not
   persist or log it.
6. The response body is checked against the expected byte count and SHA-256
   when supplied.
7. The relative path is validated against traversal, absolute/UNC paths, Windows
   ADS (`:`), null bytes, empty segments, and symlink/junction escapes.
8. The file is written to a temporary file in the destination directory and
   atomically renamed into place. An existing file is not overwritten. The
   `asset.fetch` path has no cloud-controlled overwrite option.
9. The result reports the relative path, byte count, and digest.

The one-time property is enforced by the issuing gateway. The Bridge uses the
grant once and does not retry it after a disconnect; it cannot prove that a
gateway did not reuse a grant elsewhere.

## Local rclone storage

Remote storage is separate from asset transfer into a local mount.

- The user configures `storage` entries locally: a `mountKey` maps to an rclone
  remote root such as `gdrive:projects/my-game/assets`.
- rclone, its config file, and its OAuth credentials stay local. The gateway
  never receives a remote URL, credential, binary path, or arbitrary rclone
  flag.
- `storage.list` joins the gateway's relative path under the configured root,
  rejects traversal, and caps recursive depth. `maxDepth` is 1-10; recursive
  listing without a depth defaults to 3.
- `storage.preview` downloads one raster image into a temporary directory,
  returns base64 data, MIME type, and byte count, and deletes the temporary file
  before responding. The default cap is 8 MiB. Non-image files are rejected.
- `storage.download` copies one remote file into an approved local mount root.
  The gateway supplies `mountKey`, source path, `localMountId`, relative
  destination path, and an optional max size. The default cap is 50 MiB.
  Existing names receive a ` (1)` suffix rather than being overwritten.
- The exposed operations are list, preview, and copy only. There is no delete,
  mirror, sync, move, or upload operation in the Bridge protocol.
- rclone runs as a fixed subprocess argument list with no shell. Errors are
  normalized to bounded codes and messages; stderr is truncated and may include
  remote names, so logs still need care.

## System information privacy

`system.info` is read-only and is sent only when the gateway requests it.

Returned fields:

- `os`, `cpuCores`, `cpuTier`, `cpuModel`;
- `ramGb`;
- `gpuName`, `gpuTier`, `vramGb`;
- `storageFreeGb`;
- `source` and `warnings`.

Not returned: hostname, username, machine serial number, MAC address, installed
software list, filesystem paths, environment variables, or arbitrary command
output.

Collection is best effort: Windows uses CIM plus `nvidia-smi` when available;
macOS uses `sysctl`/`system_profiler`; Linux uses procfs, `lscpu`, `lspci`, and
`nvidia-smi`. Unknown values stay `null`. CPU and GPU tiers are name-based
planning heuristics, not benchmark results, and the result includes warnings to
that effect. VRAM is reported only when the NVIDIA CLI provides it; it is not
guessed from registry values.

## Security invariants

- No inbound listening port.
- No protocol field can name or change a local executable, argv, cwd,
  environment variable, rclone binary, rclone flag, or rclone config.
- No arbitrary local filesystem browse or write. Writes require a local mount
  root and a safe relative path.
- Device identity comes from the authenticated WebSocket, not a payload field.
- Local tool and mount grants are enforced locally.
- Side-effecting calls are not replayed automatically after a disconnect.
- Diagnostic output must not contain tokens, pairing secrets, authorization
  headers, asset grants, or file contents.

## Known limitations

- Deadlines and cancellation are not propagated end to end. The envelope may
  carry `deadline_at`, and `tool.cancel` may be received, but the 0.1 bridge
  does not stop an arbitrary running MCP call on cancellation. A local tool can
  continue after the gateway has given up.
- The gateway can keep sending new requests while the connection is open; the
  Bridge does not enforce a global concurrency limit or a request queue bound.
- `project_id` is defined in the envelope, but the 0.1 local grants are not
  project-scoped. The gateway is responsible for project authorization.
- Tool lists are refreshed only at process startup.
- A half-open TCP connection may not be detected until the operating system or
  WebSocket stack reports an error; the Bridge does not implement an
  application-level ack timeout for its own reconnects.
- The device token is a `0600` file, not an OS credential-store entry.
- No signed or published installer or auto-update exists yet. The repository
  contains unsigned 0.1.0 PyInstaller/Inno Setup build inputs for development
  testing.

See [PROTOCOL.md](PROTOCOL.md) for wire details, [ROADMAP.md](ROADMAP.md) for
planned work, and [SECURITY.md](../SECURITY.md) for the threat model.
