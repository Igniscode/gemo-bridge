"""Best-effort PC hardware profile for recommendation presets.

The recommendation form asks for CPU/RAM/GPU/storage, which most users do not
know by heart. The Bridge runs on the user's PC, so it can read the values the
OS already exposes. This module never returns hostnames, usernames, serial
numbers, or full paths — only capacity numbers and a GPU model name.

Unknown values stay ``None``; we never guess RAM or VRAM. GPU *tier* is a
planning heuristic from the adapter name and is labelled as such in warnings.
"""
import json
import math
import os
import platform
import re
import shutil
import subprocess
from typing import Any, Literal

GpuTier = Literal["integrated", "entry", "mid", "high", "unknown"]
CpuTier = Literal["low", "entry", "mid", "high", "unknown"]

_GPU_RANK: dict[str, int] = {"integrated": 0, "entry": 1, "mid": 2, "high": 3}

_CPU_LOW = re.compile(
    r"celeron|pentium|atom|athlon|\bn(?:100|200|305|4000|4100|4500|5000|5095|5100|6000)\b",
    re.IGNORECASE,
)
_CPU_HIGH = re.compile(
    r"\bi[79]-\d|core\(tm\)\s*i[79]\b|ryzen\s*(?:7|9)|threadripper|xeon|epyc|"
    r"apple\s*m[1-4]\s*(?:pro|max|ultra)",
    re.IGNORECASE,
)
_CPU_MID = re.compile(
    r"\bi5-\d|core\(tm\)\s*i5\b|ryzen\s*5|ultra\s*[57]\b|apple\s*m[1-4]\b",
    re.IGNORECASE,
)
_CPU_ENTRY = re.compile(r"\bi3-\d|core\(tm\)\s*i3\b|ryzen\s*3|fx-", re.IGNORECASE)

_HIGH_GPU = re.compile(
    r"\b(?:rtx\s*)?(?:4090|4080|3090|3080)|"
    r"\b(?:rx\s*)?(?:7900\s*xtx|7900\s*xt|6950\s*xt|6900\s*xt)\b",
    re.IGNORECASE,
)
_MID_GPU = re.compile(
    r"\b(?:rtx\s*)?(?:4070|4060|3080\s*ti|3070|3060|2080|2070|2060)|"
    r"\b(?:rx\s*)?(?:6800|6750|6700|7600|6600)|"
    r"\barc\s*(?:a750|a770|b580)\b",
    re.IGNORECASE,
)
_ENTRY_GPU = re.compile(
    r"\b(?:rtx\s*)?(?:3050|2060\s*super)|"
    r"\b(?:gtx\s*)?(?:1660|1650|1060|1050)|"
    r"\b(?:rx\s*)?(?:6500|6400|5500)\b|"
    r"\bmx\s*(?:150|250|350|450|550)\b",
    re.IGNORECASE,
)
_INTEGRATED_GPU = re.compile(
    r"intel.*(?:uhd|iris|hd graphics|xe graphics)|"
    r"radeon(?:\(tm\))?\s*(?:graphics|vega)|"
    r"apple\s*m[1-4]|"
    r"microsoft basic display",
    re.IGNORECASE,
)


def infer_gpu_tier(name: str | None) -> GpuTier:
    """Adapter name → coarse planning tier. Unknown names stay unknown."""
    if not name:
        return "unknown"
    if _INTEGRATED_GPU.search(name):
        return "integrated"
    if _HIGH_GPU.search(name):
        return "high"
    if _MID_GPU.search(name):
        return "mid"
    if _ENTRY_GPU.search(name):
        return "entry"
    return "unknown"


def infer_cpu_tier(name: str | None, cores: int | None) -> CpuTier:
    """CPU model name first, core count only as a fallback.

    The tier is a planning heuristic (Celeron vs i5 vs Ryzen 7), not a
    benchmark. A 4-core Celeron and a 4-core i3 are not equivalent.
    """
    if name:
        if _CPU_LOW.search(name):
            return "low"
        if _CPU_HIGH.search(name):
            return "high"
        if _CPU_MID.search(name):
            return "mid"
        if _CPU_ENTRY.search(name):
            return "entry"
    if cores is None:
        return "unknown"
    if cores <= 2:
        return "low"
    if cores <= 4:
        return "entry"
    if cores <= 8:
        return "mid"
    return "high"


def _run(args: list[str], timeout: float = 8.0) -> str | None:
    """Run a fixed, non-user-controlled command. Failure means unknown."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if platform.system() == "Windows" else 0
    try:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _positive_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number <= 0 or math.isnan(number) or number == float("inf"):
        return None
    return number


def _bytes_to_gb(value: Any) -> float | None:
    number = _positive_number(value)
    if number is None:
        return None
    return round(number / (1024**3), 1)


def _nominal_ram_gb(value: Any) -> float | None:
    """OS reports 7.8GiB on an 8GB machine; show the nominal 8GB the user knows."""
    gb = _bytes_to_gb(value)
    return float(round(gb)) if gb is not None else None


def _gb_or_none(value: Any) -> float | None:
    number = _positive_number(value)
    return round(number, 1) if number is not None else None


def _read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def _pick_gpu(gpus: list[dict[str, Any]]) -> tuple[str | None, GpuTier]:
    """Prefer the strongest adapter when a laptop reports both iGPU and dGPU."""
    best_name: str | None = None
    best_tier: GpuTier = "unknown"
    for gpu in gpus:
        name = gpu.get("Name") or gpu.get("name") or gpu.get("_name")
        if not isinstance(name, str) or not name.strip():
            continue
        clean = name.strip()
        tier = infer_gpu_tier(clean)
        if best_name is None or _GPU_RANK.get(tier, -1) > _GPU_RANK.get(best_tier, -1):
            best_name, best_tier = clean, tier
    return best_name, best_tier


def _nvidia_smi() -> tuple[str | None, float | None]:
    """Exact VRAM when the NVIDIA driver CLI is available; no guessing otherwise."""
    out = _run(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
        timeout=5.0,
    )
    if not out:
        return None, None
    first = out.splitlines()[0]
    parts = [part.strip() for part in first.split(",")]
    if len(parts) < 2:
        return None, None
    name = parts[0] or None
    try:
        vram_gb = round(float(parts[1]) / 1024, 1)
    except ValueError:
        vram_gb = None
    return name, vram_gb if vram_gb and vram_gb > 0 else None


def _windows_profile_from(
    data: dict[str, Any], nvidia: tuple[str | None, float | None] | None = None
) -> dict[str, Any]:
    """Pure parser for the PowerShell payload (unit-testable)."""
    gpus_raw = data.get("gpus") or []
    if isinstance(gpus_raw, dict):
        gpus_raw = [gpus_raw]
    gpus = [item for item in gpus_raw if isinstance(item, dict)]
    gpu_name, gpu_tier = _pick_gpu(gpus)

    raw_cores = data.get("cpuCores")
    cpu_cores = int(raw_cores) if isinstance(raw_cores, int) and not isinstance(raw_cores, bool) else None
    cpu_name = data.get("cpuName") if isinstance(data.get("cpuName"), str) else None
    ram_gb = _nominal_ram_gb(data.get("ramBytes"))
    storage_gb = _bytes_to_gb(data.get("diskFree"))

    nvidia_name, nvidia_vram = nvidia or (None, None)
    if nvidia_name:
        gpu_name = nvidia_name
        gpu_tier = infer_gpu_tier(nvidia_name)

    return {
        "os": "windows",
        "cpuCores": cpu_cores,
        "cpuTier": infer_cpu_tier(cpu_name, cpu_cores),
        "cpuModel": cpu_name.strip()[:120] if cpu_name else None,
        "ramGb": ram_gb,
        "gpuName": gpu_name[:120] if gpu_name else None,
        "gpuTier": gpu_tier,
        "vramGb": nvidia_vram,
        "storageFreeGb": storage_gb,
        "source": "windows-cim" + ("+nvidia-smi" if nvidia_name else ""),
    }


def _windows_profile() -> dict[str, Any]:
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "$cpu=Get-CimInstance Win32_Processor|Select-Object -First 1;"
        "$cs=Get-CimInstance Win32_ComputerSystem;"
        "$gpus=@(Get-CimInstance Win32_VideoController|Select-Object Name);"
        "$disk=Get-CimInstance Win32_LogicalDisk -Filter \"DeviceID='$env:SystemDrive'\";"
        "[pscustomobject]@{cpuName=$cpu.Name;cpuCores=$cpu.NumberOfCores;"
        "ramBytes=$cs.TotalPhysicalMemory;gpus=$gpus;diskFree=$disk.FreeSpace}"
        "|ConvertTo-Json -Compress -Depth 4"
    )
    raw = _run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=10.0,
    )
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return _windows_profile_from(data, nvidia=_nvidia_smi())


def _parse_vram_text(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(GB|MB)", value, re.IGNORECASE)
    if not match:
        return None
    number = float(match.group(1))
    return round(number / 1024, 1) if match.group(2).upper() == "MB" else round(number, 1)


def _mac_profile() -> dict[str, Any]:
    cpu_name = _run(["sysctl", "-n", "machdep.cpu.brand_string"], timeout=4.0)
    cores_raw = _run(["sysctl", "-n", "hw.physicalcpu"], timeout=4.0)
    mem_raw = _run(["sysctl", "-n", "hw.memsize"], timeout=4.0)
    try:
        cpu_cores = int(cores_raw) if cores_raw else None
    except ValueError:
        cpu_cores = None
    try:
        ram_gb = _nominal_ram_gb(int(mem_raw)) if mem_raw else None
    except ValueError:
        ram_gb = None

    gpu_name: str | None = None
    vram_gb: float | None = None
    raw = _run(["system_profiler", "SPDisplaysDataType", "-json"], timeout=15.0)
    if raw:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        displays = data.get("SPDisplaysDataType") if isinstance(data, dict) else None
        first = displays[0] if isinstance(displays, list) and displays else None
        cards = first.get("spdisplays_ndrvs") if isinstance(first, dict) else None
        card = cards[0] if isinstance(cards, list) and cards else None
        if isinstance(card, dict):
            name = card.get("_name") or card.get("sppci_model")
            if isinstance(name, str) and name.strip():
                gpu_name = name.strip()
            vram_gb = _parse_vram_text(card.get("spdisplays_vram"))

    try:
        free_gb = _bytes_to_gb(shutil.disk_usage(os.path.expanduser("~")).free)
    except OSError:
        free_gb = None

    return {
        "os": "macos",
        "cpuCores": cpu_cores,
        "cpuTier": infer_cpu_tier(cpu_name, cpu_cores),
        "cpuModel": cpu_name[:120] if cpu_name else None,
        "ramGb": ram_gb,
        "gpuName": gpu_name[:120] if gpu_name else None,
        "gpuTier": infer_gpu_tier(gpu_name),
        "vramGb": vram_gb,
        "storageFreeGb": free_gb,
        "source": "sysctl+system_profiler",
    }


def _linux_profile() -> dict[str, Any]:
    cpu_name: str | None = None
    cpuinfo = _read_text("/proc/cpuinfo")
    if cpuinfo:
        match = re.search(r"^model name\s*:\s*(.+)$", cpuinfo, re.MULTILINE)
        if match:
            cpu_name = match.group(1).strip()

    cpu_cores = os.cpu_count()
    lscpu = _run(["lscpu", "-p=Core,Socket"], timeout=5.0)
    if lscpu:
        physical = {line.strip() for line in lscpu.splitlines() if line and not line.startswith("#")}
        if physical:
            cpu_cores = len(physical)

    ram_gb: float | None = None
    meminfo = _read_text("/proc/meminfo")
    if meminfo:
        match = re.search(r"^MemTotal:\s*(\d+)\s*kB", meminfo, re.MULTILINE)
        if match:
            ram_gb = _nominal_ram_gb(int(match.group(1)) * 1024)

    gpu_name: str | None = None
    nvidia_name, nvidia_vram = _nvidia_smi()
    if nvidia_name:
        gpu_name = nvidia_name
    else:
        lspci = _run(["lspci"], timeout=5.0)
        if lspci:
            for line in lspci.splitlines():
                if re.search(r"vga|3d controller|display controller", line, re.IGNORECASE):
                    gpu_name = line.split(": ", 1)[-1].strip()
                    break

    try:
        free_gb = _bytes_to_gb(shutil.disk_usage("/").free)
    except OSError:
        free_gb = None

    return {
        "os": "linux",
        "cpuCores": cpu_cores,
        "cpuTier": infer_cpu_tier(cpu_name, cpu_cores),
        "cpuModel": cpu_name[:120] if cpu_name else None,
        "ramGb": ram_gb,
        "gpuName": gpu_name[:120] if gpu_name else None,
        "gpuTier": infer_gpu_tier(gpu_name),
        "vramGb": nvidia_vram,
        "storageFreeGb": free_gb,
        "source": "procfs+" + ("nvidia-smi" if nvidia_name else "lspci"),
    }


def collect_system_profile() -> dict[str, Any]:
    """Return capacity numbers only; missing values are explicit None."""
    system = platform.system()
    try:
        if system == "Windows":
            profile = _windows_profile()
        elif system == "Darwin":
            profile = _mac_profile()
        elif system == "Linux":
            profile = _linux_profile()
        else:
            profile = {}
    except Exception:  # noqa: BLE001 - detection is optional, never fail the Bridge
        profile = {}

    profile.setdefault("os", {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(system, "unknown"))
    if profile.get("cpuCores") is None:
        profile["cpuCores"] = os.cpu_count()
    profile.setdefault("cpuTier", infer_cpu_tier(profile.get("cpuModel"), profile.get("cpuCores")))
    profile.setdefault("cpuModel", None)
    profile.setdefault("ramGb", None)
    profile.setdefault("gpuName", None)
    profile.setdefault("vramGb", None)
    if profile.get("storageFreeGb") is None:
        try:
            profile["storageFreeGb"] = _bytes_to_gb(shutil.disk_usage(os.path.abspath(os.sep)).free)
        except OSError:
            profile["storageFreeGb"] = None
    profile.setdefault("source", "unavailable")
    tier = profile.get("gpuTier")
    profile["gpuTier"] = tier if tier in _GPU_RANK or tier == "unknown" else infer_gpu_tier(profile.get("gpuName"))

    warnings: list[str] = []
    if profile.get("cpuModel") and profile.get("cpuTier") != "unknown":
        warnings.append("CPU 등급은 모델명과 코어 수로 추정했습니다. 실제 성능과 다를 수 있어요.")
    if profile.get("gpuName") and profile.get("gpuTier") != "unknown":
        warnings.append("GPU 등급은 장치 이름으로 추정했습니다. 실제 성능과 다를 수 있어요.")
    if profile.get("gpuName") and profile.get("vramGb") is None:
        warnings.append("VRAM을 자동으로 확인하지 못했습니다. 필요하면 직접 입력하세요.")
    if not profile.get("ramGb") or not profile.get("cpuCores"):
        warnings.append("일부 사양을 읽지 못했습니다. 남은 값은 직접 입력해 주세요.")
    profile["warnings"] = warnings
    return profile
