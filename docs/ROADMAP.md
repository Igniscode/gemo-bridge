# Roadmap

This roadmap describes direction, not commitments. There are no release dates.
GEMO Bridge is alpha software; items may move or be dropped after security and
compatibility review.

## 0.1.0 - Alpha source release (current)

Scope:

- standalone extraction from the GEMO monorepo;
- protocol v1 client over outbound WSS;
- pairing CLI and local device token file;
- approved stdio and loopback HTTP MCP servers with local tool grants;
- asset transfer with scoped, one-time gateway grants and safe local writes;
- local rclone storage list, image preview, and explicit copy;
- `system.info` capacity collection with identifier minimization;
- unsigned PyInstaller and Inno Setup build inputs for local testing;
- architecture, protocol, installation, security, and compatibility docs.

Exit criteria:

- source build and local fixture tests are runnable;
- documented limitations are explicit;
- no production-readiness claim;
- no signed installer claim.

Known gaps at this stage:

- web-issued and CLI-issued pairing remain separate;
- `status` is basic: version/protocol and device-file presence only;
- deadlines and cancellation are not propagated end to end;
- the device token is a `0600` file, not an OS credential-store entry;
- no signed or published installer, auto-update, service, or auto-start; the
  repository has unsigned 0.1.0 packaging inputs only.

## 0.2.0 - Signed installer and unified pairing import

Goals:

- **Signed Windows installer.** Build with Inno Setup, Authenticode-sign the
  installer, publish a SHA-256 checksum, and document the signer identity.
  Unsigned artifacts remain development builds.
- **Installer lifecycle.** Interactive and silent install, optional PATH,
  uninstall, and upgrade behavior tested on Windows. User config and device
  tokens must not be deleted silently.
- **Unified web/CLI pairing token import.** Remove the current split where a
  web-issued pairing can only be approved and polled in the web flow while the
  CLI can only complete its own pairing. The intended result is one pairing
  model with an explicit, short-lived import step; device tokens remain
  one-time and revocable.
- **Release documentation.** Verify install/upgrade/uninstall, document the
  exact token/config location chosen by the installer, and update the
  compatibility matrix.

Exit criteria:

- installer signature and checksum verification documented and tested;
- install, silent install, PATH, uninstall, and upgrade pass on a supported
  Windows version;
- web/CLI pairing import passes an end-to-end test with a compatible gateway;
- no secrets are printed or persisted outside the documented token location.

## 0.3.0 - Cancellation, deadlines, and OS credential storage

Goals:

- **Deadline propagation.** Carry a gateway deadline through the Bridge to the
  local MCP call and report whether the call completed, was cancelled, or has an
  unknown outcome.
- **Cancellation propagation.** Make `tool.cancel` stop or clearly mark an
  in-flight approved tool call where the MCP transport/server supports it, and
  define behavior when it does not. Never report a cancelled side effect as
  successful.
- **OS credential store.** Store the device token in Windows Credential
  Manager/DPAPI, macOS Keychain, and Linux Secret Service, with a migration path
  from the current file. The `0600` file remains a fallback only where no
  credential store is available.
- **Status improvements.** Make `status` report meaningful local configuration
  and connection state without exposing tokens or remote paths.
- **Backpressure and bounds.** Define per-request concurrency and queue limits
  so a gateway cannot exhaust local resources with accepted requests.

Exit criteria:

- cancellation and deadline behavior is tested for cooperative and
  non-cooperative MCP servers;
- credential-store migration is tested on Windows and documented for other
  platforms;
- the old token file can be removed after migration without breaking pairing.
- no automatic replay of side-effecting calls is introduced.

## 1.0.0 - Stable protocol and compatibility

Goals:

- Freeze protocol v1 message types, field names, error codes, close codes, and
  security constraints.
- Publish a conformance checklist and a fixture gateway/MCP server that
  implementers can use to test compatibility.
- Maintain a compatibility matrix for at least the previous 1.x Bridge and
  gateway releases.
- Require signed release artifacts, documented checksums, and a security review
  before public distribution.
- Define supported platforms, support windows, and a vulnerability disclosure
  and patch policy.
- Keep local-process and local-path authority entirely local. No cloud-supplied
  executable, argv, rclone flag, or arbitrary path becomes part of v1.

Compatibility rule:

- Additive optional fields may appear within v1.
- A breaking field or message change requires a new protocol version and
  explicit negotiation.
- A 1.x Bridge must reject an unsupported major version rather than guessing.

## Explicit non-goals

These are not planned for the 1.0 line without a new product and security
decision:

- an inbound listener, remote shell, or remote desktop capability;
- cloud-supplied executable, argv, installer, or arbitrary command execution;
- a general local filesystem browser;
- rclone delete, mirror, sync, move, or upload from gateway requests;
- silent background telemetry or analytics;
- an auto-update mechanism that bypasses signature verification;
- a game engine, game editor, or game-making AI agent inside the Bridge.

## Verification status

The current documentation work does not establish release readiness. The
following checks are **NOT_RUN** and must be completed or explicitly waived
before a production claim:

| Check | Status | Notes |
| --- | --- | --- |
| Live GEMO-compatible gateway over WSS | **NOT_RUN** | Fixture/local tests do not prove a live gateway integration. |
| Real cloud rclone provider (Google Drive, Dropbox, S3, etc.) | **NOT_RUN** | No cloud credentials or provider accounts were used. |
| Real local MCP server / game engine MCP | **NOT_RUN** | No actual engine MCP session was verified for this release. |
| Live image-generation provider | **NOT_RUN** | Outside the Bridge's own provider scope, but part of the overall GEMO workflow. |
| Windows signed installer build | **NOT_RUN** | Unsigned 0.1.0 build inputs exist; no signed or published installer artifact exists. |
| Install, silent install, PATH, upgrade, uninstall on Windows | **NOT_RUN** | The unsigned installer has not been release-tested; signed lifecycle testing is planned for 0.2. |
| Authenticode signature and SHA-256 verification | **NOT_RUN** | No signed artifact exists yet. |
| OS credential-store token storage | **NOT_RUN** | Planned for 0.3. |
| Deadline/cancellation propagation | **NOT_RUN** | Planned for 0.3. |
| Real Windows end-to-end user acceptance | **NOT_RUN** | No production support claim. |

Local unit/integration fixtures in the repository are useful engineering checks,
but they are not a substitute for the rows above. If a check cannot be run,
record `NOT_RUN` with the reason; do not report it as `PASS`.
