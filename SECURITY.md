# Security Policy

GEMO Bridge is an alpha local companion CLI. It is not production-ready and no
signed installer has been published yet. This policy describes what the
project treats as a vulnerability, how to report one, and the limits of the
current security model.

## Supported versions

| Version | Status | Support |
| --- | --- | --- |
| 0.1.x | Alpha | Security fixes, when feasible, target the latest 0.1 patch. There is no SLA. |
| Earlier than 0.1 | Unsupported | No fixes. |

No version currently has production support. The 1.0 release is planned to
define a stable protocol and a supported-version policy. Until then, verify the
version and checksum of anything you run.

## Reporting a vulnerability

Use GitHub's private vulnerability reporting for this repository: open the
**Security** tab and choose **Report a vulnerability**. If that channel is not
available, open a minimal public issue asking the maintainers for a private
contact path. Do not put exploit details, tokens, or personal data in a public
issue.

Please include:

- affected version and platform;
- the component involved (pairing, WSS protocol, MCP runtime, asset transfer,
  rclone storage, system information, installer);
- reproduction steps using placeholder accounts, paths, and tokens;
- impact and any known mitigations.

The maintainers will acknowledge the report as soon as practical, keep the
reporter informed while investigating, and coordinate disclosure. There is no
bug bounty or guaranteed response time for this alpha project. Please allow a
reasonable remediation window before publishing details.

## Threat model boundaries

### In scope

- A malicious or compromised gateway attempting to execute local commands,
  change an approved executable or argv, escape an approved mount, or read
  arbitrary local files through protocol messages.
- A gateway or asset origin attempting path traversal, absolute/UNC/ADS paths,
  symlink or junction escapes, oversized files, or digest mismatch during asset
  transfer.
- Theft or accidental disclosure of a device token or pairing secret from the
  Bridge's local token file or diagnostic output.
- Replay or automatic retry of side-effecting calls after a disconnect.
- Over-collection of host identifiers through `system.info`.
- rclone argument, remote, or path injection through gateway-supplied values.
- Tampering with an installer, update artifact, or release checksum.
- A protocol parser that accepts unknown message types or wrong-direction
  messages in a way that grants new local capability.

### Out of scope

- A compromised local user account, administrator, operating system, or
  physical attacker. The Bridge runs with the user's privileges and is not a
  sandbox or an endpoint security product.
- A malicious local MCP server that the user explicitly approved. It runs with
  the user's privileges and can do anything that executable can do. Review the
  executable, argv, working directory, environment allowlist, and tool grant
  before approving it.
- A malicious or misconfigured rclone binary, rclone config, or remote account.
  rclone is user-controlled and runs with the user's credentials.
- A gateway that the user has paired and that is legitimately authorized to use
  the approved tool, mount, and storage grants. Authorization mistakes on the
  gateway side are the gateway's responsibility.
- Local denial of service, resource exhaustion caused by an approved tool, or
  vulnerabilities in third-party MCP servers, rclone, Python, or the operating
  system.
- Confidentiality of data that the user explicitly sends through an approved
  tool or copies to an approved destination.

### Current security properties

- Connections are outbound only. The Bridge opens no inbound listener.
- Production transport is WSS over TLS with certificate verification. Plain
  `ws://`/`http://` is for local development only.
- Only locally configured stdio or loopback HTTP MCP servers are started.
  stdio children are launched without a shell, with an explicit argv and an
  environment allowlist.
- Tool invocation requires a local `approvedTools` grant in addition to the
  gateway's authorization. The gateway cannot add tools or servers.
- Asset writes are confined to an approved local mount root, reject traversal,
  absolute/UNC/ADS paths, null bytes, and symlink/junction escapes, verify size
  and SHA-256 when supplied, and use a temporary file plus atomic rename.
  Existing files are not overwritten without local approval; the asset path
  does not provide an overwrite switch.
- rclone runs locally with fixed subcommands. Gateway input is limited to a
  configured mount key and a relative path. There is no delete, mirror, sync,
  or upload operation.
- `system.info` returns capacity numbers and CPU/GPU model names only. It does
  not return hostnames, usernames, serial numbers, or filesystem paths.
- Pending calls are failed with `BRIDGE_OFFLINE` or `OUTCOME_UNKNOWN` after a
  disconnect. The Bridge never automatically replays a side-effecting call.
- Diagnostic logs are intended not to include device tokens, pairing secrets,
  authorization headers, rclone credentials, asset grant values, or file
  contents. Do not assume a third-party MCP server or rclone follows the same
  rule.

## Device token storage caveat

The pairing command writes a JSON file containing `device_id` and
`device_token`. It attempts to create the file with mode `0600` and calls
`chmod` as a best effort. On Windows, POSIX mode bits do not enforce an ACL:
the effective protection comes from the parent directory's ACL and the user's
account. A token in a synchronized folder, a repository, a shared drive, or a
world-readable directory can be copied by other processes or users.

Recommendations for 0.1.x:

- Use `pair --out` to place the token in a private per-user directory outside
  the repository, and pass the same path to `run --device`.
- Do not commit, paste, screenshot, or attach the token file to an issue.
- Restrict the parent directory ACL to your account where possible.
- Treat the token as a bearer credential. Revoke the device in the gateway if
  it may have been exposed, then pair again.
- The pairing poll secret is held in memory for polling and is not printed by
  the CLI. The short pairing code is shown; the poll secret and device token
  must not be copied into logs, issues, or chat.

An OS credential store is planned for 0.3: Windows Credential Manager/DPAPI,
macOS Keychain, and Linux Secret Service. Until then, the `0600` file is a
mitigation, not a guarantee.

## No secrets in issues, logs, or fixtures

Never include any of the following in a public issue, pull request, test
fixture, screenshot, or log excerpt:

- device tokens, pairing codes, or `pollSecret` values;
- `Authorization` headers or signed asset URLs/grants;
- rclone configuration, OAuth tokens, or cloud credentials;
- real user files, personal paths, hostnames, usernames, or serial numbers;
- production gateway URLs that are not already public.

Redact values rather than replacing them with realistic-looking fakes. Use
obviously fake placeholders such as `example-token` and `C:/path/to/...` in
tests. If you accidentally disclose a secret, revoke it first and then report
the disclosure privately.

## Installer and release integrity

The signed-installer policy is part of the security model. A public Windows
installer must be Authenticode-signed and published with a SHA-256 checksum.
Unsigned builds are development artifacts and must not be presented as official
releases. No signed installer has been published; the repository's 0.1.0
PyInstaller and Inno Setup outputs are unsigned development artifacts. When
signed releases become available,
verify both the signature and the checksum before running the installer, and
prefer the official GitHub Releases page.

## Scope of this document

This document describes the intended security boundaries of the project, not a
certification or a warranty. The alpha implementation may contain gaps. If a
documented property is not enforced by the code, report it as a vulnerability
rather than assuming the documentation is authoritative.
