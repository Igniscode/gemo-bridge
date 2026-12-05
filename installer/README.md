# GEMO Bridge Windows packaging

This directory contains the Windows executable and installer inputs for the
`gemo-bridge` CLI.

## Prerequisites

- Python 3.10 or newer (3.12 is used by CI and release builds)
- PyInstaller 6.11 or newer
- Inno Setup 6.3 or newer (required for `{autopf}` and `x64compatible`)

The release build is a 64-bit onedir application. It is not a Windows service
and does not add scheduled tasks, services, or background startup entries.

## Build

From the repository root in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

The script creates `.venv`, installs `.[dev]`, runs the tests, validates release
metadata, builds the onedir executable, and runs the installer compiler when
`ISCC.exe` is available.

Manual equivalent:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\verify_release.py
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean installer\gemo-bridge.spec
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" installer\gemo-bridge.iss
```

Outputs:

- `dist\gemo-bridge\gemo-bridge.exe` and its onedir support files
- `installer\Output\GEMO-Bridge-Setup-0.1.0.exe`

Smoke-test the executable without touching a gateway:

```powershell
.\dist\gemo-bridge\gemo-bridge.exe --help
```

## Installer behavior

- Default install directory: `{autopf}\GEMO Bridge`
- Installs the complete onedir payload, including `_internal`
- Creates a Start Menu shortcut under `Programs\GEMO Bridge`
- Adds the application directory to the system `PATH` only when the optional
  "Add GEMO Bridge to the system PATH" task is selected
- Removes that PATH entry during uninstall
- Requires elevation for the installation only; no service is installed

## Code signing is required before public distribution

Builds from this script are unsigned. Windows SmartScreen may warn users, and
unsigned binaries must not be published as an official release.

Before public distribution:

1. Obtain a trusted Authenticode code-signing certificate.
2. Sign `dist\gemo-bridge\gemo-bridge.exe` and every shipped DLL as appropriate.
3. Sign `installer\Output\GEMO-Bridge-Setup-0.1.0.exe`.
4. Use SHA-256 with a trusted timestamp service.
5. Verify signatures with `signtool verify /pa /all <file>`.

The release workflow contains commented placeholders for certificate secrets.
Do not commit a certificate, PFX, password, thumbprint, or private key to the
repository. Prefer an ephemeral CI signing service or a hardware-backed key.

## Verification

`scripts\verify_release.py` checks version consistency between `pyproject.toml`
and `src\gemo_bridge\__init__.py`, required release files, and obvious
committed-secret patterns. It prints `PASS` only when all checks succeed.
