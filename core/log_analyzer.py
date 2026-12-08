"""
Play Log Gatekeeper & Performance Bottleneck Analyzer for Larp Control Center.
Validates whether a real gameplay session (>= 3 minutes with active 3D rendering
and VRAM telemetry) exists in logs/play.log (or active logs/play.log.err),
diagnoses VRAM spikes / streaming refusals / GPU vs CPU bottlenecks, and
generates a tailored Smart Recommended Configuration Plan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from core.hardware_monitor import HardwareSnapshot

MIN_PLAY_SECONDS = 180  # 3 minutes minimum valid gameplay log gatekeeper
MIN_INWORLD_SAMPLES = 8

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.\d+Z")
FPS_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s+fps,\s+(\d+(?:\.\d+)?)\s+ms/frame\s+\((\d+(?:\.\d+)?)\s+ms preparing:.*?(\d+(?:\.\d+)?)\s+ms on the GPU.*?(\d+)\s+draws/frame.*?about\s+(\d+)%\s+busy"
)
VRAM_RE = re.compile(
    r"the card's own in use\s+(\d+)\s+MB of a budget of\s+(\d+)\s+MB,\s+the PC's shared with the card in use\s+(\d+)\s+MB"
)
PAGER_RE = re.compile(
    r"streamed memory:\s+(\d+)\s+refusals.*?in use\s+(\d+(?:\.\d+)?)\s+MB of a\s+(\d+(?:\.\d+)?)\s+MB budget"
)
CVV_RE = re.compile(r'way="NVAPI CVV"\s+cvv_mib=(\d+)')
DLSS_PRESET_RE = re.compile(r"DLSS:.*?\bpreset\s+([A-Z])\b")
FG_RE = re.compile(r"frame generation by\s+(\w+)\s+at the start")
DEVICE_LOST_RE = re.compile(r"0x887A000[56]")
AUDIO_SILENT_RE = re.compile(r"found no audio output it could use")


@dataclass
class LogAnalysisResult:
    log_found: bool = False
    log_path: str = ""
    gate_passed: bool = False
    gate_reason: str = "未检测到有效运行日志"
    session_duration_sec: int = 0
    inworld_samples: int = 0

    avg_fps: float = 0.0
    min_fps: float = 0.0
    avg_frame_ms: float = 0.0
    avg_cpu_prep_ms: float = 0.0
    avg_gpu_wait_ms: float = 0.0
    avg_gpu_busy_pct: float = 0.0

    peak_vram_used_mb: int = 0
    min_vram_budget_mb: int = 0
    peak_shared_mb: int = 0
    vram_overflow_count: int = 0
    max_stream_refusals_per_min: int = 0
    current_stream_budget_mb: int = 0

    nvapi_cvv_active: bool = False
    nvapi_cvv_mib: int = 0
    detected_dlss_preset: str = ""
    detected_fg_backend: str = ""
    had_device_lost_crash: bool = False
    had_audio_silent_warn: bool = False

    bottleneck_summary: str = ""
    findings: list[str] = field(default_factory=list)
    recommended_plan: dict[str, Any] = field(default_factory=dict)


def _read_shared_lines(path: Path) -> list[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def analyze_larp_logs(larp_dir: str | Path, hw: HardwareSnapshot) -> LogAnalysisResult:
    res = LogAnalysisResult()
    if not larp_dir:
        res.gate_reason = "尚未绑定 LARP 目录。"
        return res

    logs_dir = Path(larp_dir) / "logs"
    play_log = logs_dir / "play.log"
    play_err = logs_dir / "play.log.err"

    # Prefer active play.log.err merged with play.log if game is running, else play.log
    lines: list[str] = []
    if play_err.exists() and play_err.stat().st_size > 1024:
        res.log_found = True
        res.log_path = str(play_err)
        lines = _read_shared_lines(play_log) + _read_shared_lines(play_err)
    elif play_log.exists() and play_log.stat().st_size > 512:
        res.log_found = True
        res.log_path = str(play_log)
        lines = _read_shared_lines(play_log)
    else:
        res.gate_reason = (
            "未检测到有效游玩日志（logs/play.log 不存在或为空）。"
            "请先启动游戏并实际进入世界游玩至少 3~5 分钟以生成真实负载日志。"
        )
        return res

    first_ts: datetime | None = None
    last_ts: datetime | None = None
    fps_vals: list[float] = []
    frame_ms_vals: list[float] = []
    cpu_prep_vals: list[float] = []
    gpu_wait_vals: list[float] = []
    gpu_busy_vals: list[int] = []
    vram_budgets: list[int] = []

    for raw_line in lines:
        line = ANSI_RE.sub("", raw_line)
        ts_m = TS_RE.match(line)
        if ts_m:
            try:
                dt = datetime.fromisoformat(ts_m.group(1))
                if first_ts is None:
                    first_ts = dt
                last_ts = dt
            except ValueError:
                pass

        if not res.nvapi_cvv_active:
            cvv_m = CVV_RE.search(line)
            if cvv_m:
                res.nvapi_cvv_active = True
                res.nvapi_cvv_mib = int(cvv_m.group(1))

        if not res.detected_dlss_preset:
            dp_m = DLSS_PRESET_RE.search(line)
            if dp_m:
                res.detected_dlss_preset = dp_m.group(1)

        if not res.detected_fg_backend:
            fg_m = FG_RE.search(line)
            if fg_m:
                res.detected_fg_backend = fg_m.group(1).lower()

        if DEVICE_LOST_RE.search(line):
            res.had_device_lost_crash = True
        if AUDIO_SILENT_RE.search(line):
            res.had_audio_silent_warn = True

        fps_m = FPS_RE.search(line)
        if fps_m:
            draws = int(fps_m.group(5))
            # Filter out title / loading screens (draws/frame < 150)
            if draws >= 150:
                fps_vals.append(float(fps_m.group(1)))
                frame_ms_vals.append(float(fps_m.group(2)))
                cpu_prep_vals.append(float(fps_m.group(3)))
                gpu_wait_vals.append(float(fps_m.group(4)))
                gpu_busy_vals.append(int(fps_m.group(6)))

        vram_m = VRAM_RE.search(line)
        if vram_m:
            used = int(vram_m.group(1))
            budget = int(vram_m.group(2))
            shared = int(vram_m.group(3))
            if used > res.peak_vram_used_mb:
                res.peak_vram_used_mb = used
            if budget > 0:
                vram_budgets.append(budget)
            if shared > res.peak_shared_mb:
                res.peak_shared_mb = shared
            if used > budget > 0:
                res.vram_overflow_count += 1

        pager_m = PAGER_RE.search(line)
        if pager_m:
            refusals = int(pager_m.group(1))
            sb = int(float(pager_m.group(3)))
            if refusals > res.max_stream_refusals_per_min:
                res.max_stream_refusals_per_min = refusals
            res.current_stream_budget_mb = sb

    if first_ts and last_ts:
        res.session_duration_sec = max(0, int((last_ts - first_ts).total_seconds()))

    res.inworld_samples = len(fps_vals)
    if vram_budgets:
        res.min_vram_budget_mb = min(vram_budgets)

    if fps_vals:
        res.avg_fps = round(sum(fps_vals) / len(fps_vals), 1)
        res.min_fps = round(min(fps_vals), 1)
        res.avg_frame_ms = round(sum(frame_ms_vals) / len(frame_ms_vals), 1)
        res.avg_cpu_prep_ms = round(sum(cpu_prep_vals) / len(cpu_prep_vals), 1)
        res.avg_gpu_wait_ms = round(sum(gpu_wait_vals) / len(gpu_wait_vals), 1)
        res.avg_gpu_busy_pct = round(sum(gpu_busy_vals) / len(gpu_busy_vals), 1)

    # Gatekeeper verification
    if res.session_duration_sec < MIN_PLAY_SECONDS:
        mins = res.session_duration_sec // 60
        secs = res.session_duration_sec % 60
        res.gate_passed = False
        res.gate_reason = (
            f"当前日志游玩时长仅 {mins} 分 {secs} 秒（需至少 3 分钟真实游玩）。\n"
            "请先点击【启动游戏】并进入场景游玩至少 3~5 分钟，系统将依据真实显存峰值与帧时间瓶颈生成精准调优方案。"
        )
        return res

    if res.inworld_samples < MIN_INWORLD_SAMPLES or res.peak_vram_used_mb == 0:
        res.gate_passed = False
        res.gate_reason = (
            f"日志中有效 3D 场景帧采样不足（当前 {res.inworld_samples} 条，可能停留在主菜单或着色器编译阶段）。\n"
            "请载入存档实际跑图/驾车游玩几分钟后再执行智能优化。"
        )
        return res

    res.gate_passed = True
    res.gate_reason = (
        f"日志校验通过：有效游玩 {res.session_duration_sec // 60} 分 {res.session_duration_sec % 60} 秒，"
        f"采集 {res.inworld_samples} 组真实场景帧数据。"
    )

    _build_smart_recommendation(res, hw)
    return res


def _build_smart_recommendation(res: LogAnalysisResult, hw: HardwareSnapshot) -> None:
    """Synthesize concrete, safe, non-destructive Larp config recommendations from real log metrics."""
    findings: list[str] = []
    vram_total = hw.vram_total_mib or 8192
    os_budget = res.min_vram_budget_mb or int(vram_total * 0.88)

    # 1. VRAM overflow & streaming budget tuning
    rec_stream_budget = "default"
    rec_kept_mips = ""

    if vram_total <= 8500:
        if res.vram_overflow_count > 0 or res.peak_vram_used_mb > os_budget - 150:
            # Overflow detected -> calculate safe stream_budget below the WDDM paging cliff
            excess = max(200, res.peak_vram_used_mb - (os_budget - 250))
            base_sb = res.current_stream_budget_mb or 3000
            safe_sb = max(2300, min(2850, base_sb - excess))
            # Snap to nearest 50 MB
            safe_sb = (safe_sb // 50) * 50
            rec_stream_budget = str(safe_sb)
            if res.vram_overflow_count > 0:
                findings.append(
                    f"检测到显存超限（峰值 {res.peak_vram_used_mb} MB > 预算 {os_budget} MB，超限 {res.vram_overflow_count} 次），"
                    f"曾触发 PCIe 内存分页掉帧（最低 {res.min_fps} FPS）。建议将 stream_budget 精准锁定至 {safe_sb} MB。"
                )
            else:
                findings.append(
                    f"检测到显存逼近安全上限（峰值 {res.peak_vram_used_mb} MB / 预算 {os_budget} MB，仅余 {max(0, os_budget - res.peak_vram_used_mb)} MB），"
                    f"建议将 stream_budget 设为 {safe_sb} MB 预留安全垫，避免切图时触发掉帧。"
                )
        elif res.max_stream_refusals_per_min > 5_000_000 and res.peak_vram_used_mb < os_budget - 400:
            # Auto budget was overly conservative -> textures flashing blurry/sharp while VRAM sits idle
            headroom = (os_budget - 250) - res.peak_vram_used_mb
            base_sb = res.current_stream_budget_mb or 2418
            target_sb = min(3200, base_sb + int(headroom * 0.75))
            target_sb = (target_sb // 50) * 50
            rec_stream_budget = str(target_sb)
            findings.append(
                f"检测到贴图流式拒绝极高（最高 {res.max_stream_refusals_per_min:,} 次/分钟，材质反复清糊），"
                f"但物理显存仍有空闲。建议将 stream_budget 提升至 {target_sb} MB 消除贴图闪烁。"
            )
        else:
            safe_sb = max(2500, min(2800, res.current_stream_budget_mb or 2650))
            rec_stream_budget = str(safe_sb)
            findings.append(
                f"8GB 显存负载健康（峰值 {res.peak_vram_used_mb} / {os_budget} MB），维持安全流式预算 {safe_sb} MB。"
            )
    elif vram_total <= 12500:
        if res.vram_overflow_count > 0:
            rec_stream_budget = "4200"
            findings.append("12GB 显卡检测到偶发显存峰值溢出，建议设置 stream_budget = 4200 MB。")
        else:
            rec_stream_budget = "default"
            findings.append(f"显存空间充裕（{vram_total} MiB），保持原生流式预算。")
    else:
        rec_stream_budget = "default"
        findings.append(f"大显存旗舰显卡（{vram_total} MiB），无需限制 stream_budget。")

    # 2. GPU vs CPU bottleneck classification
    if res.avg_gpu_busy_pct >= 90 and res.avg_cpu_prep_ms < res.avg_frame_ms * 0.45:
        res.bottleneck_summary = (
            f"GPU 算力瓶颈（显卡占用 {res.avg_gpu_busy_pct:.0f}%，原生均值 {res.avg_fps} FPS，CPU 准备仅 {res.avg_cpu_prep_ms} ms）"
        )
        findings.append("瓶颈位于 GPU 渲染管线；优先使用高效 DLSS 档位 + Reflex Boost，避免过度堆叠 VRS 损害画质。")
    else:
        res.bottleneck_summary = (
            f"CPU / 调度提交偏紧（CPU 准备 {res.avg_cpu_prep_ms} ms / 总帧时 {res.avg_frame_ms} ms）"
        )
        findings.append("建议开启 LARP_WAIT_SPIN_US=50、LARP_CORES=fast 与 AboveNormal 进程优先级降低线程抖动。")

    # 3. DLSS Preset & NVAPI CVV / ReBAR advice
    rec_dlss_preset = "K"  # Transformer v1: crisp, low ghosting, no Preset M skin bug
    if res.detected_dlss_preset == "M":
        findings.append("日志显示当前使用 DLSS Preset M，RTX 30 系开销高且可能触发阳光黑肤 Bug，推荐切换至 Preset K。")
    elif res.detected_dlss_preset == "E":
        findings.append("当前使用 CNN Preset E，高速驾车存在轻度拖影，推荐切换至 Transformer Preset K 兼顾画质与干净度。")

    rec_cvv = "on" if (hw.rebar_enabled or res.nvapi_cvv_active) else "on"
    if res.nvapi_cvv_active:
        findings.append(f"日志确认 NVAPI CVV 已生效（{res.nvapi_cvv_mib} MiB），保持 nvapi_cvv = on。")
    elif not hw.rebar_enabled:
        findings.append("系统 BAR1 仅 256 MiB（ReBAR 未开启），建议按 BIOS 指南开启 Resizable BAR 以彻底释放 PCIe 显存直写带宽。")

    if hw.vram_hungry_apps:
        names = "、".join(a.name for a in hw.vram_hungry_apps[:4])
        findings.append(f"检测到后台高显存/虚拟屏进程（{names}），建议启动游戏前自动清理以释放 500~900 MB 桌面显存。")

    if res.had_device_lost_crash:
        findings.append("日志记录过 0x887A0005 / 0x887A0006 显卡掉驱崩溃，请保持 nv-profile 着色器堆为 1024 MiB 并控制显存不超预算。")

    if res.had_audio_silent_warn:
        findings.append("日志曾出现无音频输出警告，请确认耳机为立体声模式并在 Windows 声音设置中初始化一次 Windows Sonic 空间音效。")

    # DirectStorage workers scaled to CPU threads
    ds_workers = "4" if hw.cpu_threads <= 12 else "6"
    ds_staging = "128" if hw.ram_total_gb >= 24 else "64"

    res.findings = findings
    res.recommended_plan = {
        "console": "series-x" if vram_total >= 7500 else "series-s",
        "options": {
            "frame_rate": "60",
            "stream_budget": rec_stream_budget,
        },
        "settings": {
            "upscaler": "dlss",
            "upscaler_mode": "performance" if (vram_total <= 8500 and res.avg_fps < 24) else "balanced",
            "upscaler_sharpening": "0.2",
            "reflex": "boost",
            "nvapi_cvv": rec_cvv,
            "motion_blur": "off",
            "vrs_enabled": "default",
            "shadow_particle_shadows": "off",
            "texture_upgrades_a_frame": "10",
        },
        "env": {
            "LARP_DLSS_PRESET": rec_dlss_preset,
            "LARP_WAIT_SPIN_US": "50",
            "LARP_DSTORAGE_STAGING_MB": ds_staging,
            "LARP_DSTORAGE_WORKERS": ds_workers,
            "LARP_CORES": "fast",
            "LARP_KEPT_MIPS_MB": rec_kept_mips,
        },
    }
