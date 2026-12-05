# Contributing to GEMO Bridge

Thanks for helping improve GEMO Bridge. This project is an alpha local CLI with
a security-sensitive boundary: it runs processes and writes files on a user's
PC. Keep changes small, explicit, and testable.

By contributing, you agree that your contributions are licensed under the MIT
License in [LICENSE](LICENSE).

## Development setup

Requirements:

- Python 3.10 or newer;
- Git;
- rclone only if you are testing remote storage (optional for most changes);
- a local MCP server executable only if you are testing stdio integration.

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
```

## Checks before opening a pull request

Run all of these from the repository root:

```bash
python -m ruff check .
python -m mypy src
python -m pytest
python scripts/verify_release.py
```

Guidelines:

- Add or update tests for behavior changes. A test that only exercises a mock
  must say so; do not present mock coverage as live-provider or installer
  verification.
- Do not delete, skip, or weaken tests to make a change pass. If a test cannot
  run in your environment, report it as `NOT_RUN` with the reason.
- Keep type annotations and make `mypy` clean for changed code.
- Prefer the standard library and existing dependencies. Adding a runtime
  dependency requires a license check and an update to
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Keep async I/O non-blocking. Do not run user-controlled commands through a
  shell.
- Preserve local approval checks: executable, argv, cwd, environment allowlist,
  approved tools, mount roots, and rclone mount keys must remain local-only and
  revalidated at use.
- Do not add telemetry, analytics, auto-update, or cloud-controlled process
  execution without an explicit design and security review.

## Branch and pull request expectations

- Fork the repository and create a topic branch, for example
  `fix/storage-path-check` or `docs/installer-flags`.
- Keep one logical change per pull request. Do not mix refactors, formatting
  churn, and feature work.
- Write a clear description: problem, approach, security impact, test commands,
  and actual results. Link the relevant issue or task card.
- Note user-visible or protocol-visible changes. Any protocol change must update
  [docs/PROTOCOL.md](docs/PROTOCOL.md) and explain version negotiation and
  backward compatibility.
- Do not commit generated caches, virtual environments, build outputs, installer
  binaries, or device token files.
- Maintainers may ask for a smaller change or additional tests before merging.

## Secrets and fixtures

- Never commit real device tokens, pairing codes, `pollSecret` values, OAuth
  tokens, API keys, rclone configs, signed URLs, or credentials.
- Never use real user files, personal directories, hostnames, usernames, or
  serial numbers in tests, screenshots, issues, or logs.
- Use obviously fake placeholders such as `example-token`, `example.com`, and
  `C:/path/to/...`. Isolate fixtures and label them as fixtures.
- If you find a secret in the repository or logs, do not repeat it in a public
  issue. Report it through the private channel in [SECURITY.md](SECURITY.md)
  and revoke the secret.

## Installer changes require a Windows test

Changes under `installer/`, build scripts that produce an installer, PATH
registration, uninstall behavior, upgrade behavior, or code-signing metadata
must be tested on Windows before merging. At minimum, record:

- the exact Windows version and architecture;
- the installer build command and version;
- interactive install, silent install, PATH availability in a new shell, and
  uninstall;
- upgrade over an existing installation;
- whether user configuration and the device token survive install, upgrade, and
  uninstall as documented;
- Authenticode signature and SHA-256 verification, if a signed artifact is
  being tested.

If Windows testing was not performed, say so and mark the pull request as
`NOT_RUN` for that gate. An installer change is not complete based on Linux CI
or a dry-run alone.

## Reporting bugs and security issues

- Functional bugs and documentation fixes: open a GitHub issue with version,
  platform, reproduction steps, expected result, and sanitized logs.
- Security vulnerabilities: follow [SECURITY.md](SECURITY.md). Do not open a
  public issue with exploit details.

## Community standards

Participation is governed by [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
