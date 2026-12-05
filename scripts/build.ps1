#Requires -Version 5.1
<#
.SYNOPSIS
    Build the GEMO Bridge executable and, when available, the Windows installer.

.DESCRIPTION
    Creates a local virtual environment, installs the project with development
    dependencies, runs tests and release checks, builds the PyInstaller onedir
    payload, and optionally invokes Inno Setup.

.PARAMETER Python
    Python executable used to create the virtual environment. Defaults to
    "python" from PATH.

.PARAMETER SkipTests
    Skip pytest. Intended only for local packaging experiments.

.PARAMETER SkipInstaller
    Build only the PyInstaller payload and skip Inno Setup.

.PARAMETER RequireInstaller
    Fail when ISCC.exe is not available instead of skipping the installer.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1 -RequireInstaller
#>
[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$SkipTests,
    [switch]$SkipInstaller,
    [switch]$RequireInstaller
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($SkipInstaller -and $RequireInstaller) {
    throw "SkipInstaller and RequireInstaller cannot be used together."
}

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$DistDir = Join-Path $ProjectRoot "dist"
$InstallerOutput = Join-Path $ProjectRoot "installer\Output"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)]
        [scriptblock]$Command,

        [Parameter(Mandatory = $true)]
        [string]$Description
    )

    Write-Host "==> $Description"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Description failed with exit code $LASTEXITCODE"
    }
}

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Invoke-Checked {
        & $Python -m venv $VenvDir
    } "Creating virtual environment in .venv"
}

Invoke-Checked {
    & $VenvPython -m pip install --upgrade pip
} "Upgrading pip"

Invoke-Checked {
    & $VenvPython -m pip install -e ".[dev]"
} "Installing project with development dependencies"

if (-not $SkipTests) {
    Invoke-Checked {
        & $VenvPython -m pytest -q
    } "Running tests"
}

Invoke-Checked {
    & $VenvPython scripts/verify_release.py
} "Verifying release metadata and required files"

foreach ($GeneratedPath in @($DistDir, $InstallerOutput)) {
    if (Test-Path -LiteralPath $GeneratedPath) {
        Write-Host "==> Removing previous output: $GeneratedPath"
        Remove-Item -LiteralPath $GeneratedPath -Recurse -Force
    }
}

Invoke-Checked {
    & $VenvPython -m PyInstaller --noconfirm --clean installer/gemo-bridge.spec
} "Building GEMO Bridge with PyInstaller"

$BuiltExe = Join-Path $DistDir "gemo-bridge\gemo-bridge.exe"
if (-not (Test-Path -LiteralPath $BuiltExe)) {
    throw "PyInstaller did not produce $BuiltExe"
}

if ($SkipInstaller) {
    Write-Host "==> Installer build skipped (-SkipInstaller)"
}
else {
    $IsccCandidates = @()
    if (${env:ProgramFiles(x86)}) {
        $IsccCandidates += Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
    }
    if ($env:ProgramFiles) {
        $IsccCandidates += Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"
    }
    if ($env:LOCALAPPDATA) {
        $IsccCandidates += Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"
    }

    $IsccCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($null -ne $IsccCommand) {
        $IsccCandidates += $IsccCommand.Source
    }

    $Iscc = $IsccCandidates |
        Where-Object { Test-Path -LiteralPath $_ } |
        Select-Object -First 1

    if ($null -eq $Iscc) {
        if ($RequireInstaller) {
            throw "ISCC.exe was not found. Install Inno Setup 6.3 or newer, or pass -SkipInstaller."
        }
        Write-Warning "ISCC.exe was not found; skipping installer. Install Inno Setup 6.3+ to produce the installer."
    }
    else {
        Invoke-Checked {
            & $Iscc "installer\gemo-bridge.iss"
        } "Building installer with Inno Setup"

        $InstallerExe = Get-ChildItem -LiteralPath $InstallerOutput -Filter "*.exe" -File |
            Select-Object -First 1
        if ($null -eq $InstallerExe) {
            throw "Inno Setup completed without producing an installer in $InstallerOutput"
        }
    }
}

Write-Host ""
Write-Host "Build complete."
Write-Host "  Executable: $BuiltExe"
if (-not $SkipInstaller -and (Test-Path -LiteralPath $InstallerOutput)) {
    $BuiltInstaller = Get-ChildItem -LiteralPath $InstallerOutput -Filter "*.exe" -File |
        Select-Object -First 1
    if ($null -ne $BuiltInstaller) {
        Write-Host "  Installer:  $($BuiltInstaller.FullName)"
    }
}
