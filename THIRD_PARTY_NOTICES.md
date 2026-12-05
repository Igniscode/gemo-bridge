# Third-Party Notices

GEMO Bridge is licensed under the MIT License; see [LICENSE](LICENSE). It uses
or invokes the third-party software listed below. This file is a summary of the
licenses and obligations, not legal advice and not a replacement for the
upstream license texts.

**License texts must be preserved.** Source and binary distributions, including
PyInstaller bundles and installer payloads, must ship the applicable upstream
license and notice files. Do not remove copyright, license, or notice text from
vendored code or bundled binaries. Run a license review before any public
binary release.

## Runtime dependencies

| Component | Version constraint | License | Use |
| --- | --- | --- | --- |
| Python | 3.10 or newer | PSF-2.0 | Runtime interpreter |
| mcp (official Python SDK) | >=1.2 | MIT | MCP client over stdio and Streamable HTTP |
| typer | >=0.14 | MIT | CLI command definitions |
| websockets | >=14 | BSD-3-Clause | Outbound WSS client |
| httpx | >=0.28 | BSD-3-Clause | Pairing and asset-transfer HTTP client |
| rclone | User-installed; any recent release | MIT | Local storage CLI, invoked through the minimal Bridge wrapper |

### rclone

The Bridge contains a vendored, minimal CLI wrapper that validates paths and
invokes the user-installed rclone CLI with fixed subcommands. rclone itself is
MIT-licensed. It is not bundled by default. If a distribution bundles rclone, it
must include rclone's `LICENSE` and any notices required by that distribution.
The Bridge does not expose rclone's remote-control API or arbitrary flags to the
gateway.

## Development and test dependencies

| Component | Version constraint | License | Use |
| --- | --- | --- | --- |
| pytest | >=8.3 | MIT | Test runner |
| pytest-asyncio | >=0.24 | Apache-2.0 | Async test support |
| ruff | >=0.8 | MIT | Linting and formatting checks |
| mypy | >=1.13 | MIT | Static type checking |

Development-only dependencies are not part of the runtime distribution. Any
additional transitive or test-only dependency added to the project must be
recorded here and in the lock file with its license.

## Build and release tooling

| Component | Version | License | Use |
| --- | --- | --- | --- |
| PyInstaller | Pinned by the release build | GPL-2.0-or-later with bootloader exception | Freeze the Windows CLI into a standalone executable |
| Inno Setup | Pinned by the installer build | Inno Setup License (freeware) | Build the Windows installer |

### PyInstaller

PyInstaller is GPL-2.0-or-later. Its bootloader exception permits distributing
bundled applications under their own license terms, provided the exception's
conditions are met and the PyInstaller license/notice is preserved. GEMO Bridge
itself remains MIT-licensed. Confirm the exception and notice requirements for
the exact PyInstaller version used by the release build.

### Inno Setup

Inno Setup is freeware under the Inno Setup License. Modifications and
redistributions of Inno Setup itself are subject to that license. Preserve the
Inno Setup license text in the build/release materials. The generated installer
for GEMO Bridge does not change the licensing of GEMO Bridge source code.

## Python

Python is distributed under the Python Software Foundation License Version 2
(PSF-2.0). A bundled Python runtime must include the PSF license and any
notices required by the Python distribution used. The release build should pin
and record the exact Python version.

## Distribution checklist

Before publishing a source archive, wheel, executable, or installer:

1. Include [LICENSE](LICENSE) for GEMO Bridge.
2. Include the upstream license and notice files for every bundled dependency,
   including Python, MCP SDK, typer, websockets, httpx, PyInstaller, and Inno
   Setup runtime components.
3. If rclone is bundled, include its MIT license and notices.
4. Do not rely on this summary as the complete license text.
5. Re-run the check whenever a dependency or version changes.
