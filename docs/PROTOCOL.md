# GEMO Bridge Protocol v1

Status: wire contract for GEMO Bridge 0.1.0. Protocol version 1 is the
compatibility target for future 1.0 stabilization. The 0.1 implementation is
alpha; behavior marked as partial or reserved is not yet enforced end to end.

This protocol is internal to GEMO Bridge and a GEMO-compatible gateway. It is
not MCP. MCP is used only between the Bridge and local MCP servers.

## Transport

- The Bridge initiates an outbound WebSocket connection to
  `<gateway>/bridge/v1`.
- Production transport is WSS over TLS. TLS certificates are verified. Plain
  `ws://` is permitted only for local development by the current CLI.
- The device token is sent in the HTTP upgrade request:

  ```
  Authorization: Bearer <device-token>
  ```

  The token must not appear in the URL, a query string, the JSON envelope, or
  logs.
- The gateway authenticates the token and binds the socket to one device
  identity. Device identity is never taken from a payload field.
- Pairing is a separate HTTPS flow described in
  [GEMO_COMPATIBILITY.md](GEMO_COMPATIBILITY.md); it is not part of the WSS
  message catalog.
- Messages are UTF-8 JSON text frames. Binary frames are not defined.

### Message size

The maximum JSON message size is **1,048,576 bytes (1 MiB)**, measured on the
UTF-8 encoded text. A larger message is invalid. The GEMO gateway emits an
`event.log` with `MESSAGE_TOO_LARGE` and ignores the message. File bytes are
never sent inside WSS messages; assets use a separate authenticated HTTP
download.

## Envelope

Every message uses this envelope:

```json
{
  "v": 1,
  "type": "tool.invoke",
  "request_id": "8b1f...",
  "payload": {}
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `v` | yes | Protocol version. Must be integer `1` for this document. |
| `type` | yes | Message type from the catalog. |
| `request_id` | request/response only | Opaque string. The gateway generates it and the Bridge echoes it exactly on the result. Unique per request. |
| `payload` | yes | JSON object. May be empty. |
| `project_id` | no | Defined by the contract for project-scoped calls. Reserved in 0.1; the Bridge does not scope its local grants by project. |
| `deadline_at` | no | Defined by the contract for deadlines. Reserved in 0.1; not enforced across the local MCP call. |

Field names are case-sensitive. Version 1 predates a single naming convention,
so payloads use a mix of camelCase and snake_case. The tables and examples in
this document are authoritative for the current implementation.

Receivers must:

- reject an envelope with a missing/unknown `type`, wrong `v`, or non-object
  `payload`;
- ignore unknown optional fields within a known payload;
- reject an unknown message type rather than guessing;
- never treat an unknown or malformed response as success.

### Request correlation

- Every request carries a `request_id`; every result carries the same value.
- A result without a matching pending request is ignored.
- `request_id` is a correlation identifier, not an idempotency key.
- The Bridge may process requests concurrently. Message order is not a
  dependency order.
- The gateway sets its own response timeout. The Bridge's 0.1 protocol layer does
  not enforce `deadline_at` or cancel a running local MCP call.

## Directions

- **B to C**: Bridge to cloud/gateway.
- **C to B**: cloud/gateway to Bridge.

The Bridge is always the WebSocket client. The gateway is always the server.

## Handshake and version negotiation

1. The socket is authenticated by the bearer token before the handshake.
2. The Bridge sends:

   ```json
   {"v":1,"type":"hello","payload":{"supportedVersions":[1]}}
   ```

3. The gateway selects the highest mutually supported version and replies:

   ```json
   {"v":1,"type":"hello_ack","payload":{"selectedVersion":1}}
   ```

4. The Bridge waits up to 15 seconds for `hello_ack`. It rejects a missing ack,
   a non-`hello_ack` type, or a selected version other than 1.
5. After a successful handshake, the Bridge sends `inventory`.
6. Before the handshake, the gateway may emit `event.log` with
   `HANDSHAKE_REQUIRED` for other message types. If no version overlaps, the
   gateway emits `VERSION_MISMATCH` and closes with WebSocket close code
   `4400`.
7. Invalid or revoked device authentication closes with close code `4401`.

Version rules:

- v1 is the only accepted major version in this document.
- Additive, optional payload fields may be introduced within v1. Receivers must
  ignore fields they do not understand.
- A new mandatory field, a changed field meaning, or a new mandatory message
  flow requires a new protocol version and explicit negotiation. Do not assume
  an unknown message type will be ignored.
- The Bridge advertises `[1]`; a future Bridge may advertise `[1, 2]` and the
  gateway selects one.

## Heartbeat

- The Bridge sends `heartbeat` every 20 seconds after the handshake.
- `seq` starts at 1 and increments for each heartbeat in the connection.
- The gateway replies with `heartbeat_ack` carrying the same `seq`.
- The GEMO gateway considers the device stale after 60 seconds without traffic.
  It may mark the device offline while leaving the socket open.
- The Bridge ignores `heartbeat_ack` and does not itself fail over based on a
  missing ack. A half-open socket may persist until the OS/WebSocket stack
  reports an error.

## Message catalog

| Type | Direction | Request ID | Purpose |
| --- | --- | --- | --- |
| `hello` | B to C | no | Advertise supported protocol versions. |
| `hello_ack` | C to B | no | Select a protocol version. |
| `heartbeat` | B to C | no | Liveness signal with sequence number. |
| `heartbeat_ack` | C to B | no | Echo the heartbeat sequence. |
| `inventory` | B to C | no | Advertise approved local servers/tools and storage mount keys. |
| `tool.invoke` | C to B | yes | Invoke one locally approved tool. |
| `tool.result` | B to C | yes | Result or safe error for an invoke. |
| `tool.cancel` | C to B | optional | Best-effort cancellation request. No response is required. |
| `asset.fetch` | C to B | yes | Download one authorized asset into an approved local mount. |
| `asset.result` | B to C | yes | Transfer result or safe error. |
| `storage.list` | C to B | yes | List a directory under an approved rclone mount. |
| `storage.preview` | C to B | yes | Preview one raster image from an approved rclone mount. |
| `storage.download` | C to B | yes | Copy one remote file into an approved local mount. |
| `storage.result` | B to C | yes | Result for any storage request. |
| `system.info` | C to B | yes | Request local capacity numbers. |
| `system.result` | B to C | yes | System profile or safe error (the `system.info/result` pair). |
| `event.log` | either | no | Sanitized diagnostic event. Never acknowledged. |

`event.log` is diagnostic and may be sent by either implementation. Receivers
must not reply to an event, or two implementations can loop on
`UNSUPPORTED_TYPE`.

## Message payloads

### hello / hello_ack

```json
{"v":1,"type":"hello","payload":{"supportedVersions":[1]}}
{"v":1,"type":"hello_ack","payload":{"selectedVersion":1}}
```

### heartbeat / heartbeat_ack

```json
{"v":1,"type":"heartbeat","payload":{"seq":7}}
{"v":1,"type":"heartbeat_ack","payload":{"seq":7}}
```

### inventory

Sent after each successful handshake. It lists only tools present in the local
`approvedTools` grant and only storage mount keys; remote paths and credentials
stay local.

```json
{
  "v": 1,
  "type": "inventory",
  "payload": {
    "servers": [
      {
        "server_key": "example-stdio",
        "status": "connected",
        "tools": [
          {
            "name": "example_tool",
            "description": "Example tool",
            "input_schema": {"type": "object", "properties": {}}
          }
        ]
      }
    ],
    "storage": [
      {"mount_key": "assets", "kind": "rclone"}
    ]
  }
}
```

`status` is `connected` for servers that initialized successfully. Tool
descriptions and schemas are untrusted data from the local MCP server. The
gateway must validate and require its own approval before exposing them.

### tool.invoke / tool.result

Request:

```json
{
  "v": 1,
  "type": "tool.invoke",
  "request_id": "req-1",
  "payload": {
    "serverKey": "example-stdio",
    "toolName": "example_tool",
    "arguments": {"query": "value"}
  }
}
```

Success result:

```json
{
  "v": 1,
  "type": "tool.result",
  "request_id": "req-1",
  "payload": {
    "status": "ok",
    "result": {"content": "first text content block"}
  }
}
```

Error result:

```json
{
  "v": 1,
  "type": "tool.result",
  "request_id": "req-1",
  "payload": {
    "status": "error",
    "error": {"code": "PERMISSION", "message": "tool not approved locally: example_tool"}
  }
}
```

The 0.1 Bridge forwards a short text summary of the first MCP content block. It
does not forward full MCP content arrays, resources, or structured content.
Tool output must be treated as untrusted data by the gateway and any AI client.

`tool.cancel` is best effort:

```json
{"v":1,"type":"tool.cancel","request_id":"req-1","payload":{"reason":"user cancelled"}}
```

A cancel for an unknown or already completed request is ignored and produces no
response. The 0.1 Bridge does not stop an arbitrary in-flight MCP call or
enforce a deadline. A cancelled call may still produce a `tool.result` or may
never produce one; the gateway must not assume the side effect stopped.

### asset.fetch / asset.result

The gateway issues a short-lived, single-purpose grant before sending this
request. The grant is scoped to the device, project, asset, and destination.

Request:

```json
{
  "v": 1,
  "type": "asset.fetch",
  "request_id": "req-asset-1",
  "payload": {
    "grant": "single-use-grant-value",
    "assetId": "00000000-0000-0000-0000-000000000000",
    "mountId": "local-mount-uuid",
    "relativePath": "assets/hero.png",
    "bytes": 12345,
    "sha256": "64-hex-character-digest",
    "url": "https://gateway.example.com/api/v1/transfer/single-use-grant-value"
  }
}
```

`assetId` is informational in 0.1. The Bridge authorizes by `mountId` and the
local `--mounts` map. The URL must be either:

- `https://` on the host derived from the configured gateway URL, or
- `http://` on `127.0.0.1` or `localhost` for local development.

Any other host or scheme is denied. The Bridge sends the grant as a bearer
token for the download, checks the byte count and SHA-256 when supplied, and
writes atomically under the approved root. It does not overwrite an existing
file.

Success:

```json
{
  "v": 1,
  "type": "asset.result",
  "request_id": "req-asset-1",
  "payload": {
    "status": "ok",
    "relativePath": "assets/hero.png",
    "bytes": 12345,
    "sha256": "64-hex-character-digest"
  }
}
```

Failure:

```json
{
  "v": 1,
  "type": "asset.result",
  "request_id": "req-asset-1",
  "payload": {
    "status": "error",
    "error": {"code": "TRANSFER_DENIED", "message": "sha256 mismatch"}
  }
}
```

One-time enforcement belongs to the issuing gateway. The Bridge uses the grant
for this one request and never stores or retries it. If the connection drops
during the write, the gateway must treat the outcome as unknown and must not
blindly replay the same grant.

### storage.list / storage.result

Request:

```json
{
  "v": 1,
  "type": "storage.list",
  "request_id": "req-list-1",
  "payload": {
    "mountKey": "assets",
    "path": "models",
    "recursive": true,
    "maxDepth": 3
  }
}
```

- `mountKey` must match a locally configured `storage` entry.
- `path` is relative to the configured remote root and is validated against
  traversal.
- `maxDepth` is 1-10. Recursive listing without `maxDepth` defaults to 3.
- The gateway cannot supply a remote URL, rclone flag, or binary path.

Success:

```json
{
  "v": 1,
  "type": "storage.result",
  "request_id": "req-list-1",
  "payload": {
    "status": "ok",
    "result": {
      "entries": [
        {
          "path": "models/box.glb",
          "name": "box.glb",
          "size": 1024,
          "mod_time": "2026-12-04T00:00:00Z",
          "is_dir": false,
          "mime_type": null
        }
      ]
    }
  }
}
```

### storage.preview / storage.result

Request:

```json
{
  "v": 1,
  "type": "storage.preview",
  "request_id": "req-preview-1",
  "payload": {"mountKey": "assets", "path": "images/hero.png"}
}
```

Only raster images are supported. The Bridge downloads into a temporary
directory, returns base64, and deletes the temporary file before responding.
The default preview cap is 8 MiB (`rclone.previewMaxBytes`).

Success:

```json
{
  "v": 1,
  "type": "storage.result",
  "request_id": "req-preview-1",
  "payload": {
    "status": "ok",
    "result": {
      "mimeType": "image/png",
      "dataBase64": "iVBORw0KGgo...",
      "bytes": 1234
    }
  }
}
```

### storage.download / storage.result

Request:

```json
{
  "v": 1,
  "type": "storage.download",
  "request_id": "req-copy-1",
  "payload": {
    "mountKey": "assets",
    "path": "models/box.glb",
    "localMountId": "local-mount-uuid",
    "relativePath": "imported/box.glb",
    "maxBytes": 52428800
  }
}
```

- `localMountId` must be present in the local `--mounts` map.
- `relativePath` is validated and must stay under that root.
- `maxBytes` is clamped to the local `rclone.maxCopyBytes` cap (default 50 MiB).
- Existing destinations are not overwritten; a ` (1)` suffix is added.

Success:

```json
{
  "v": 1,
  "type": "storage.result",
  "request_id": "req-copy-1",
  "payload": {
    "status": "ok",
    "result": {
      "relativePath": "imported/box.glb",
      "bytes": 1024,
      "sha256": "64-hex-character-digest"
    }
  }
}
```

### system.info / system.result

Request:

```json
{"v":1,"type":"system.info","request_id":"req-sys-1","payload":{}}
```

Success:

```json
{
  "v": 1,
  "type": "system.result",
  "request_id": "req-sys-1",
  "payload": {
    "status": "ok",
    "result": {
      "os": "windows",
      "cpuCores": 8,
      "cpuTier": "high",
      "cpuModel": "AMD Ryzen 7 5800X 8-Core Processor",
      "ramGb": 32.0,
      "gpuName": "NVIDIA GeForce RTX 3060",
      "gpuTier": "mid",
      "vramGb": 12.0,
      "storageFreeGb": 200.0,
      "source": "windows-cim+nvidia-smi",
      "warnings": []
    }
  }
}
```

Fields may be `null` when detection fails. The profile never includes
hostnames, usernames, serial numbers, MAC addresses, filesystem paths, or
environment variables. CPU/GPU tiers are name-based heuristics, not benchmark
results. On failure:

```json
{
  "v": 1,
  "type": "system.result",
  "request_id": "req-sys-1",
  "payload": {
    "status": "error",
    "error": {"code": "SYSTEM_INFO_FAILURE", "message": "사양을 읽지 못했습니다"}
  }
}
```

### event.log

```json
{
  "v": 1,
  "type": "event.log",
  "payload": {
    "level": "error",
    "eventCode": "UNSUPPORTED_TYPE",
    "details": {"type": "unknown.message"}
  }
}
```

`level` is `info`, `warning`, or `error`. `eventCode` is a stable machine code.
`details` must be sanitized: no tokens, grants, credentials, file contents, or
personal paths. `event.log` is never acknowledged.

## Error model

Result payloads use `status`:

| Status | Meaning |
| --- | --- |
| `ok` | The operation completed. |
| `error` | The operation did not complete, or was definitively denied. |
| `unknown` | The outcome could not be determined, usually because of cancellation or disconnect. Never treat as success. |

Errors use:

```json
{"status":"error","error":{"code":"CODE","message":"bounded human-readable text"}}
```

Messages must be bounded and must not contain secrets or raw upstream payloads.

### Result error codes

| Code | Meaning |
| --- | --- |
| `PERMISSION` | Local server/tool grant check failed. |
| `TOOL_FAILURE` | The approved MCP call failed. |
| `TRANSFER_DENIED` | Mount, URL, path, size, or digest check failed. |
| `TRANSFER_FAILURE` | The transfer failed for another reason. |
| `STORAGE_DISABLED` | No storage is configured or available. |
| `STORAGE_DENIED` | Mount key, local mount, or path is not approved. |
| `STORAGE_INVALID` | Invalid path, depth, type, or request argument. |
| `STORAGE_FAILURE` | Unclassified storage failure. |
| `SYSTEM_INFO_FAILURE` | Capacity collection failed. |
| `RCLONE_MISSING` | The rclone binary could not be started. |
| `RCLONE_FAILED` | rclone exited non-zero. |
| `TIMEOUT` | rclone timed out. |
| `REMOTE_NOT_ALLOWED` | The remote is outside the configured allowlist. |
| `UNSAFE_PATH` | A remote path failed validation. |
| `FILE_TOO_LARGE` | The file exceeds the configured size cap. |
| `CONFIG` | Local rclone configuration is invalid. |
| `INVALID_ARGUMENT` | A required argument is missing or invalid. |
| `OUTCOME_UNKNOWN` | The call was cancelled or the connection dropped and the effect is unknown. |
| `BRIDGE_OFFLINE` | Gateway-side code for no live Bridge connection. Not produced by a Bridge result. |

Unknown codes must be surfaced as errors, not success.

### Diagnostic event codes

The GEMO gateway currently emits `BAD_ENVELOPE`, `UNSUPPORTED_VERSION`,
`VERSION_MISMATCH`, `HANDSHAKE_REQUIRED`, `MESSAGE_TOO_LARGE`,
`UNSUPPORTED_TYPE`, and `INVENTORY_RECEIVED`. The Bridge emits
`UNSUPPORTED_TYPE` for unknown inbound types. These are diagnostic events, not
substitutes for a result and not a success signal.

## Delivery semantics and replay

- The protocol is request/response with at-most-once side effects.
- A disconnect fails all gateway-pending calls. The gateway sees
  `BRIDGE_OFFLINE`; a call that may have crossed a side-effect boundary must be
  treated as `OUTCOME_UNKNOWN`.
- The Bridge never automatically reissues `tool.invoke`, `asset.fetch`, or
  `storage.download` after a disconnect.
- Reconnect and a new `inventory` do not resume old work.
- Read-only requests may be retried by the gateway with a new `request_id` and
  a fresh timeout, but the gateway must decide per operation. A transfer grant
  is single-use and must not be reused.
- A copied file may exist even when the result was lost. Inspect the local
  destination before retrying a copy.
- The Bridge does not deduplicate repeated requests with the same arguments.
  Caller-supplied idempotency, if any, belongs above this protocol.

## Security constraints on payloads

- No payload may contain a local executable, argv, cwd, environment variable,
  rclone binary, rclone flag, or arbitrary local path for process execution.
- `mountId` and `localMountId` are resolved only against the local run
  configuration.
- `mountKey` is resolved only against locally configured storage.
- `asset.fetch.url` is restricted by scheme and host as described above.
- `system.info` cannot request extra fields or run arbitrary commands.
- Device identity is derived from the authenticated WebSocket. A payload cannot
  impersonate another device.
- Local grants are independent of gateway approvals and are checked again at
  use time.
- `project_id` and `deadline_at` are not trusted for local authorization in
  0.1; see [ARCHITECTURE.md](ARCHITECTURE.md) for the known limitation.

## Compatibility notes for 1.0

Before 1.0, the project intends to:

- freeze the v1 message catalog, field names, error codes, and close codes;
- define which optional fields are safe to add within v1;
- enforce message-size, deadline, cancellation, and project-scope semantics
  consistently;
- publish a conformance checklist and a test gateway fixture.

Until then, treat undocumented gateway behavior as unsupported. See
[GEMO_COMPATIBILITY.md](GEMO_COMPATIBILITY.md) and [ROADMAP.md](ROADMAP.md).
