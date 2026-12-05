#!/usr/bin/env python3
"""Validate release metadata and obvious secret hygiene for GEMO Bridge."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
PACKAGE_INIT = ROOT / "src" / "gemo_bridge" / "__init__.py"
INSTALLER_SCRIPT = ROOT / "installer" / "gemo-bridge.iss"

REQUIRED_FILES = (
    "README.md",
    "LICENSE",
    "pyproject.toml",
    "src/gemo_bridge/__init__.py",
    "src/gemo_bridge/main.py",
    "scripts/build.ps1",
    "scripts/verify_release.py",
    "installer/README.md",
    "installer/entrypoint.py",
    "installer/gemo-bridge.spec",
    "installer/gemo-bridge.iss",
    ".github/workflows/ci.yml",
    ".github/workflows/release.yml",
)

SECRET_PATTERNS = (
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("Slack token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("OpenAI-style API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b")),
    (
        "hard-coded credential",
        re.compile(
            r"(?i)\b(?:api[_-]?key|client[_-]?secret|secret[_-]?key|password|"
            r"access[_-]?token|auth[_-]?token|device[_-]?token|poll[_-]?secret)\b"
            r"\s*[:=]\s*[\"'][^\"'\s]{16,}[\"']"
        ),
    ),
)

SKIP_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "build",
        "dist",
        "Output",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".hypothesis",
        "node_modules",
    }
)
SKIP_SUFFIXES = frozenset(
    {
        ".7z",
        ".dll",
        ".dylib",
        ".exe",
        ".gif",
        ".gz",
        ".ico",
        ".jpeg",
        ".jpg",
        ".pdf",
        ".pdb",
        ".png",
        ".pyd",
        ".pyc",
        ".so",
        ".ttf",
        ".woff",
        ".woff2",
        ".zip",
    }
)
MAX_SCAN_BYTES = 2 * 1024 * 1024


def _read_project_version(path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    try:
        import tomllib
    except ModuleNotFoundError:
        project_table = re.search(r"(?ms)^\[project\]\s*$(.*?)(?=^\[|\Z)", raw)
        if project_table is None:
            raise ValueError("pyproject.toml has no [project] table") from None
        version_match = re.search(
            r'(?m)^\s*version\s*=\s*"([^"]+)"\s*(?:#.*)?$',
            project_table.group(1),
        )
        if version_match is None:
            raise ValueError("pyproject.toml [project] has no version") from None
        return version_match.group(1)

    try:
        document = tomllib.loads(raw)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"pyproject.toml is invalid TOML: {exc}") from exc
    version = document.get("project", {}).get("version")
    if not isinstance(version, str) or not version:
        raise ValueError("pyproject.toml [project] has no string version")
    return version


def _read_installer_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.search(r'^#define MyAppVersion "([^"]+)"\s*$', text, re.MULTILINE)
    if match is None:
        raise ValueError(f"{path}: no #define MyAppVersion")
    version = match.group(1)
    if not version:
        raise ValueError(f"{path}: empty MyAppVersion")
    return version


def _read_package_version(path: Path) -> str:
    module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in module.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue

        declares_version = any(isinstance(target, ast.Name) and target.id == "__version__" for target in targets)
        if not declares_version or node.value is None:
            continue

        try:
            value = ast.literal_eval(node.value)
        except (SyntaxError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}: __version__ must be a string literal") from exc
        if not isinstance(value, str) or not value:
            raise ValueError(f"{path}: __version__ must be a non-empty string")
        return value

    raise ValueError(f"{path}: no module-level __version__ assignment found")


def _iter_text_files() -> Iterator[Path]:
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue

        relative = path.relative_to(ROOT)
        if any(part in SKIP_DIRECTORIES for part in relative.parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                continue
            path.read_text(encoding="utf-8")
        except OSError:
            continue
        except UnicodeDecodeError:
            continue
        yield path


def _scan_for_secrets() -> tuple[list[str], int]:
    findings: list[str] = []
    scanned = 0
    for path in _iter_text_files():
        scanned += 1
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        relative = path.relative_to(ROOT)
        for line_number, line in enumerate(lines, start=1):
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(f"{relative}:{line_number}: possible {label}")
    return findings, scanned


def main() -> int:
    errors: list[str] = []
    print("GEMO Bridge release verification")
    print(f"Repository: {ROOT}")

    missing = [relative for relative in REQUIRED_FILES if not (ROOT / relative).is_file()]
    if missing:
        errors.extend(f"missing required file: {relative}" for relative in missing)
        print(f"[FAIL] Required files: {len(missing)} missing")
    else:
        print(f"[OK] Required files: {len(REQUIRED_FILES)} present")

    project_version: str | None = None
    package_version: str | None = None

    try:
        project_version = _read_project_version(PYPROJECT)
        print(f"[OK] pyproject version: {project_version}")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
        print(f"[FAIL] pyproject version: {exc}")

    try:
        package_version = _read_package_version(PACKAGE_INIT)
        print(f"[OK] package version:   {package_version}")
    except (OSError, SyntaxError, ValueError) as exc:
        errors.append(str(exc))
        print(f"[FAIL] package version: {exc}")

    installer_version: str | None = None
    try:
        installer_version = _read_installer_version(INSTALLER_SCRIPT)
        print(f"[OK] installer version: {installer_version}")
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
        print(f"[FAIL] installer version: {exc}")

    versions = {
        "pyproject.toml": project_version,
        "__init__.py": package_version,
        "gemo-bridge.iss": installer_version,
    }
    known = {name: value for name, value in versions.items() if value is not None}
    if len(set(known.values())) > 1:
        message = "version mismatch: " + ", ".join(f"{name}={value}" for name, value in known.items())
        errors.append(message)
        print(f"[FAIL] Version consistency: {message}")
    elif known:
        print("[OK] Version consistency")

    secret_findings, scanned = _scan_for_secrets()
    if secret_findings:
        errors.extend(secret_findings)
        print(f"[FAIL] Secret scan: {len(secret_findings)} possible finding(s) in {scanned} files")
    else:
        print(f"[OK] Secret scan: no obvious secrets in {scanned} files")

    if errors:
        print("\nFAIL: release verification failed")
        for error in errors:
            print(f"  - {error}")
        return 1

    print("\nPASS: release metadata, required files, and secret scan are valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
