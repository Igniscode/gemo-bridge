"""Bridge system-profile parser: tiers and capacity values, no identifiers."""
from gemo_bridge.system_info import (
    _parse_vram_text,
    _windows_profile_from,
    infer_cpu_tier,
    infer_gpu_tier,
)


def test_gpu_tier_from_adapter_name() -> None:
    assert infer_gpu_tier("NVIDIA GeForce RTX 4090") == "high"
    assert infer_gpu_tier("NVIDIA GeForce RTX 3060 Laptop GPU") == "mid"
    assert infer_gpu_tier("NVIDIA GeForce GTX 1650") == "entry"
    assert infer_gpu_tier("Intel(R) UHD Graphics 620") == "integrated"
    assert infer_gpu_tier("AMD Radeon(TM) Graphics") == "integrated"
    assert infer_gpu_tier("Apple M2 Pro") == "integrated"
    assert infer_gpu_tier("Some Future GPU") == "unknown"
    assert infer_gpu_tier(None) == "unknown"


def test_cpu_tier_uses_model_name_before_core_count() -> None:
    assert infer_cpu_tier("Intel(R) Celeron(R) N5100 @ 1.10GHz", 4) == "low"
    assert infer_cpu_tier("Intel(R) Core(TM) i3-4340 CPU @ 3.60GHz", 2) == "entry"
    assert infer_cpu_tier("12th Gen Intel(R) Core(TM) i5-12400", 6) == "mid"
    assert infer_cpu_tier("Intel(R) Core(TM) i7-12700K", 12) == "high"
    assert infer_cpu_tier("AMD Ryzen 7 5800X 8-Core Processor", 8) == "high"
    assert infer_cpu_tier("Apple M2 Pro", 10) == "high"
    # 모델을 모르면 코어 수로만 보수적으로 추정한다.
    assert infer_cpu_tier(None, 2) == "low"
    assert infer_cpu_tier(None, 4) == "entry"
    assert infer_cpu_tier(None, 8) == "mid"
    assert infer_cpu_tier(None, 16) == "high"
    assert infer_cpu_tier(None, None) == "unknown"


def test_windows_payload_includes_cpu_tier() -> None:
    profile = _windows_profile_from(
        {"cpuName": "Intel(R) Celeron(R) N5100 @ 1.10GHz", "cpuCores": 4, "ramBytes": 8 * 1024**3}
    )
    assert profile["cpuTier"] == "low"
    assert profile["cpuCores"] == 4
    assert profile["ramGb"] == 8.0


def test_windows_payload_parses_capacity_only() -> None:
    gib = 1024**3
    profile = _windows_profile_from(
        {
            "cpuName": "AMD Ryzen 7 5800X 8-Core Processor",
            "cpuCores": 8,
            "ramBytes": 32 * gib,
            "gpus": [{"Name": "NVIDIA GeForce RTX 3060"}],
            "diskFree": 200 * gib,
        }
    )
    assert profile["os"] == "windows"
    assert profile["cpuCores"] == 8
    assert profile["ramGb"] == 32.0
    assert profile["storageFreeGb"] == 200.0
    assert profile["gpuName"] == "NVIDIA GeForce RTX 3060"
    assert profile["gpuTier"] == "mid"
    assert profile["vramGb"] is None  # WMI AdapterRAM is unreliable; only nvidia-smi supplies VRAM
    assert profile["source"] == "windows-cim"
    assert not {"hostname", "username", "serial", "path"} & set(profile)


def test_nvidia_smi_overrides_adapter_and_vram() -> None:
    profile = _windows_profile_from(
        {
            "cpuName": "Intel Core i7",
            "cpuCores": 12,
            "ramBytes": 64 * 1024**3,
            "gpus": [{"Name": "Intel(R) UHD Graphics 770"}, {"Name": "NVIDIA GeForce RTX 4070"}],
            "diskFree": 500 * 1024**3,
        },
        nvidia=("NVIDIA GeForce RTX 4070", 12.0),
    )
    assert profile["gpuName"] == "NVIDIA GeForce RTX 4070"
    assert profile["gpuTier"] == "mid"
    assert profile["vramGb"] == 12.0
    assert profile["source"] == "windows-cim+nvidia-smi"


def test_laptop_igpu_and_dgpu_picks_stronger_adapter() -> None:
    profile = _windows_profile_from(
        {
            "cpuCores": 16,
            "ramBytes": 32 * 1024**3,
            "gpus": [{"Name": "Intel(R) Iris(R) Xe Graphics"}, {"Name": "NVIDIA GeForce RTX 4090 Laptop GPU"}],
            "diskFree": 100 * 1024**3,
        }
    )
    assert profile["gpuName"] == "NVIDIA GeForce RTX 4090 Laptop GPU"
    assert profile["gpuTier"] == "high"


def test_mac_vram_text_parser() -> None:
    assert _parse_vram_text("8 GB") == 8.0
    assert _parse_vram_text("8192 MB") == 8.0
    assert _parse_vram_text("1536 MB") == 1.5
    assert _parse_vram_text("shared") is None
