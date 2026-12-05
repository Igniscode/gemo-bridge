# Installation

GEMO Bridge 0.1.0 is an alpha source distribution. The repository contains
unsigned PyInstaller and Inno Setup build inputs for a Windows installer, but
**no signed installer has been published**. Unsigned builds are development
artifacts and must not be presented as official releases. Do not download or run
an unsigned binary that claims to be GEMO Bridge.

## Requirements

- Windows 10/11 x64 for the supported installer target.
- Python 3.10 or newer when installing from source. CI uses Python 3.12.
- A GEMO-compatible gateway URL that implements protocol v1.
- rclone on `PATH` (or an absolute `rclone.binary` in the config) only if remote
  storage is used.
- Any local MCP servers you approve, installed and configured separately.
- Outbound HTTPS/WSS access to the gateway. No inbound port is required or
  opened.

## Install from source (0.1.x)

```powershell
git clone https://github.com/Igniscode/gemo-bridge.git
cd gemo-bridge

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .

gemo-bridge --help
gemo-bridge status
```

For development dependencies (pytest, ruff, mypy, PyInstaller):

```powershell
python -m pip install -e ".[dev]"
```

The console script is installed into the virtual environment. Activate the
environment in each new shell, or call the executable by its full path. There
is no Windows service, tray icon, or auto-start entry in 0.1.0.

## Build a local Windows executable and unsigned installer

The repository can build a PyInstaller onedir executable and a local Inno Setup
installer for testing. This does **not** create a signed or publishable release.

Prerequisites:

- Python 3.10 or newer (3.12 is used by CI);
- PyInstaller 6.11 or newer (installed by `.[dev]`);
- Inno Setup 6.3 or newer, if you want the installer. Inno Setup 6.3 is required
  for the `{autopf}` and `x64compatible` directives used by the script.

From the repository root in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

The script creates `.venv`, installs `.[dev]`, runs tests, runs the release
metadata check, builds the onedir payload, and invokes `ISCC.exe` when Inno
Setup is available. Useful switches:

```powershell
# Build only the executable, skipping Inno Setup
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1 -SkipInstaller

# Fail if Inno Setup is missing instead of skipping it
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1 -RequireInstaller
```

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

- `dist\gemo-bridge\gemo-bridge.exe` and its onedir support files;
- `installer\Output\GEMO-Bridge-Setup-0.1.0.exe` (unsigned).

Smoke-test the executable without contacting a gateway:

```powershell
.\dist\gemo-bridge\gemo-bridge.exe --help
.\dist\gemo-bridge\gemo-bridge.exe status
```

### Local installer behavior

The 0.1.0 Inno Setup script:

- installs to `{autopf}\GEMO Bridge`, normally `C:\Program Files\GEMO Bridge`;
- requires administrator elevation for installation;
- installs the complete PyInstaller onedir payload, including `_internal`;
- creates a Start Menu shortcut under `Programs\GEMO Bridge`;
- offers an unchecked **Add GEMO Bridge to the system PATH** task. The Inno
  Setup task identifier is `modifypath`;
- adds the install directory to the system PATH only when that task is selected;
- removes that PATH entry during uninstall;
- installs no service, scheduled task, or background startup entry.

The installer does not create or modify local MCP server entries, rclone
remotes, gateway projects, or device approvals. Those remain explicit local and
web actions.

### Signing is required before public distribution

Builds from this repository are unsigned. Windows SmartScreen may warn users
about them. Before any public distribution:

1. Obtain a trusted Authenticode code-signing certificate.
2. Sign `dist\gemo-bridge\gemo-bridge.exe` and every shipped DLL as
   appropriate.
3. Sign `installer\Output\GEMO-Bridge-Setup-0.1.0.exe`.
4. Use SHA-256 with a trusted timestamp service.
5. Verify with `signtool verify /pa /all <file>`.

Do not commit a certificate, PFX file, password, thumbprint, or private key.
The release workflow contains signing placeholders only; signing is not enabled
in 0.1.0.

## Planned signed public installer (0.2)

The 0.2 release is planned to publish a signed Windows installer on GitHub
Releases together with a SHA-256 checksum. Until then, the GitHub Releases page
is a placeholder:

<https://github.com/Igniscode/gemo-bridge/releases>

### Verify before running

1. Download only from the official GitHub Releases page.
2. Verify the Authenticode signature in PowerShell:

   ```powershell
   Get-AuthenticodeSignature .\GEMO-Bridge-Setup-0.2.0.exe | Format-List
   ```

   `Status` must be `Valid`, and the signer must be the expected GEMO
   publisher. A signed installer with an unexpected signer is not trusted.

3. Verify the published SHA-256 checksum:

   ```powershell
   Get-FileHash .\GEMO-Bridge-Setup-0.2.0.exe -Algorithm SHA256
   ```

4. Compare the hash with the release notes. Do not continue if either check
   fails.

### Interactive flow

The current 0.1.0 installer and the planned signed 0.2 release use the same
basic Inno Setup flow:

1. Welcome and install-location page (`C:\Program Files\GEMO Bridge` unless
   changed).
2. Additional tasks page with **Add GEMO Bridge to the system PATH**. This task
   is unchecked by default.
3. Ready-to-install summary, progress, and finish page.

The current script has no license page, no rclone detection, and no automatic
pairing launch; those are not claimed as installer features. The user runs
`gemo-bridge pair` explicitly after installation. The 0.2 release adds code
signing and published checksums; check the release notes for any flow changes.

### Silent install (Inno Setup)

Standard Inno Setup flags may be used with the generated installer:

```powershell
GEMO-Bridge-Setup-0.2.0.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART `
  /DIR="C:\Program Files\GEMO Bridge" `
  /TASKS="modifypath" `
  /LOG="%TEMP%\gemo-bridge-install.log"
```

- `/VERYSILENT` suppresses the wizard and progress window.
- `/SUPPRESSMSGBOXES` suppresses message boxes; combine with `/NORESTART`.
- `/NORESTART` prevents an automatic restart.
- `/DIR="..."` sets the install directory.
- `/TASKS="modifypath"` selects the optional system PATH task. This is the
  current task identifier in `installer/gemo-bridge.iss`; confirm it in the
  release notes before relying on it.
- `/LOG="..."` writes an installer log for troubleshooting.
- `/SILENT` can be used instead of `/VERYSILENT` to show progress without
  requiring input.

These flags require administrator elevation because the current installer is
per-machine and can write a system PATH entry. Do not use silent flags to bypass
signature or checksum verification.

### First run after install

Pairing is the same command as the source install:

```powershell
gemo-bridge pair --server https://gateway.example.com --out "$env:APPDATA\GEMO\Bridge\device.json"
```

Approve the displayed code in the gateway's web UI. The CLI keeps the poll
secret in memory and never prints it or the device token. Then run the Bridge
with the same device path:

```powershell
gemo-bridge run `
  --server https://gateway.example.com `
  --config "$env:APPDATA\GEMO\Bridge\bridge.json" `
  --device "$env:APPDATA\GEMO\Bridge\device.json" `
  --mounts '{"assets":"C:/GEMO/assets"}'
```

The directories must already exist and be writable. No current installer
creates the per-user config directory automatically: create it yourself or use
another private directory. A future release may standardize this path; check
the release notes before relying on it.

## Device token file location

There is no fixed installation-wide token path in 0.1.0.

- The `pair` command's default is `.gemo-device.json` in the current working
  directory.
- `--out` selects another path. Use the same path for `run --device`.
- Recommended private location:
  `%APPDATA%\GEMO\Bridge\device.json` (for example,
  `C:\Users\<you>\AppData\Roaming\GEMO\Bridge\device.json`).
- No current installer creates or standardizes this path. If a future installer
  does, the location will be documented in its release notes. Until then, the
  path is a user choice, not an installer guarantee.
- Do not store the token in the repository, a synced folder, a shared drive, or
  `Program Files`. Do not put it in a config file that is committed or shared.

`gemo-bridge status --device <path>` prints the Bridge version/protocol and
whether the file exists, without printing the token. The token file is written
with a best-effort `0600` mode. On Windows this does not enforce an ACL; protect
the parent directory and see [SECURITY.md](../SECURITY.md). An OS credential
store is planned for 0.3.

## Upgrade

### Source install

```powershell
git pull
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
gemo-bridge status
```

Re-run the checks if you are developing. Existing device tokens and local
configs are not modified by the package install, but a protocol or config
format change can require a re-pair or config update. Read
[CHANGELOG.md](../CHANGELOG.md) before upgrading.

### Installer upgrade

The Inno Setup `AppId` is stable, so a newer installer replaces the existing
installation rather than creating a second one. The current installer does not
manage user configuration or the device token, so those files are not removed
by an upgrade. Before upgrading:

1. Stop the running Bridge.
2. Back up the config and token files to a private location.
3. Verify the new installer signature and checksum, once signed releases exist.
4. Close other applications if prompted; the installer requests application
   closure.
5. Run the new installer.
6. Start the Bridge and confirm the gateway sees the device online.
7. If the protocol or token is rejected, revoke the old device in the gateway
   and pair again.

Do not downgrade by copying an old executable over a new installation. Remove
the installation and reinstall the intended version instead.

## Uninstall

### Source install

Deactivate and remove the virtual environment. The token and config files are
not removed automatically because they are user data:

```powershell
deactivate
Remove-Item -Recurse -Force .\.venv
```

### Installer uninstall

Use **Settings > Apps > Installed apps > GEMO Bridge > Uninstall**, or run the
generated uninstaller:

```powershell
"C:\Program Files\GEMO Bridge\unins000.exe" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
```

The uninstaller removes program files, the Start Menu shortcut, and the system
PATH entry added by the installer. It does not delete user config or device
tokens. Revoke the device in the gateway if you no longer intend to use it, then
remove the token/config files deliberately from their private location.

## Troubleshooting

### `rclone` is not found

Symptoms: startup succeeds but storage requests fail, or the error code is
`RCLONE_MISSING`.

- Install rclone from <https://rclone.org/downloads/>.
- Confirm `rclone version` works in the same shell that starts the Bridge.
- If rclone is not on PATH, set an absolute path in the config:

  ```json
  {"rclone":{"binary":"C:/Tools/rclone/rclone.exe"}}
  ```

- Confirm the remote exists and is configured: `rclone listremotes`, then
  `rclone lsd <remote>:`.
- Use `rclone.configPath` if the Bridge should read a config file other than
  rclone's default.
- The Bridge does not download, install, or configure rclone for you.

### A local MCP child fails to start

Symptoms: `run` exits during startup with an MCP/initialization error, or a tool
later returns `TOOL_FAILURE`.

- Run the configured executable and argv manually in the same working directory.
  Most MCP stdio servers print an error and exit if their own dependencies are
  missing.
- Check `cwd`. A relative path in `argv` is resolved from that directory, not
  from the Bridge's directory.
- Check `envAllowlist`. If the child needs `PATH`, `SYSTEMROOT`, `TEMP`, or a
  vendor-specific variable, list it explicitly. An empty allowlist is not a
  reliable isolation setting in the current SDK path.
- For a loopback HTTP server, confirm the URL is `http://127.0.0.1:<port>/...`
  or another approved loopback host, and that the local service is running.
- The Bridge starts all approved servers at launch. One broken approved server
  aborts startup; remove or fix it before retrying.
- Tool lists are cached at startup. Restart the Bridge after adding a tool.

### Installer or executable problems

- The current installer requires administrator elevation because it can write
  a system PATH entry. Use an elevated terminal for silent installs.
- If `gemo-bridge` is not found after install, open a new terminal. The PATH
  task is unchecked by default; re-run the installer and select it, or call the
  installed executable by its full path.
- If `ISCC.exe` is not found during a local build, install Inno Setup 6.3 or
  newer and put it under `Program Files (x86)\Inno Setup 6`, or use
  `-SkipInstaller` to build only the executable.
- If Windows SmartScreen warns about a locally built unsigned installer, do not
  publish or redistribute it. For a downloaded installer, do not bypass the
  warning; verify the official signature and checksum once a signed release
  exists.
- The installer requests application closure. Stop a running Bridge before
  upgrading to avoid a locked executable file.

### TLS, proxy, or connection errors

- Production gateways must be reached through `https://`, which becomes
  `wss://`. Do not use `http://` for a remote gateway.
- TLS certificate errors usually mean an untrusted corporate interception
  certificate, an expired certificate, or a hostname mismatch. Fix the trust
  chain rather than disabling verification. The Bridge does not expose an
  insecure TLS switch.
- If your network requires a proxy, configure the standard proxy environment
  variables for your shell and confirm the proxy allows WebSocket upgrade
  traffic to the gateway. A proxy that only allows plain HTTPS requests may
  block WSS.
- Allow outbound TCP 443 to the gateway. No inbound firewall rule is needed.
- Close code `4401` means the device token was rejected or revoked. Pair again
  or restore the correct token file.
- Close code `4400` means no protocol version overlap. Check that the Bridge and
  gateway both support protocol v1.
- A pairing timeout after five minutes means the code was not approved in time.
  Start a new pairing; codes are short-lived.

### The token file is rejected or missing

- Confirm `--device` points at the same file that `pair --out` wrote.
- The file must be JSON with a non-empty `device_token` string.
- Confirm the file is readable by your user. Do not broaden permissions to
  `Everyone`.
- If the token was rotated or the device was revoked, pair again. Do not copy a
  token between machines.
- `gemo-bridge status --device <path>` reports existence without revealing the
  token; it is not a live connectivity check.

### `--mounts` is rejected

`--mounts` must be a JSON object mapping string mount IDs to existing local
directory paths, for example:

```text
{"local-mount-uuid":"C:/GEMO/assets"}
```

Use forward slashes or escaped backslashes. The directory must exist and be a
directory, not a file. The mount ID must also be approved in the gateway for the
device/project. Shell quoting differs between PowerShell, cmd.exe, and Git Bash;
if the JSON is mangled, quote it for your shell or use a wrapper script.

### Logs

The Bridge prints connection and error messages to the terminal. It does not
write a persistent log file in 0.1.0 and does not print the poll secret or
device token. When sharing a terminal excerpt, remove gateway URLs if private,
authorization data, grants, remote paths, and any personal file names.
