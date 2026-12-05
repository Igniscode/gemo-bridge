# GEMO Compatibility

GEMO Bridge is designed to work with **any GEMO-compatible gateway that speaks
protocol v1**, not only one hosted deployment. The compatibility contract is the
HTTP pairing API and the WSS protocol, not shared Python code.

## Compatibility statement

- A conforming gateway can be implemented in any language.
- The Bridge does not import or require the GEMO gateway's Python application
  packages, the GEMO web app, or a deployed GEMO server to build and run.
- The Bridge's own dependencies are its Python runtime and declared packages.
  Gateway-specific behavior is reached only through HTTPS/WSS.
- A gateway may implement only the required tool path. Asset transfer, remote
  storage, and `system.info` are optional capabilities; a Bridge can run with
  the corresponding local configuration omitted.

## Gateway URL and protocol endpoint

Given a gateway base URL:

```text
https://gateway.example.com
```

the Bridge uses:

- HTTPS pairing:
  `https://gateway.example.com/api/v1/device-pairings`
- WSS session:
  `wss://gateway.example.com/bridge/v1`

The CLI accepts an `https://` base URL for `--server` and appends
`/bridge/v1` if it is not already present. The GEMO gateway mounts the
WebSocket route at exactly `/bridge/v1`. Do not put the device token in the URL
or query string; it belongs in the `Authorization: Bearer ...` header.

For local development, an `http://127.0.0.1:<port>` base maps to
`ws://127.0.0.1:<port>/bridge/v1`. Plain `ws://` is not a supported production
transport.

## Pairing API

Pairing is the same flow for a GEMO-compatible gateway and is separate from the
WSS session.

### 1. Bootstrap

```http
POST /api/v1/device-pairings
Content-Type: application/json

{"protocolVersion": 1}
```

Expected success (`200` or `201`):

```json
{
  "data": {
    "code": "short-user-code",
    "poll_secret": "random-poll-secret",
    "expires_at": "2026-12-06T12:05:00Z"
  }
}
```

The Bridge accepts `pollSecret` or `poll_secret` and `expires_at` or
`expiresAt`. The code is short-lived and is shown to the user. The poll secret
is held in memory by the CLI for polling and is not printed; it is still a
bearer-like secret and must not be copied into logs or issues. The GEMO gateway
rate-limits the bootstrap endpoint and uses a five-minute pairing lifetime.

### 2. Approval

```http
POST /api/v1/device-pairings/approve
Authorization: Bearer <user-session>
Content-Type: application/json

{
  "code": "short-user-code",
  "deviceLabel": "My workstation",
  "projectIds": ["00000000-0000-0000-0000-000000000000"]
}
```

The signed-in user approves the device and selects project grants. A gateway
must not let an unauthenticated caller approve a pairing. A device token is
issued only after approval.

### 3. Poll

```http
POST /api/v1/device-pairings/poll
Content-Type: application/json

{"pollSecret": "random-poll-secret"}
```

Pending response:

```json
{"data": {"status": "pending"}}
```

Approved response:

```json
{
  "data": {
    "status": "approved",
    "deviceId": "00000000-0000-0000-0000-000000000000",
    "deviceToken": "one-time-device-token"
  }
}
```

The Bridge accepts `deviceId`/`device_id` and `deviceToken`/`device_token`.
Token issuance is one-time: a consumed poll secret must not yield another token.
The Bridge polls every three seconds for up to five minutes and writes the token
file only after approval. A compatible gateway may choose a different polling
interval server-side, but should preserve the one-time, short-lived semantics.

## Required gateway surface

A minimal compatible gateway provides:

1. HTTPS base URL with a valid TLS certificate.
2. Pairing bootstrap, approval, and one-time poll endpoints.
3. A WSS endpoint at `/bridge/v1` that authenticates the device token from the
   `Authorization` header and binds the socket to one device identity.
4. Protocol v1 handshake:
   - receive `hello` with `supportedVersions: [1]`;
   - reply `hello_ack` with `selectedVersion: 1`;
   - reject unsupported versions and close cleanly.
5. Heartbeat handling: receive `heartbeat`, reply `heartbeat_ack` with the same
   `seq`, and apply a sensible staleness policy.
6. Inventory handling: accept the Bridge's approved tools and storage mount keys.
   Treat tool descriptions/schemas as untrusted data.
7. Tool request/response: send `tool.invoke` with a unique `request_id`, receive
   `tool.result`, and handle `PERMISSION`, `TOOL_FAILURE`, and `OUTCOME_UNKNOWN`
   without claiming success.
8. Message-size limit: reject messages larger than 1 MiB and never send large
   file bodies over WSS.
9. Disconnect semantics: fail pending calls, do not assume a side effect was
   rolled back, and do not automatically replay side-effecting requests.
10. `event.log` loop prevention: never respond to an `event.log` with another
    `event.log`.

## Optional gateway capabilities

These are needed only when the corresponding feature is configured and used.

### Asset transfer

- Issue a short-lived, single-purpose transfer grant scoped to the device,
  project, asset, and destination.
- Send `asset.fetch` with `mountId`, `relativePath`, expected `bytes`, `sha256`,
  `url`, and `grant`.
- Serve the bytes over HTTPS on the gateway host (or loopback HTTP for local
  development). The Bridge restricts the URL by scheme and host.
- Enforce one-time consumption of the grant. The current GEMO gateway uses a
  five-minute TTL and a dedicated transfer endpoint.
- Treat a disconnect during transfer as an unknown outcome; do not reuse the
  grant.

### Remote storage

- Configure a storage mount whose root remote identifier matches the local
  Bridge `mountKey`.
- Send `storage.list`, `storage.preview`, or `storage.download` with only a
  mount key and relative path, plus the local mount ID for a copy.
- Never send an rclone binary path, rclone flag, remote URL, credential, or
  arbitrary local path.
- The current GEMO gateway maps `StorageMount.root_remote_id` to the local
  `mountKey`; this is a deployment convention, not a secret.

### System profile

- Send `system.info` with an empty payload and consume `system.result`.
- Validate and clamp returned values; do not expose unknown keys to a browser.
- The optional GEMO web endpoint `GET /api/v1/projects/:projectId/system-profile`
  uses this path and returns 503 when no granted Bridge is online.

## Local grant interaction

The gateway and the Bridge enforce different grants:

- **Gateway grant:** which device/project may call which tool, mount, or asset.
  This belongs to the gateway.
- **Bridge local grant:** which local servers, tools, mount roots, and rclone
  mounts are approved on this PC. This belongs to the user and cannot be
  expanded by the gateway.

The 0.1 Bridge's local grants are not project-scoped; `project_id` is reserved
and not enforced locally. A compatible gateway must therefore do its own
project authorization before sending requests. Do not rely on the Bridge to
reject a call because it belongs to a different project.

## GEMO-specific conventions

These are conventions of the GEMO gateway, not requirements for every
compatible gateway:

- WebSocket route: `/bridge/v1`.
- Pairing routes under `/api/v1/device-pairings`.
- Project-scoped device grants (`allowed_tools`, `allowed_mount_ids`).
- Transfer grants with a five-minute TTL and one-time consumption.
- `StorageMount.root_remote_id` equals the local Bridge `mountKey`.
- Web system-profile endpoint at
  `GET /api/v1/projects/:projectId/system-profile`.
- Close code `4401` for invalid/revoked device authentication and `4400` for no
  protocol version overlap.

A non-GEMO gateway can use different project and mount management as long as it
implements the protocol semantics and its own authorization correctly.

## Compatibility matrix

| Bridge | Protocol | Gateway requirement | Status |
| --- | --- | --- | --- |
| 0.1.x | v1 | Pairing API + WSS v1 tool path | Alpha; fixture/local verification only |
| 0.2.x (planned) | v1 | Same, plus unified pairing import | Planned; signed installer |
| 0.3.x (planned) | v1 | Same, plus cooperative cancellation/deadlines | Planned; OS credential store |
| 1.0.x (planned) | v1 stable | Published v1 conformance checklist | Planned |

A gateway that implements only protocol v1 but not the optional asset, storage,
or system-profile paths is compatible for tools. Features that are not
configured locally are not advertised in `inventory`.

## No dependency on GEMO server Python packages

This repository is intentionally a standalone client. Compatibility is defined
by:

- the pairing HTTP endpoints;
- the WSS URL and bearer authentication;
- the protocol v1 envelope and message catalog;
- the local configuration and grant model.

The Bridge does not need the GEMO gateway's Python packages, the GEMO web
frontend, a database schema, or a deployed GEMO instance to be present on the
same machine. A gateway can be a different service, in a different language,
operated by a different party, provided it follows the protocol and its own
authorization rules. Do not couple a gateway implementation to private Bridge
internals or local file formats.

## Interoperability checklist

Before calling a gateway compatible, verify:

- [ ] Pairing bootstrap, approval, and poll work with one-time token issuance.
- [ ] An invalid or revoked token is rejected before the session is accepted.
- [ ] `hello`/`hello_ack` negotiates v1 and closes cleanly on no overlap.
- [ ] Heartbeats and stale-device behavior are defined.
- [ ] `inventory` is received and treated as untrusted.
- [ ] `tool.invoke`/`tool.result` correlation uses the same `request_id`.
- [ ] Local permission failures surface as errors, not success.
- [ ] Messages over 1 MiB are rejected; assets use out-of-band HTTP.
- [ ] Disconnect does not replay side-effecting calls.
- [ ] `event.log` never causes an event loop.
- [ ] Asset grants are short-lived, one-time, and host-restricted.
- [ ] Storage requests carry only a mount key, relative path, and safe copy
  destination metadata.
- [ ] `system.result` is optional, validated, and free of host identifiers.
- [ ] A gateway in another language can pass the same checks.

## Known interoperability gaps

- Web-issued and CLI-issued pairing are separate flows in 0.1.x. Unified import
  is planned for 0.2.
- The Bridge returns a text summary of the first MCP content block, not full MCP
  content/structured content.
- `deadline_at` and `tool.cancel` are not propagated to a running local MCP call
  in 0.1.x.
- `status` does not report live connection or grant state.
- No signed installer has been published. Unsigned 0.1.0 packaging inputs exist
  for local testing; the signed public installer is planned for 0.2.
- Live GEMO gateway, real cloud rclone, real game-engine MCP, and the Windows
  installer are **NOT_RUN** for 0.1.0. Local fixtures are not a substitute for
  those checks.

See [PROTOCOL.md](PROTOCOL.md) for the normative wire details and
[ROADMAP.md](ROADMAP.md) for planned compatibility work.
