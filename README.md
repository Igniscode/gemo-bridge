# GEMO Bridge

GEMO Bridge is a local companion CLI for a GEMO-compatible gateway. It runs on
the user's PC, connects **outbound** to the gateway over WSS, and exposes only
the capabilities the user explicitly approved locally:

- run approved local MCP servers (stdio or loopback HTTP);
- transfer approved assets into approved local folders;
- browse and copy from locally configured rclone mounts;
- report CPU, RAM, GPU, and free-storage capacity numbers.

The Bridge speaks **protocol v1**. It is not an MCP gateway, a game engine, or a
remote shell, and it does not accept inbound connections.

## Status: 0.1.0 alpha

| Item | State |
| --- | --- |
| Version | 0.1.0 |
| Release channel | Alpha, source distribution |
| Protocol | v1 |
| Signed installer | Not published; unsigned build inputs only |
| Production support | No |
| Telemetry | None enabled by default |

This release is suitable for development, integration testing, and controlled
alpha evaluation. Do not treat it as production-ready. The wire protocol is the
long-term compatibility contract, but the implementation and packaging may
still change before 1.0.

## Security model

### Outbound WSS only

The Bridge initiates the WebSocket connection to the gateway. It opens **no
inbound port** and does not listen for remote connections. Production gateways
must use `https://`, which the CLI maps to `wss://`; TLS certificates are
verified by the WebSocket client. Plain `http://`/`ws://` is accepted only for
local development and is not a supported production configuration.

### Local configuration approvals

Everything the Bridge can execute or reach is declared in a local JSON file that
the user owns and edits. Each stdio server names an executable, argument list,
optional working directory, environment allowlist, and approved tool names.
Loopback HTTP servers must use `127.0.0.1`, `localhost`, or `::1`. The local
tool grant is enforced again at invocation time.

### No cloud-supplied executable or argv

The protocol has no message that installs, launches, or changes an executable,
argument list, working directory, environment variable, or rclone flag. The
gateway can request only a tool that is both approved locally and offered by an
approved local server. A compromised or malicious gateway cannot turn the
Bridge into an arbitrary command runner.

### Local rclone only

rclone runs on the user's PC with the user's own rclone configuration. The
gateway names a locally configured mount key and a relative path; it never
receives or supplies remote credentials, a remote URL, a binary path, or
arbitrary rclone flags. Storage operations are read-only browsing, image
preview, and an explicit copy into an approved local folder. There is no
delete, mirror, sync, or upload operation.

### Signed installer policy

Public Windows installers, including the packaged executable, must be
Authenticode-signed and published with a SHA-256 checksum. Unsigned installer
distributions are not supported. **No signed installer has been published for
0.1.0.** The repository contains unsigned PyInstaller and Inno Setup build inputs
for a 0.1.0 installer, but they are development artifacts and must not be
published as an official release. The 0.2 release is planned to add the signed
public installer.

### Device token handling

Pairing yields a device token that is saved locally with mode `0600` where the
operating system honors it. On Windows, mode bits do not enforce ACLs, so store
the token in a private per-user directory that is not synchronized to a shared
drive or version control. An OS credential store is planned for 0.3. See
[SECURITY.md](SECURITY.md) for the full caveat.

## Requirements

- A GEMO-compatible gateway that implements protocol v1 over WSS.
- Windows 10/11 x64 for the supported installer target. Source use on macOS and
  Linux is best-effort and not release-tested.
- Python 3.10 or newer when installing from source.
- [rclone](https://rclone.org/) on `PATH`, or an absolute path in the config,
  only if remote storage is used. rclone is not bundled by default.
- Any local MCP servers you choose to approve, installed and configured
  separately.

## Install

No signed release has been published. The GitHub Releases page is a placeholder
until the first signed installer is available:

<https://github.com/Igniscode/gemo-bridge/releases>

Do not download or run unsigned binaries that claim to be GEMO Bridge. Until a
signed release exists, build and run from source. Full instructions, including
the current unsigned installer build, the signed-installer plan, silent-install
flags, PATH options, and uninstall steps, are in
[docs/INSTALL.md](docs/INSTALL.md).

## Quick start

The examples below assume the `gemo-bridge` console script is installed from
this repository.

### 1. Pair this PC

```bash
gemo-bridge pair \
  --server https://gateway.example.com \
  --out ./.gemo-device.json
```

The command prints a short pairing `code`, keeps the poll secret in memory for
polling, and waits up to five minutes. Enter the code in the GEMO web UI (or the
approval flow provided by your compatible gateway) and approve the device. On
approval, the device token is written to the `--out` path. The CLI never prints
the poll secret or the device token.

The default output path is `.gemo-device.json` in the current directory, which is
convenient for local testing but is not a good long-term location. Prefer a
private per-user directory outside the repository.

### 2. Create a local configuration

Copy [examples/bridge.example.json](examples/bridge.example.json) and replace
the placeholder executable, working directory, and rclone paths with your own
values. The Bridge reads this file at startup; restart it after changing the
approved servers or tools.

### 3. Run the Bridge

```bash
gemo-bridge run \
  --server https://gateway.example.com \
  --config ./bridge.json \
  --device ./.gemo-device.json \
  --mounts '{"assets":"C:/GEMO/assets"}'
```

- `--config` is the local MCP/rclone configuration.
- `--device` is the pairing output file.
- `--mounts` is an optional JSON object mapping gateway mount IDs to existing
  local directories. It is separate from the config file. Omit it when no
  asset transfer or remote-storage copy is needed.

Keep the process running in the foreground. It reconnects automatically after
connection failures with exponential backoff. There is no Windows service or
auto-start integration in 0.1.0. Press Ctrl+C to stop; approved stdio MCP
children are shut down with the Bridge.

## Configuration example

A minimal config with one stdio server, one loopback HTTP server, one rclone
mount, and rclone settings:

```json
{
  "rclone": {
    "binary": "rclone",
    "configPath": "C:/path/to/rclone.conf",
    "timeoutSeconds": 60,
    "previewMaxBytes": 8388608,
    "maxCopyBytes": 52428800
  },
  "storage": [
    { "mountKey": "assets", "remote": "gdrive:gemo-assets" }
  ],
  "servers": [
    {
      "server_key": "example-stdio",
      "executable": "C:/path/to/mcp-server.exe",
      "argv": ["--stdio"],
      "cwd": "C:/path/to/workspace",
      "envAllowlist": ["PATH", "SYSTEMROOT", "TEMP"],
      "approvedTools": ["example_tool"]
    },
    {
      "server_key": "example-loopback",
      "httpUrl": "http://127.0.0.1:3845/mcp",
      "approvedTools": ["example_http_tool"]
    }
  ]
}
```

All paths, remotes, and tool names above are placeholders. See
[examples/bridge.example.json](examples/bridge.example.json) and
[examples/servers.example.json](examples/servers.example.json). Never put
tokens or credentials in a committed config file.

## Supported platforms

- **Windows 10/11 x64**: primary target and the only supported installer
  platform.
- **macOS and Linux**: source execution and development are best-effort. The
  current release has no installer for these platforms and no release-gate
  testing on them. `system.info` has collectors for all three, but
  platform-specific behavior is not verified for release.

## Build from source

```bash
git clone https://github.com/Igniscode/gemo-bridge.git
cd gemo-bridge

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
gemo-bridge --help
```

For a runtime-only install, omit `[dev]`. Python 3.10 or newer is required.

### Windows package build (unsigned)

The repository also contains PyInstaller and Inno Setup inputs for a local
Windows executable and installer. These outputs are unsigned development
artifacts, not official releases:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

See [docs/INSTALL.md](docs/INSTALL.md) for prerequisites, output paths, installer
behavior, silent-install flags, and the signing policy.

## Tests and checks

```bash
python -m pytest
python -m ruff check .
python -m mypy src
python scripts/verify_release.py
```

Some gateway tests are skipped unless `GEMO_GATEWAY_URL` points at a running
compatible gateway. The default test suite uses local fixtures and does not
require a live gateway, cloud storage account, or game engine. Passing the
fixture suite does not establish live-provider or signed-installer readiness;
those checks remain **NOT_RUN** for 0.1.0. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Privacy and telemetry

No telemetry is enabled by default. The Bridge does not contact an analytics or
update service. It communicates with the configured gateway, the local MCP
servers you approved, local rclone, and the asset URLs authorized by the
gateway. `system.info` runs only when the gateway requests it and returns
capacity numbers and CPU/GPU model names; it does not return hostnames,
usernames, serial numbers, or filesystem paths.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Protocol v1](docs/PROTOCOL.md)
- [Installation and installer plan](docs/INSTALL.md)
- [Roadmap and verification status](docs/ROADMAP.md)
- [GEMO compatibility](docs/GEMO_COMPATIBILITY.md)
- [Security policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Open-source acknowledgements

GEMO Bridge is built on open-source software. The main projects are listed
below; the full notice and redistribution checklist is in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Project | License | How it is used |
| --- | --- | --- |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | MIT | Local MCP client over stdio and Streamable HTTP |
| [rclone](https://rclone.org/) | MIT | User-installed CLI for locally configured storage; not bundled by default |
| [Typer](https://github.com/fastapi/typer) | MIT | CLI command definitions |
| [websockets](https://github.com/python-websockets/websockets) | BSD-3-Clause | Outbound WSS connection to the gateway |
| [HTTPX](https://github.com/encode/httpx) | BSD-3-Clause | Pairing and asset-transfer HTTP calls |
| [Python](https://www.python.org/) | PSF-2.0 | Runtime interpreter (bundled in the Windows executable) |
| [PyInstaller](https://pyinstaller.org/) | GPL-2.0-or-later with bootloader exception | Build-time Windows executable packaging |
| [Inno Setup](https://jrsoftware.org/isinfo.php) | Inno Setup License (freeware) | Build-time Windows installer |

Development and test tooling includes [pytest](https://pytest.org/) (MIT),
[pytest-asyncio](https://github.com/pytest-dev/pytest-asyncio) (Apache-2.0),
[Ruff](https://docs.astral.sh/ruff/) (MIT), and
[mypy](https://mypy-lang.org/) (MIT). Transitive runtime dependencies of the MCP
SDK, Typer, and HTTPX are recorded in the notices file and in the bundled
package metadata.

The Bridge does not include GEMO server code, ContextForge, Serpent, or their
source trees. It speaks the protocol documented in
[docs/PROTOCOL.md](docs/PROTOCOL.md) and is usable with any compatible gateway.

## License

MIT. See [LICENSE](LICENSE). By contributing, you agree that your contributions
are licensed under the same terms.
