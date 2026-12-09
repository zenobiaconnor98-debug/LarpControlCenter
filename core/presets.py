"""
Larp Control Center — Presets, F10 Schema Mapping, BIOS Guides & Default GitHub Settings
Author: lfeit
"""

from __future__ import annotations

import sys
from pathlib import Path

APP_NAME = "Larp Control Center"
APP_VERSION = "1.3.0"
APP_AUTHOR = "lfeit"
TITLE_ID = "7952987A"


def get_bundled_asset(filename: str) -> Path | None:
    """Locate an offline bundled ZIP inside PyInstaller _MEIPASS or source bundled_assets/."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "bundled_assets" / filename)
    candidates.append(Path(__file__).resolve().parent.parent / "bundled_assets" / filename)
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None

DEFAULT_GITHUB_REPO = "larpcity/larp"
GITHUB_API_TEMPLATE = "https://api.github.com/repos/{repo}/releases"

DISCLAIMER_SHORT = "Author: lfeit | 仅供技术学习与研究交流，请支持正版游戏"
DISCLAIMER_FULL = (
    "Larp Control Center — 合规与免责声明\n\n"
    "作者：lfeit\n\n"
    "1. 本工具仅用于本地运行环境检测、配置文件可视化管理、日志性能瓶颈分析与图形参数调优的技术学习与研究交流。\n"
    "2. 本工具不包含、不分发、亦不提供任何游戏本体文件、受版权保护的资产或破解内容。\n"
    "3. 涉及的底层驱动选项（如 BIOS Resizable BAR、RTX 30 系帧生成替代方案、着色器缓存清理等）均存在硬件与系统兼容性差异，请在充分了解风险并备份数据后操作。\n"
    "4. 请支持官方正版游戏与开源社区贡献者。"
)

# 6-Tier Independent Graphics Presets (Segmented Control)
# Each preset maps cleanly onto:
#   - console: "series-x" | "series-s"
#   - options: keys for options.ini (frame_rate, stream_budget)
#   - settings: keys for data/7952987A/settings.ini ([picture] & [untested])
#   - env: keys injected into bin/launch.ps1
GRAPHICS_PRESETS: dict[str, dict] = {
    "low": {
        "id": "low",
        "label": "低 (Low)",
        "short_label": "低",
        "badge": "极限流畅 · 4–6GB 显存",
        "description": "极致性能与低显存占用，使用 Series S 基础配置 + 1080p 输出与低流式预算，适合入门或老旧显卡保底流畅。",
        "console": "series-s",
        "options": {
            "frame_rate": "60",
            "stream_budget": "2000",
        },
        "settings": {
            "resolution": "1920x1080",
            "upscaler": "dlss",
            "upscaler_mode": "performance",
            "upscaler_sharpening": "0.3",
            "texture_detail": "1 level down",
            "motion_blur": "off",
            "vrs_enabled": "on",
            "directional_shadow_quality": "low",
            "local_shadow_quality": "low",
            "reflection_quality": "low",
            "global_illumination_quality": "low",
            "volumetrics_quality": "low",
            "water_quality": "low",
            "shadow_particle_shadows": "off",
            "texture_upgrades_a_frame": "5",
        },
        "env": {
            "LARP_DLSS_PRESET": "E",
            "LARP_KEPT_MIPS_MB": "256",
        },
    },
    "medium": {
        "id": "medium",
        "label": "中 (Medium)",
        "short_label": "中",
        "badge": "平衡稳帧 · 6–8GB 显存",
        "description": "兼顾清晰度与稳定帧率，关闭高开销粒子阴影并合理控制显存上限，适合 RTX 3060 / 3060 Ti 等 8GB 显卡稳帧运行。",
        "console": "series-x",
        "options": {
            "frame_rate": "60",
            "stream_budget": "2650",
        },
        "settings": {
            "resolution": "2560x1440",
            "upscaler": "dlss",
            "upscaler_mode": "performance",
            "upscaler_sharpening": "0.2",
            "texture_detail": "default",
            "motion_blur": "off",
            "vrs_enabled": "default",
            "directional_shadow_quality": "medium",
            "local_shadow_quality": "medium",
            "reflection_quality": "medium",
            "global_illumination_quality": "medium",
            "volumetrics_quality": "medium",
            "water_quality": "medium",
            "shadow_particle_shadows": "off",
            "texture_upgrades_a_frame": "10",
        },
        "env": {
            "LARP_DLSS_PRESET": "K",
            "LARP_KEPT_MIPS_MB": "",
        },
    },
    "series_s": {
        "id": "series_s",
        "label": "Xbox Series S 预设",
        "short_label": "Xbox S",
        "badge": "主机性能版 · 6–10GB 显存",
        "description": "还原 Xbox Series S 原生渲染管线（约 1080p 输出与中等贴图预算 3000MB），显存压力小且无画质降级异常。",
        "console": "series-s",
        "options": {
            "frame_rate": "60",
            "stream_budget": "3000",
        },
        "settings": {
            "resolution": "1920x1080",
            "upscaler": "dlss",
            "upscaler_mode": "quality",
            "upscaler_sharpening": "0.2",
            "texture_detail": "default",
            "motion_blur": "off",
            "vrs_enabled": "default",
            "directional_shadow_quality": "default",
            "local_shadow_quality": "default",
            "reflection_quality": "default",
            "global_illumination_quality": "default",
            "volumetrics_quality": "default",
            "water_quality": "default",
            "shadow_particle_shadows": "off",
            "texture_upgrades_a_frame": "10",
        },
        "env": {
            "LARP_DLSS_PRESET": "K",
            "LARP_KEPT_MIPS_MB": "",
        },
    },
    "series_x": {
        "id": "series_x",
        "label": "Xbox Series X 原生画质",
        "short_label": "Xbox X 原生",
        "badge": "主机旗舰标准 · 8–12GB 显存",
        "description": "完整还原 Xbox Series X 原生光影、光追与 2K 精度贴图，所有游戏内图形层级保持原汁原味主机标准。",
        "console": "series-x",
        "options": {
            "frame_rate": "60",
            "stream_budget": "default",
        },
        "settings": {
            "resolution": "2560x1440",
            "upscaler": "dlss",
            "upscaler_mode": "balanced",
            "upscaler_sharpening": "0.2",
            "texture_detail": "default",
            "motion_blur": "off",
            "vrs_enabled": "default",
            "directional_shadow_quality": "default",
            "local_shadow_quality": "default",
            "reflection_quality": "default",
            "global_illumination_quality": "default",
            "volumetrics_quality": "default",
            "water_quality": "default",
            "shadow_particle_shadows": "default",
            "texture_upgrades_a_frame": "10",
        },
        "env": {
            "LARP_DLSS_PRESET": "K",
            "LARP_KEPT_MIPS_MB": "",
        },
    },
    "high": {
        "id": "high",
        "label": "高 (High)",
        "short_label": "高",
        "badge": "PC 高画质 · 10–12GB 显存",
        "description": "超越主机原生的 PC 高画质预设，增强阴影、反射、全局光照与远景 LOD 视距，采用 DLSS 质量档保证锐利细节。",
        "console": "series-x",
        "options": {
            "frame_rate": "60",
            "stream_budget": "default",
        },
        "settings": {
            "resolution": "2560x1440",
            "upscaler": "dlss",
            "upscaler_mode": "quality",
            "upscaler_sharpening": "0.2",
            "texture_detail": "full",
            "motion_blur": "off",
            "vrs_enabled": "off",
            "directional_shadow_quality": "high",
            "local_shadow_quality": "high",
            "reflection_quality": "high",
            "global_illumination_quality": "high",
            "volumetrics_quality": "high",
            "water_quality": "high",
            "shadow_particle_shadows": "on",
            "lod_scale": "1.5",
            "texture_upgrades_a_frame": "20",
        },
        "env": {
            "LARP_DLSS_PRESET": "K",
            "LARP_KEPT_MIPS_MB": "",
        },
    },
    "ultra": {
        "id": "ultra",
        "label": "超高 (Ultra)",
        "short_label": "超高",
        "badge": "旗舰无妥协 · 12–16GB+ 显存",
        "description": "全开最高特效、4K 输出（或 2K 超高质量）与无上限流式显存预算，推荐 12GB / 16GB / 24GB 旗舰显卡使用。",
        "console": "series-x",
        "options": {
            "frame_rate": "60",
            "stream_budget": "default",
        },
        "settings": {
            "resolution": "3840x2160",
            "upscaler": "dlss",
            "upscaler_mode": "ultra quality",
            "upscaler_sharpening": "0.1",
            "texture_detail": "full",
            "motion_blur": "off",
            "vrs_enabled": "off",
            "directional_shadow_quality": "ultra",
            "local_shadow_quality": "ultra",
            "reflection_quality": "ultra",
            "global_illumination_quality": "ultra",
            "volumetrics_quality": "ultra",
            "water_quality": "ultra",
            "shadow_particle_shadows": "on",
            "lod_scale": "2",
            "texture_upgrades_a_frame": "20",
        },
        "env": {
            "LARP_DLSS_PRESET": "K",
            "LARP_KEPT_MIPS_MB": "",
        },
    },
}

PRESET_ORDER = ["low", "medium", "series_s", "series_x", "high", "ultra"]

# Mapping schema for F10 Visual Sync Panel
F10_FIELD_SCHEMA = {
    "resolution": {
        "section": "picture",
        "label": "输出分辨率",
        "options": ["default", "3840x2160", "3440x1440", "2560x1440", "1920x1080", "1664x936", "1280x720"],
    },
    "upscaler": {
        "section": "picture",
        "label": "超分辨率引擎",
        "options": ["default", "dlss", "fsr", "off"],
    },
    "upscaler_mode": {
        "section": "picture",
        "label": "超分画质档位",
        "options": ["default", "native", "ultra quality", "quality", "balanced", "performance", "ultra performance"],
    },
    "upscaler_sharpening": {
        "section": "picture",
        "label": "超分锐化强度",
        "options": ["default", "off", "0.1", "0.2", "0.3", "0.4", "0.5", "0.6", "0.7", "0.8", "0.9", "1"],
    },
    "exposure": {
        "section": "picture",
        "label": "画面曝光补偿 (EV)",
        "options": ["default", "-1.0", "-0.75", "-0.5", "-0.25", "0.0", "+0.25", "+0.5", "+0.75", "+1.0"],
    },
    "frame_generation": {
        "section": "picture",
        "label": "帧生成倍率",
        "options": ["default", "off", "2x", "3x", "4x"],
    },
    "frame_generator": {
        "section": "picture",
        "label": "帧生成后端引擎",
        "options": ["default", "dlss", "fsr", "mvfg"],
    },
    "reflex": {
        "section": "picture",
        "label": "NVIDIA Reflex 低延迟",
        "options": ["default", "off", "on", "boost"],
    },
    "texture_detail": {
        "section": "picture",
        "label": "流式贴图细节",
        "options": ["default", "full", "1 level down", "2 levels down"],
    },
    "nvapi_cvv": {
        "section": "picture",
        "label": "NVAPI CPU 直写显存 (CVV)",
        "options": ["default", "off", "on"],
    },
    "motion_blur": {
        "section": "picture",
        "label": "动态模糊 (Motion Blur)",
        "options": ["default", "off", "on"],
    },
    "first_person": {
        "section": "picture",
        "label": "第一人称视角",
        "options": ["default", "off", "on"],
    },
    "vrs_enabled": {
        "section": "untested",
        "label": "可变速率着色 (VRS)",
        "options": ["default", "off", "on"],
    },
    "shadow_particle_shadows": {
        "section": "untested",
        "label": "粒子阴影",
        "options": ["default", "off", "on"],
    },
    "texture_upgrades_a_frame": {
        "section": "untested",
        "label": "每帧最大贴图升级数",
        "options": ["default", "1", "2", "5", "10", "20", "40"],
    },
}

# Motherboard BIOS Guides for Resizable BAR + Above 4G + CSM
BIOS_GUIDES: dict[str, dict] = {
    "精粤 (JGINYUE)": {
        "enter_key": "开机连按 Delete 键",
        "steps": [
            "1. 进入 BIOS 后切换至顶部菜单 【高级 (Advanced)】 或 【芯片组 (Chipset)】。",
            "2. 关闭 CSM：进入 【启动 (Boot)】 → 【CSM Support / CSM 配置】 → 将 CSM Support 设为 【Disabled】（请先确认系统盘为 GPT 分区！）。",
            "3. 开启 4G 解码：进入 【高级 (Advanced)】 → 【PCI Subsystem Settings (PCI 子系统设置)】 → 将 【Above 4G Decoding】 设为 【Enabled】。",
            "4. 开启 ReBAR：在同一菜单下找到 【Re-Size BAR Support】，设为 【Auto】 或 【Enabled】。",
            "5. 按 F10 保存并重启，重启后点击下方【重启后重新验证】检查 BAR1 是否变为 8192 MiB。",
        ],
    },
    "华硕 (ASUS)": {
        "enter_key": "开机连按 F2 或 Delete 键",
        "steps": [
            "1. 按 F7 切换到 【Advanced Mode (高级模式)】。",
            "2. 关闭 CSM：进入 【Boot (启动)】 → 【CSM (Compatibility Support Module)】 → 【Launch CSM】 设为 【Disabled】。",
            "3. 开启 4G 与 ReBAR：进入 【Advanced (高级)】 → 【PCI Subsystem Settings】 → 开启 【Above 4G Decoding (Enabled)】，并将 【Re-Size BAR Support】 设为 【Auto】。",
            "4. （部分华硕主板右上角直接提供 Resize BAR 快捷开关按钮，可直接点击设为 On）。",
            "5. 按 F10 保存重启。",
        ],
    },
    "微星 (MSI)": {
        "enter_key": "开机连按 Delete 键",
        "steps": [
            "1. 按 F7 进入 【Advanced (高级模式)】。",
            "2. 关闭 CSM：进入 【Settings】 → 【Advanced】 → 【Windows OS Configuration】 → 将 【BIOS UEFI/CSM Mode】 设为 【UEFI】。",
            "3. 开启 4G 与 ReBAR：进入 【Settings】 → 【Advanced】 → 【PCIe/PCI Subsystem Settings】 → 将 【Above 4G Memory/Crypto Currency Mining】 与 【Re-Size BAR Support】 均设为 【Enabled】。",
            "4. 按 F10 保存重启。",
        ],
    },
    "技嘉 (GIGABYTE)": {
        "enter_key": "开机连按 Delete 键",
        "steps": [
            "1. 按 F2 进入 【Advanced Mode (高级模式)】。",
            "2. 关闭 CSM：进入 【Boot】 → 【CSM Support】 设为 【Disabled】。",
            "3. 开启 4G 与 ReBAR：进入 【Settings】 → 【IO Ports】 → 将 【Above 4G Decoding】 设为 【Enabled】，将 【Re-Size BAR Support】 设为 【Auto】。",
            "4. 按 F10 保存重启。",
        ],
    },
    "铭瑄 (MAXSUN)": {
        "enter_key": "开机连按 Delete 键",
        "steps": [
            "1. 切换到 【高级 (Advanced)】 / 【启动 (Boot)】 页面。",
            "2. 关闭 CSM：在 【启动 (Boot)】 → 【CSM 配置】 中将 【CSM Support】 设为 【Disabled】。",
            "3. 开启 4G 与 ReBAR：进入 【高级】 → 【PCI 子系统设置】 → 开启 【Above 4G Decoding (Enabled)】 与 【Re-Size BAR Support (Auto/Enabled)】。",
            "4. 按 F10 保存并重启电脑。",
        ],
    },
}

# Known background VRAM-hungry processes / virtual display drivers
KNOWN_VRAM_PROCESSES: dict[str, str] = {
    "mumuplayer.exe": "MuMu 模拟器 (虚拟显卡占用)",
    "mumuvmmheadless.exe": "MuMu 模拟器核心服务",
    "nemuheadless.exe": "MuMu/Nemu 模拟器后台",
    "sunloginclient.exe": "向日葵远程 (Oray 虚拟屏驱动)",
    "oray_rundll.exe": "向日葵 Oray 虚拟显示服务",
    "gameviewer.exe": "网易 UU/GameViewer 远程串流 (虚拟屏)",
    "gameviewer_server.exe": "GameViewer 后台服务",
    "parsec.exe": "Parsec 串流",
    "wallpaper32.exe": "Wallpaper Engine 动态壁纸",
    "wallpaper64.exe": "Wallpaper Engine 动态壁纸",
    "chrome.exe": "Chrome 浏览器 (硬件加速)",
    "msedge.exe": "Edge 浏览器 (硬件加速)",
    "wechatappex.exe": "微信内置小程序/浏览器进程",
    "discord.exe": "Discord (硬件加速)",
}
