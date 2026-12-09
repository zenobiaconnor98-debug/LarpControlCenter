"""
Hardware & Low-Level Environment Monitor for Larp Control Center.
Detects CPU, GPU, VRAM usage, BAR1 (Resizable BAR), HAGS, OS version,
system disk partition style (GPT/MBR), virtual display adapters, and
VRAM-hungry background processes.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import winreg
from dataclasses import dataclass, field

import psutil

from core.presets import KNOWN_VRAM_PROCESSES

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


@dataclass
class BackgroundApp:
    name: str
    pid: int
    label: str
    memory_mb: int
    vram_mb: int | None = None


@dataclass
class HardwareSnapshot:
    cpu_name: str = "Unknown CPU"
    cpu_cores: int = 0
    cpu_threads: int = 0
    ram_total_gb: float = 0.0
    ram_free_gb: float = 0.0
    os_name: str = "Windows"
    os_build: str = ""
    gpu_name: str = "未检测到 NVIDIA 显卡"
    gpu_driver: str = "未知"
    gpu_arch: str = ""
    is_rtx_30_series: bool = False
    is_rtx_20_series: bool = False
    is_rtx_40_or_50: bool = False
    vram_total_mib: int = 0
    vram_used_mib: int = 0
    vram_free_mib: int = 0
    gpu_util_pct: int = 0
    gpu_temp_c: float = 0.0
    bar1_total_mib: int = 0
    bar1_used_mib: int = 0
    rebar_enabled: bool = False
    hags_enabled: bool = False
    system_disk_gpt: bool | None = None
    virtual_display_adapters: list[str] = field(default_factory=list)
    vram_hungry_apps: list[BackgroundApp] = field(default_factory=list)
    nvidia_smi_ok: bool = False


def _run_hidden(cmd: list[str], timeout: int = 8) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, (proc.stdout or "")
    except Exception:
        return -1, ""


def _read_os_info() -> tuple[str, str]:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        ) as key:
            product = str(winreg.QueryValueEx(key, "ProductName")[0])
            display_ver = ""
            try:
                display_ver = str(winreg.QueryValueEx(key, "DisplayVersion")[0])
            except OSError:
                pass
            build = str(winreg.QueryValueEx(key, "CurrentBuild")[0])
            ubr = ""
            try:
                ubr = str(winreg.QueryValueEx(key, "UBR")[0])
            except OSError:
                pass
            # Windows 11 reports build >= 22000 while ProductName may say Windows 10
            if build.isdigit() and int(build) >= 22000 and "Windows 10" in product:
                product = product.replace("Windows 10", "Windows 11")
            ver_str = f"{product} {display_ver}".strip()
            build_str = f"{build}.{ubr}" if ubr else build
            return ver_str, build_str
    except Exception:
        return platform.platform(), platform.version()


def _read_hags_enabled() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
        ) as key:
            val = winreg.QueryValueEx(key, "HwSchMode")[0]
            return int(val) == 2
    except Exception:
        return False


def _read_cpu_name() -> str:
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    except Exception:
        return platform.processor() or "Unknown CPU"


def _check_system_disk_gpt() -> bool | None:
    rc, out = _run_hidden(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-Partition -DriveLetter C | Get-Disk).PartitionStyle",
        ],
        timeout=6,
    )
    if rc == 0:
        val = out.strip().upper()
        if "GPT" in val:
            return True
        if "MBR" in val:
            return False
    return None


def _scan_virtual_display_adapters() -> list[str]:
    rc, out = _run_hidden(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-CimInstance Win32_VideoController).Name",
        ],
        timeout=6,
    )
    found: list[str] = []
    if rc != 0:
        return found
    virtual_keywords = (
        "virtual",
        "oray",
        "gameviewer",
        "mumu",
        "parsec",
        "idd",
        "spacedesk",
        "sunlogin",
    )
    for line in out.splitlines():
        name = line.strip()
        if not name:
            continue
        low = name.lower()
        if any(k in low for k in virtual_keywords):
            found.append(name)
    return found


def _parse_nvidia_smi(snap: HardwareSnapshot) -> None:
    # Fast CSV query for primary metrics
    rc, csv_out = _run_hidden(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu",
            "--format=csv,noheader,nounits",
        ],
        timeout=6,
    )
    if rc == 0 and csv_out.strip():
        parts = [p.strip() for p in csv_out.strip().splitlines()[0].split(",")]
        if len(parts) >= 7:
            snap.nvidia_smi_ok = True
            snap.gpu_name = parts[0]
            snap.gpu_driver = parts[1]
            snap.vram_total_mib = int(float(parts[2])) if parts[2].replace(".", "", 1).isdigit() else 0
            snap.vram_used_mib = int(float(parts[3])) if parts[3].replace(".", "", 1).isdigit() else 0
            snap.vram_free_mib = int(float(parts[4])) if parts[4].replace(".", "", 1).isdigit() else 0
            snap.gpu_util_pct = int(float(parts[5])) if parts[5].replace(".", "", 1).isdigit() else 0
            snap.gpu_temp_c = float(parts[6]) if parts[6].replace(".", "", 1).isdigit() else 0.0
            snap.is_rtx_30_series = bool(re.search(r"RTX\s*30\d{2}", snap.gpu_name, re.IGNORECASE))
            snap.is_rtx_20_series = bool(re.search(r"RTX\s*20\d{2}", snap.gpu_name, re.IGNORECASE))
            snap.is_rtx_40_or_50 = bool(re.search(r"RTX\s*[45]0\d{2}", snap.gpu_name, re.IGNORECASE))

    # Detailed query for BAR1 Memory Usage (Resizable BAR detection) & Architecture
    rc_q, q_out = _run_hidden(["nvidia-smi", "-q"], timeout=8)
    if rc_q == 0 and q_out:
        arch_m = re.search(r"Product Architecture\s*:\s*(.+)", q_out)
        if arch_m:
            snap.gpu_arch = arch_m.group(1).strip()

        bar1_block = re.search(
            r"BAR1 Memory Usage\s*\r?\n\s*Total\s*:\s*(\d+)\s*MiB\s*\r?\n\s*Used\s*:\s*(\d+)\s*MiB",
            q_out,
        )
        if bar1_block:
            snap.bar1_total_mib = int(bar1_block.group(1))
            snap.bar1_used_mib = int(bar1_block.group(2))
            snap.rebar_enabled = snap.bar1_total_mib > 256


def _scan_vram_hungry_apps() -> list[BackgroundApp]:
    apps: list[BackgroundApp] = []
    seen_grouped: dict[str, BackgroundApp] = {}
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if pname in KNOWN_VRAM_PROCESSES:
                mem_mb = int((proc.info["memory_info"].rss if proc.info["memory_info"] else 0) / (1024 * 1024))
                if pname in seen_grouped:
                    seen_grouped[pname].memory_mb += mem_mb
                else:
                    seen_grouped[pname] = BackgroundApp(
                        name=proc.info["name"],
                        pid=proc.info["pid"],
                        label=KNOWN_VRAM_PROCESSES[pname],
                        memory_mb=mem_mb,
                    )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    apps = sorted(seen_grouped.values(), key=lambda x: x.memory_mb, reverse=True)
    return apps


def collect_hardware_snapshot(include_slow_checks: bool = True) -> HardwareSnapshot:
    """Collect a full hardware & system environment snapshot."""
    snap = HardwareSnapshot()
    snap.cpu_name = _read_cpu_name()
    snap.cpu_cores = psutil.cpu_count(logical=False) or 0
    snap.cpu_threads = psutil.cpu_count(logical=True) or 0

    vm = psutil.virtual_memory()
    snap.ram_total_gb = round(vm.total / (1024 ** 3), 1)
    snap.ram_free_gb = round(vm.available / (1024 ** 3), 1)

    snap.os_name, snap.os_build = _read_os_info()
    snap.hags_enabled = _read_hags_enabled()
    _parse_nvidia_smi(snap)
    snap.vram_hungry_apps = _scan_vram_hungry_apps()

    if include_slow_checks:
        snap.virtual_display_adapters = _scan_virtual_display_adapters()
        snap.system_disk_gpt = _check_system_disk_gpt()

    return snap


def kill_background_apps(process_names: list[str]) -> tuple[int, list[str]]:
    """Safely terminate selected background VRAM-hungry processes by executable name."""
    targets = {n.lower() for n in process_names}
    killed = 0
    errors: list[str] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info["name"] or "").lower()
            if name in targets:
                proc.terminate()
                killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
            errors.append(f"{proc.info.get('name')}: {exc}")
    return killed, errors
