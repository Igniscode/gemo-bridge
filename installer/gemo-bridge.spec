# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir build for the GEMO Bridge Windows executable."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve().parent
SRC_DIR = PROJECT_ROOT / "src"
ENTRYPOINT = PROJECT_ROOT / "installer" / "entrypoint.py"

# The MCP and websockets packages use dynamic module loading. Collect their
# submodules so client transports and protocol backends survive freezing.
hiddenimports = sorted(
    set(
        collect_submodules("mcp")
        + collect_submodules("websockets")
        + [
            "anyio",
            "click",
            "httpcore",
            "httpx",
            "typer",
        ]
    )
)

# Development/test tooling is installed in the build venv but must not ship in
# the user-facing executable.
DEV_ONLY_EXCLUDES = [
    "mypy",
    "mypy_extensions",
    "pytest",
    "pytest_asyncio",
    "_pytest",
    "ruff",
    "PyInstaller",
    "setuptools",
    "pkg_resources",
    "pip",
    "wheel",
]

a = Analysis(
    [str(ENTRYPOINT)],
    pathex=[str(SRC_DIR)],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=DEV_ONLY_EXCLUDES,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="gemo-bridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="gemo-bridge",
)
