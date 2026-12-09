"""
Main Workbench Window for Larp Control Center.
Features:
  - Fixed left navigation sidebar + subtle muted author attribution
  - Page 1: Hardware & Environment Telemetry + 6-Tier Segmented Graphics Presets
  - Page 2: Log-Gated Smart Optimization + Dual-Mode Toggle + RTX 30 DLSS FG Risk Switch
  - Page 3: In-Game F10 & Control Visual Sync Panel
  - Page 4: Path Management, GitHub Releases One-Click Hot Update & Backup Restore
  - Page 5: Utility Toolbox (Shader Cache Cleaner, NV Shader Heap, One-Click Game Launcher + Playtime Notifier)
  - Bottom Collapsible Log Console + Low-opacity Muted Footer Signature
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import psutil
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core.app_state import AppState
from core.config_manager import ConfigManager
from core.github_updater import (
    ReleaseInfo,
    apply_hot_update,
    fetch_latest_releases,
    parse_local_larp_version,
    validate_game_dir,
    validate_larp_dir,
)
from core.hardware_monitor import (
    HardwareSnapshot,
    collect_hardware_snapshot,
    kill_background_apps,
)
from core.log_analyzer import MIN_PLAY_SECONDS, LogAnalysisResult, analyze_larp_logs
from core.presets import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_GITHUB_REPO,
    DISCLAIMER_SHORT,
    F10_FIELD_SCHEMA,
    GRAPHICS_PRESETS,
    PRESET_ORDER,
)
from core.trainer_manager import (
    configure_menyoo_ini,
    disable_all_trainers,
    download_and_install_menyoo,
    has_bundled_menyoo,
    has_bundled_worldsmith,
    inspect_trainer_status,
    install_bundled_menyoo,
    install_bundled_worldsmith,
    install_menyoo_from_zip,
    switch_to_menyoo_from_backup,
    switch_to_worldsmith,
)
from ui.dialogs import BiosRebarGuideDialog, DisclaimerDialog, Rtx30FrameGenRiskDialog
from ui.theme import apply_windows_dark_titlebar
from ui.widgets import (
    CollapsibleLogConsole,
    MetricCard,
    SegmentedControl,
    StatusBadge,
    ToggleSwitch,
)


class HardwareScanWorker(QThread):
    done = Signal(object)

    def __init__(self, slow: bool = True) -> None:
        super().__init__()
        self.slow = slow

    def run(self) -> None:
        snap = collect_hardware_snapshot(include_slow_checks=self.slow)
        self.done.emit(snap)


class GitHubCheckWorker(QThread):
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, repo: str, include_pre: bool = False) -> None:
        super().__init__()
        self.repo = repo
        self.include_pre = include_pre

    def run(self) -> None:
        try:
            all_rels = fetch_latest_releases(self.repo, include_prerelease=True)
            if self.include_pre:
                shown = all_rels
            else:
                shown = [r for r in all_rels if not r.prerelease]
                if not shown:
                    shown = fetch_latest_releases(self.repo, include_prerelease=False)
            self.done.emit(shown, all_rels)
        except Exception as exc:
            self.failed.emit(str(exc))


class GitHubUpdateWorker(QThread):
    progress = Signal(int, int, float, str)
    done = Signal(bool, str)

    def __init__(self, release: ReleaseInfo, larp_dir: str) -> None:
        super().__init__()
        self.release = release
        self.larp_dir = larp_dir

    def run(self) -> None:
        try:
            ok, msg = apply_hot_update(
                self.release,
                self.larp_dir,
                progress_cb=lambda d, t, s, m: self.progress.emit(d, t, s, m),
            )
            self.done.emit(ok, msg)
        except Exception as exc:
            self.done.emit(False, str(exc))


class MenyooInstallWorker(QThread):
    progress = Signal(int, int, float, str)
    done = Signal(bool, str)

    def __init__(self, larp_dir: str, open_key: str, language: str) -> None:
        super().__init__()
        self.larp_dir = larp_dir
        self.open_key = open_key
        self.language = language

    def run(self) -> None:
        try:
            ok, msg = download_and_install_menyoo(
                self.larp_dir,
                open_key_name=self.open_key,
                language=self.language,
                progress_cb=lambda d, t, s, m: self.progress.emit(d, t, s, m),
            )
            self.done.emit(ok, msg)
        except Exception as exc:
            self.done.emit(False, str(exc))


class MainWindow(QMainWindow):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.hw = HardwareSnapshot()
        self.log_res = LogAnalysisResult()
        self.latest_release: ReleaseInfo | None = None
        self._available_releases: list[ReleaseInfo] = []
        self._auto_upgrade_after_check: bool = False
        self._gh_checked_once: bool = False
        self._hw_worker: HardwareScanWorker | None = None
        self._gh_check_worker: GitHubCheckWorker | None = None
        self._gh_upd_worker: GitHubUpdateWorker | None = None
        self._menyoo_worker: MenyooInstallWorker | None = None

        # Game launch session monitor
        self._launch_ts: float | None = None
        self._notified_3min: bool = False
        self._tray = QSystemTrayIcon(self)
        self._tray.setToolTip(APP_NAME)

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1180, 780)
        self.setMinimumSize(1020, 680)

        self.cfg = ConfigManager(self.state.get("larp_dir", ""), logger=self.log_message)

        self._build_ui()
        apply_windows_dark_titlebar(self)
        self._sync_all_views()

        # Background hardware & log refresh on startup
        self._trigger_hw_scan(slow=True)
        self._refresh_log_analysis()

        # Live timer for VRAM quick updates & game session tracking
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(4000)
        self._poll_timer.timeout.connect(self._on_poll_tick)
        self._poll_timer.start()

    # ── UI Construction ─────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("CentralRoot")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # Left Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(14, 18, 14, 12)
        sb_lay.setSpacing(6)

        brand_title = QLabel("LARP CONTROL")
        brand_title.setObjectName("BrandTitle")
        self.brand_ver_lbl = QLabel("LarpCity · 检测版本中...")
        self.brand_ver_lbl.setObjectName("BrandSub")
        sb_lay.addWidget(brand_title)
        sb_lay.addWidget(self.brand_ver_lbl)
        sb_lay.addSpacing(14)

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            ("⚡  概览与画质预设", 0),
            ("🧠  智能日志优化", 1),
            ("🎛  F10 参数同步", 2),
            ("🔄  路径与更新", 3),
            ("🛠  启动与工具箱", 4),
        ]
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setProperty("class", "NavButton")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, i=idx: self._switch_page(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch()

        # Quick launch button pinned near bottom of sidebar
        self.sidebar_launch_btn = QPushButton("▶  一键启动游戏")
        self.sidebar_launch_btn.setProperty("class", "PrimaryBtn")
        self.sidebar_launch_btn.setCursor(Qt.PointingHandCursor)
        self.sidebar_launch_btn.clicked.connect(self._launch_game)
        sb_lay.addWidget(self.sidebar_launch_btn)
        sb_lay.addSpacing(8)

        # Subtle muted sidebar signature
        sb_author = QPushButton("Author: lfeit · 合规声明")
        sb_author.setObjectName("SidebarFooterBtn")
        sb_author.setCursor(Qt.PointingHandCursor)
        sb_author.setToolTip(DISCLAIMER_SHORT)
        sb_author.clicked.connect(self._show_disclaimer)
        sb_lay.addWidget(sb_author)

        body.addWidget(sidebar)

        # Right stacked content workspace
        self.pages = QStackedWidget()
        self.pages.addWidget(self._wrap_scroll(self._build_overview_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_smart_opt_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_f10_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_paths_update_page()))
        self.pages.addWidget(self._wrap_scroll(self._build_toolbox_page()))
        body.addWidget(self.pages, 1)

        outer.addLayout(body, 1)

        # Collapsible bottom execution log console
        self.log_console = CollapsibleLogConsole()
        outer.addWidget(self.log_console)

        # Bottom Status Bar with low-opacity muted author disclaimer on far right
        status_bar = QFrame()
        status_bar.setStyleSheet(
            "background-color: #090C11; border-top: 1px solid #19212E;"
        )
        st_lay = QHBoxLayout(status_bar)
        st_lay.setContentsMargins(14, 4, 14, 4)

        self.play_status_lbl = QLabel("● 游戏未运行")
        self.play_status_lbl.setStyleSheet("font-size: 11px; color: #64748B;")
        st_lay.addWidget(self.play_status_lbl)
        st_lay.addStretch()

        footer_author = QPushButton(DISCLAIMER_SHORT)
        footer_author.setObjectName("AuthorFooterBtn")
        footer_author.setCursor(Qt.PointingHandCursor)
        footer_author.setToolTip("本工具仅用于本地参数配置与性能调优学习交流，不提供任何游戏本体资源，点击查看完整免责声明。")
        footer_author.clicked.connect(self._show_disclaimer)
        st_lay.addWidget(footer_author)

        outer.addWidget(status_bar)
        self._switch_page(0)

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        widget.setObjectName("ScrollPage")
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sa.setWidget(widget)
        return sa

    def _switch_page(self, idx: int) -> None:
        self.pages.setCurrentIndex(idx)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", "true" if i == idx else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if idx == 1:
            self._refresh_log_analysis()
        elif idx == 2:
            self._load_f10_into_ui()
        elif idx == 3 and not self._gh_checked_once:
            self._gh_checked_once = True
            self._check_github_updates()

    # ── Page 1: Hardware Overview & 6-Tier Segmented Presets ────────────────
    def _build_overview_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(16)

        hdr = QHBoxLayout()
        t = QLabel("硬件环境监控与画质预设")
        t.setProperty("class", "SectionTitle")
        ref_btn = QPushButton("刷新硬件检测")
        ref_btn.setProperty("class", "SecondaryBtn")
        ref_btn.clicked.connect(lambda: self._trigger_hw_scan(slow=True))
        hdr.addWidget(t)
        hdr.addStretch()
        hdr.addWidget(ref_btn)
        lay.addLayout(hdr)

        # 4 Hardware Metric Cards (2x2 grid)
        grid = QGridLayout()
        grid.setSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.card_cpu = MetricCard("处理器与系统环境", "检测中...", "CPU / RAM / Windows")
        self.card_gpu = MetricCard("显卡与驱动状态", "检测中...", "GPU / 驱动 / HAGS")
        self.card_vram = MetricCard("实时显存监控 (VRAM)", "检测中...", "桌面占用与剩余可用", show_bar=True)
        self.card_rebar = MetricCard("Resizable BAR (BAR1)", "检测中...", "PCIe 显存直写通道")

        grid.addWidget(self.card_cpu, 0, 0)
        grid.addWidget(self.card_gpu, 0, 1)
        grid.addWidget(self.card_vram, 1, 0)
        grid.addWidget(self.card_rebar, 1, 1)
        lay.addLayout(grid)

        # ReBAR + Background VRAM Hogs Action Strip
        env_card = QFrame()
        env_card.setProperty("class", "Card")
        ec_lay = QVBoxLayout(env_card)
        ec_lay.setContentsMargins(16, 13, 16, 13)
        ec_lay.setSpacing(10)

        ec_top = QHBoxLayout()
        ec_t = QLabel("后台高显存 / 虚拟显卡进程检测与 BIOS 加速")
        ec_t.setProperty("class", "CardTitle")
        self.bios_btn = QPushButton("查看 BIOS 修改指南 (ReBAR)")
        self.bios_btn.setProperty("class", "SecondaryBtn")
        self.bios_btn.clicked.connect(self._open_bios_dialog)
        self.clean_bg_btn = QPushButton("一键清理后台吃显存进程")
        self.clean_bg_btn.setProperty("class", "DangerBtn")
        self.clean_bg_btn.clicked.connect(self._clean_bg_processes)
        ec_top.addWidget(ec_t)
        ec_top.addStretch()
        ec_top.addWidget(self.bios_btn)
        ec_top.addWidget(self.clean_bg_btn)
        ec_lay.addLayout(ec_top)

        self.bg_apps_lbl = QLabel("正在扫描后台虚拟显示驱动与高显存占用进程...")
        self.bg_apps_lbl.setProperty("class", "Muted")
        self.bg_apps_lbl.setWordWrap(True)
        ec_lay.addWidget(self.bg_apps_lbl)
        lay.addWidget(env_card)

        # 6-Tier Independent Graphics Presets Card
        preset_card = QFrame()
        preset_card.setProperty("class", "CardAccent")
        pc_lay = QVBoxLayout(preset_card)
        pc_lay.setContentsMargins(18, 16, 18, 16)
        pc_lay.setSpacing(12)

        pc_hdr = QHBoxLayout()
        pc_title = QLabel("独立画质预设控制台（6 档一键切换）")
        pc_title.setProperty("class", "CardTitle")
        self.mode_indicator_badge = StatusBadge("当前模式：自定义画质预设", "blue")
        pc_hdr.addWidget(pc_title)
        pc_hdr.addStretch()
        pc_hdr.addWidget(self.mode_indicator_badge)
        pc_lay.addLayout(pc_hdr)

        seg_items = [(pid, GRAPHICS_PRESETS[pid]["short_label"]) for pid in PRESET_ORDER]
        self.preset_seg = SegmentedControl(seg_items)
        self.preset_seg.set_current(self.state.get("active_preset", "medium"))
        self.preset_seg.selectionChanged.connect(self._on_preset_selected)
        pc_lay.addWidget(self.preset_seg)

        self.preset_desc_lbl = QLabel()
        self.preset_desc_lbl.setWordWrap(True)
        self.preset_desc_lbl.setStyleSheet("font-size: 12.5px; color: #CBD5E1; padding: 4px 2px;")
        pc_lay.addWidget(self.preset_desc_lbl)

        self.preset_meta_lbl = QLabel()
        self.preset_meta_lbl.setProperty("class", "Muted")
        pc_lay.addWidget(self.preset_meta_lbl)

        tex_quick_row = QHBoxLayout()
        tex_quick_lbl = QLabel("地面/地形贴图发糊？一键解除默认流式池限制并修正 Mip 锐度：")
        tex_quick_lbl.setProperty("class", "Muted")
        self.home_tex_fix_btn = QPushButton("🎨 一键修复地形/材质模糊")
        self.home_tex_fix_btn.setProperty("class", "SecondaryBtn")
        self.home_tex_fix_btn.setCursor(Qt.PointingHandCursor)
        self.home_tex_fix_btn.clicked.connect(lambda: self._run_texture_repair(ultra_mode=False))
        tex_quick_row.addWidget(tex_quick_lbl, 1)
        tex_quick_row.addWidget(self.home_tex_fix_btn)
        pc_lay.addLayout(tex_quick_row)

        lay.addWidget(preset_card)

        # Dedicated VRAM stream_budget Adjustment Card (with Clear Explanation)
        sb_card = QFrame()
        sb_card.setProperty("class", "Card")
        sbl = QVBoxLayout(sb_card)
        sbl.setContentsMargins(18, 15, 18, 15)
        sbl.setSpacing(10)

        sb_hdr = QHBoxLayout()
        sb_hdr.addWidget(self._make_card_title("💾 显存流式预算调整（stream_budget）"))
        sb_hdr.addStretch()
        self.sb_current_badge = StatusBadge("当前：default", "blue")
        sb_hdr.addWidget(self.sb_current_badge)
        sbl.addLayout(sb_hdr)

        sb_slider_row = QHBoxLayout()
        sb_slider_row.addWidget(QLabel("流式池上限："))
        self.sb_slider = QSlider(Qt.Horizontal)
        self.sb_slider.setRange(36, 124)  # 36*50 = 1800 MB .. 124*50 = 6200 MB
        self.sb_slider.setValue(53)       # 2650 MB
        self.sb_val_lbl = QLabel("2650 MB")
        self.sb_val_lbl.setMinimumWidth(78)
        self.sb_val_lbl.setStyleSheet("font-weight: 700; color: #A3E635; font-size: 13px;")
        self.sb_slider.valueChanged.connect(lambda v: self.sb_val_lbl.setText(f"{v * 50} MB"))
        self.sb_apply_btn = QPushButton("应用此预算")
        self.sb_apply_btn.setProperty("class", "PrimaryBtn")
        self.sb_apply_btn.setCursor(Qt.PointingHandCursor)
        self.sb_apply_btn.clicked.connect(self._apply_stream_budget_slider)
        sb_slider_row.addWidget(self.sb_slider, 1)
        sb_slider_row.addWidget(self.sb_val_lbl)
        sb_slider_row.addWidget(self.sb_apply_btn)
        sbl.addLayout(sb_slider_row)

        sb_quick_row = QHBoxLayout()
        for label, val in [
            ("自动 (default)", "default"),
            ("6GB 卡 (2000)", "2000"),
            ("8GB 黄金值 (2300)", "2300"),
            ("12GB 卡 (4200)", "4200"),
            ("16GB+ 拉满 (5800)", "5800"),
        ]:
            b = QPushButton(label)
            b.setProperty("class", "SecondaryBtn")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _c=False, v=val: self._apply_stream_budget_quick(v))
            sb_quick_row.addWidget(b)
        sb_quick_row.addStretch()
        sbl.addLayout(sb_quick_row)

        sb_explain = QLabel(
            "📘 作用说明：stream_budget 决定游戏允许常驻显存的「地形、路面、建筑贴图与模型流式池」上限（写入 options.ini，重启游戏生效）。\n"
            "• 调太低 / 8GB 卡用 default（自动压到 2418 MB）：贴图池被压死、频繁拒绝加载 → 地面发糊、贴图来回变清又变糊。\n"
            "• 调太高（如 8GB 卡设 3400+ MB）：总显存冲破物理上限触发系统内存分页 → 撞车/切场景骤降到个位数帧甚至闪退。\n"
            "• 各显存建议安全线：6GB 选 2000~2200 ｜ 8GB（3060Ti/3070/4060）选 2500~2700 ｜ 12GB 选 4000~4500 ｜ 16GB+ 选 5500~6200。"
        )
        sb_explain.setWordWrap(True)
        sb_explain.setStyleSheet(
            "background-color: #0E131D; border: 1px solid #1E293B; border-radius: 8px;"
            "padding: 10px 12px; font-size: 12px; color: #CBD5E1; line-height: 1.45;"
        )
        sbl.addWidget(sb_explain)
        lay.addWidget(sb_card)

        # Prominent DLSS Frame Generation & DLSS Super Resolution Quick Card
        home_dlss_card = QFrame()
        home_dlss_card.setProperty("class", "CardWarn")
        hd_lay = QVBoxLayout(home_dlss_card)
        hd_lay.setContentsMargins(18, 15, 18, 15)
        hd_lay.setSpacing(10)

        hd_top = QHBoxLayout()
        hd_title = QLabel("⚡ 强制开启 DLSS 补帧（RTX 20/30/40/50 全系）与 DLSS 超分快捷控制")
        hd_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #FDE68A;")
        self.home_dlss_fg_badge = StatusBadge("检测中...", "gray")
        hd_top.addWidget(hd_title)
        hd_top.addStretch()
        hd_top.addWidget(self.home_dlss_fg_badge)
        hd_lay.addLayout(hd_top)

        self.home_dlss_desc = QLabel(
            "双通道强制写入 settings.ini ([picture]) + launch.ps1 最高优先级环境变量（自动校验 nvngx_dlss.dll、HAGS 与补帧组件，解决开启没效果的问题）。"
        )
        self.home_dlss_desc.setProperty("class", "Muted")
        self.home_dlss_desc.setWordWrap(True)
        hd_lay.addWidget(self.home_dlss_desc)

        hd_btns = QHBoxLayout()
        self.home_force_dlss_fg_btn = QPushButton("⚡ 强制开启 DLSS 补帧")
        self.home_force_dlss_fg_btn.setProperty("class", "PrimaryBtn")
        self.home_force_dlss_fg_btn.setCursor(Qt.PointingHandCursor)
        self.home_force_dlss_fg_btn.clicked.connect(self._on_home_dlss_fg_btn_clicked)

        self.home_force_dlss_sr_btn = QPushButton("强制开启 DLSS 超分 (Preset K)")
        self.home_force_dlss_sr_btn.setProperty("class", "SecondaryBtn")
        self.home_force_dlss_sr_btn.setCursor(Qt.PointingHandCursor)
        self.home_force_dlss_sr_btn.clicked.connect(self._force_enable_dlss_upscaler)

        self.home_import_mfg_btn = QPushButton("📦 导入补帧/DLSS 组件")
        self.home_import_mfg_btn.setProperty("class", "SecondaryBtn")
        self.home_import_mfg_btn.setCursor(Qt.PointingHandCursor)
        self.home_import_mfg_btn.clicked.connect(self._import_mfg_components)

        self.home_risk_info_btn = QPushButton("查看 4 项补帧风险说明")
        self.home_risk_info_btn.setProperty("class", "SecondaryBtn")
        self.home_risk_info_btn.setCursor(Qt.PointingHandCursor)
        self.home_risk_info_btn.clicked.connect(self._preview_rtx30_risk_dialog)

        hd_btns.addWidget(self.home_force_dlss_fg_btn)
        hd_btns.addWidget(self.home_force_dlss_sr_btn)
        hd_btns.addWidget(self.home_import_mfg_btn)
        hd_btns.addWidget(self.home_risk_info_btn)
        hd_btns.addStretch()
        hd_lay.addLayout(hd_btns)

        lay.addWidget(home_dlss_card)
        lay.addStretch()
        return page

    # ── Page 2: Log-Gated Smart Optimization + RTX 30 DLSS FG ───────────────
    def _build_smart_opt_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(16)

        hdr = QHBoxLayout()
        t = QLabel("基于真实运行日志的一键智能优化")
        t.setProperty("class", "SectionTitle")
        rescan_btn = QPushButton("重新扫描日志")
        rescan_btn.setProperty("class", "SecondaryBtn")
        rescan_btn.clicked.connect(self._refresh_log_analysis)
        hdr.addWidget(t)
        hdr.addStretch()
        hdr.addWidget(rescan_btn)
        lay.addLayout(hdr)

        # Log Gatekeeper Card
        gate_card = QFrame()
        gate_card.setProperty("class", "Card")
        g_lay = QVBoxLayout(gate_card)
        g_lay.setContentsMargins(18, 16, 18, 16)
        g_lay.setSpacing(10)

        g_top = QHBoxLayout()
        g_title = QLabel("日志门禁与瓶颈诊断（Log Gatekeeper）")
        g_title.setProperty("class", "CardTitle")
        self.gate_badge = StatusBadge("未检测", "gray")
        g_top.addWidget(g_title)
        g_top.addStretch()
        g_top.addWidget(self.gate_badge)
        g_lay.addLayout(g_top)

        self.gate_msg_lbl = QLabel()
        self.gate_msg_lbl.setWordWrap(True)
        self.gate_msg_lbl.setStyleSheet("font-size: 12.5px; color: #CBD5E1;")
        g_lay.addWidget(self.gate_msg_lbl)

        self.telemetry_summary_lbl = QLabel()
        self.telemetry_summary_lbl.setProperty("class", "Muted")
        self.telemetry_summary_lbl.setWordWrap(True)
        g_lay.addWidget(self.telemetry_summary_lbl)

        self.findings_lbl = QLabel()
        self.findings_lbl.setWordWrap(True)
        self.findings_lbl.setStyleSheet(
            "background-color: #0E131D; border: 1px solid #1E293B; border-radius: 8px;"
            "padding: 10px 12px; font-size: 12px; color: #E2E8F0;"
        )
        g_lay.addWidget(self.findings_lbl)

        g_btn_row = QHBoxLayout()
        self.smart_opt_btn = QPushButton("✨ 一键应用日志智能推荐方案")
        self.smart_opt_btn.setProperty("class", "PrimaryBtn")
        self.smart_opt_btn.setEnabled(False)
        self.smart_opt_btn.clicked.connect(self._apply_smart_recommendation)
        g_btn_row.addWidget(self.smart_opt_btn)
        g_btn_row.addStretch()
        g_lay.addLayout(g_btn_row)
        lay.addWidget(gate_card)

        # Dual-Mode Switch Card
        mode_card = QFrame()
        mode_card.setProperty("class", "Card")
        m_lay = QVBoxLayout(mode_card)
        m_lay.setContentsMargins(18, 15, 18, 15)
        m_lay.setSpacing(10)

        m_title = QLabel("优化策略双模式自由切换")
        m_title.setProperty("class", "CardTitle")
        m_sub = QLabel(
            "随时在“日志智能推荐”与“手动 6 档画质预设”间无缝切换：追求全程稳帧不糊选模式 A，追求自定义高画质选模式 B。"
        )
        m_sub.setProperty("class", "Muted")
        m_sub.setWordWrap(True)

        self.dual_mode_seg = SegmentedControl(
            [
                ("recommended", "模式 A：使用日志智能推荐设置（稳帧防爆显存）"),
                ("preset", "模式 B：不使用推荐设置（采用自定义 6 档画质预设）"),
            ]
        )
        self.dual_mode_seg.set_current(self.state.get("optimization_mode", "preset"))
        self.dual_mode_seg.selectionChanged.connect(self._on_dual_mode_changed)

        m_lay.addWidget(m_title)
        m_lay.addWidget(m_sub)
        m_lay.addWidget(self.dual_mode_seg)
        lay.addWidget(mode_card)

        # RTX 30 Series Forced DLSS Frame Generation Card
        fg_card = QFrame()
        fg_card.setProperty("class", "CardWarn")
        fg_lay = QVBoxLayout(fg_card)
        fg_lay.setContentsMargins(18, 16, 18, 16)
        fg_lay.setSpacing(10)

        fg_top = QHBoxLayout()
        fg_left = QVBoxLayout()
        fg_title = QLabel("RTX 30 系显卡专属：强制开启 DLSS 补帧（Frame Generation）")
        fg_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #FDE68A;")
        self.rtx30_status_lbl = QLabel("正在识别显卡型号与 Streamline / MFGUnlocker 组件...")
        self.rtx30_status_lbl.setProperty("class", "Muted")
        self.rtx30_status_lbl.setWordWrap(True)
        fg_left.addWidget(fg_title)
        fg_left.addWidget(self.rtx30_status_lbl)

        self.rtx30_fg_switch = ToggleSwitch(
            checked=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            intercept_on=True,
        )
        self.rtx30_fg_switch.clickedWithIntent.connect(self._on_rtx30_fg_intent)

        fg_top.addLayout(fg_left, 1)
        fg_top.addSpacing(14)
        self.rtx30_fg_action_btn = QPushButton("⚡ 强制开启 DLSS 补帧")
        self.rtx30_fg_action_btn.setProperty("class", "PrimaryBtn")
        self.rtx30_fg_action_btn.setCursor(Qt.PointingHandCursor)
        self.rtx30_fg_action_btn.clicked.connect(self._on_home_dlss_fg_btn_clicked)
        fg_top.addWidget(self.rtx30_fg_action_btn, 0, Qt.AlignVCenter)
        fg_top.addSpacing(8)
        fg_top.addWidget(self.rtx30_fg_switch, 0, Qt.AlignVCenter)
        fg_lay.addLayout(fg_top)

        fg_note = QLabel(
            "说明：点击开启时将弹出 4 项安全风险确认弹窗（HAGS、额外显存、基础帧率延迟、兼容性）。关闭时将自动回退至低开销原生 FSR 3.1.6 补帧。"
        )
        fg_note.setProperty("class", "Muted")
        fg_note.setWordWrap(True)
        fg_lay.addWidget(fg_note)
        lay.addWidget(fg_card)

        lay.addStretch()
        return page

    # ── Page 3: In-Game F10 Visual Sync Panel ───────────────────────────────
    def _build_f10_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(14)

        hdr = QHBoxLayout()
        t = QLabel("游戏内 F10 与键鼠参数可视化同步")
        t.setProperty("class", "SectionTitle")
        reload_btn = QPushButton("从本地重新读取")
        reload_btn.setProperty("class", "SecondaryBtn")
        reload_btn.clicked.connect(self._load_f10_into_ui)
        save_btn = QPushButton("应用并保存配置")
        save_btn.setProperty("class", "PrimaryBtn")
        save_btn.clicked.connect(self._save_f10_from_ui)
        hdr.addWidget(t)
        hdr.addStretch()
        hdr.addWidget(reload_btn)
        hdr.addWidget(save_btn)
        lay.addLayout(hdr)

        sub = QLabel("无论当前处于“智能推荐模式”还是“六档预设”，均可在此对 F10 核心图形、流式预算与键鼠操控进行细节微调（写入前自动备份）。")
        sub.setProperty("class", "Muted")
        lay.addWidget(sub)

        # Graphics & Upscaling Dropdowns Card
        card = QFrame()
        card.setProperty("class", "Card")
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)

        self._f10_combos: dict[str, QComboBox] = {}
        dropdown_fields = [
            ("resolution", "输出分辨率", ["default", "3840x2160", "3440x1440", "2560x1440", "1920x1080", "1664x936", "1280x720"]),
            ("scaling_mode", "原生渲染比例 (关闭超分时)", ["default", "1/1", "11/12", "5/6", "3/4", "2/3", "1/2"]),
            ("upscaler", "超分辨率引擎 (DLSS / FSR)", ["default", "dlss", "fsr", "off"]),
            ("upscaler_mode", "超分画质档位", ["default", "native", "ultra quality", "quality", "balanced", "performance", "ultra performance"]),
            ("frame_generation", "帧生成倍率", ["default", "off", "2x", "3x", "4x"]),
            ("frame_generator", "帧生成后端引擎", ["default", "dlss", "fsr", "mvfg"]),
            ("reflex", "NVIDIA Reflex 低延迟", ["default", "off", "on", "boost"]),
            ("texture_detail", "流式贴图细节", ["default", "full", "1 level down", "2 levels down"]),
            ("texture_upgrades_a_frame", "每帧最大贴图升级数", ["default", "1", "2", "5", "10", "20", "40"]),
            ("first_person", "第一人称视角", ["default", "off", "on"]),
        ]
        for i, (key, label_txt, opts) in enumerate(dropdown_fields):
            row = i // 2
            col = (i % 2) * 2
            lbl = QLabel(label_txt)
            lbl.setStyleSheet("font-size: 12px; color: #CBD5E1;")
            cb = QComboBox()
            cb.addItems(opts)
            self._f10_combos[key] = cb
            grid.addWidget(lbl, row, col)
            grid.addWidget(cb, row, col + 1)

        # Extra rows: Frame Rate, Stream Budget, DLSS Preset, Kept Mips Cap
        base_r = (len(dropdown_fields) + 1) // 2
        self.f10_fps_cb = QComboBox()
        self.f10_fps_cb.addItems(["30", "40", "60"])
        self.f10_stream_edit = QLineEdit()
        self.f10_stream_edit.setPlaceholderText("default 或 MB 数值（如 2650 / 3200）")

        self.f10_dlss_preset_cb = QComboBox()
        self.f10_dlss_preset_cb.addItems(["K", "E", "M", "C", "F", "J"])
        self.f10_kept_mips_edit = QLineEdit()
        self.f10_kept_mips_edit.setPlaceholderText("留空不限制，或 256 / 384 / 512")

        grid.addWidget(QLabel("目标帧率上限 (options.ini)"), base_r, 0)
        grid.addWidget(self.f10_fps_cb, base_r, 1)
        grid.addWidget(QLabel("流式显存预算 stream_budget (MB)"), base_r, 2)
        grid.addWidget(self.f10_stream_edit, base_r, 3)

        grid.addWidget(QLabel("DLSS 模型预设 (推荐 K / E)"), base_r + 1, 0)
        grid.addWidget(self.f10_dlss_preset_cb, base_r + 1, 1)
        grid.addWidget(QLabel("着色器/残留 Mip 缓存上限 (MB)"), base_r + 1, 2)
        grid.addWidget(self.f10_kept_mips_edit, base_r + 1, 3)

        lay.addWidget(card)

        # Sliders & Toggle Switches Card (Sharpening, Exposure EV, CVV, Motion Blur, VRS, Particle Shadows)
        slider_card = QFrame()
        slider_card.setProperty("class", "Card")
        sl_lay = QVBoxLayout(slider_card)
        sl_lay.setContentsMargins(18, 15, 18, 15)
        sl_lay.setSpacing(12)
        sl_lay.addWidget(self._make_card_title("精细滑块与功能开关"))

        # Sharpening slider: 0 (off) .. 10 (1.0)
        sh_row = QHBoxLayout()
        sh_row.addWidget(QLabel("超分锐化强度："))
        self.f10_sharp_slider = QSlider(Qt.Horizontal)
        self.f10_sharp_slider.setRange(0, 10)
        self.f10_sharp_val_lbl = QLabel("0.2")
        self.f10_sharp_val_lbl.setMinimumWidth(46)
        self.f10_sharp_val_lbl.setStyleSheet("font-weight: 700; color: #A3E635;")
        self.f10_sharp_slider.valueChanged.connect(
            lambda v: self.f10_sharp_val_lbl.setText("off" if v == 0 else f"{v / 10:.1f}".rstrip("0").rstrip("."))
        )
        sh_row.addWidget(self.f10_sharp_slider, 1)
        sh_row.addWidget(self.f10_sharp_val_lbl)
        sl_lay.addLayout(sh_row)

        # Exposure EV slider: -8 .. +8 mapped to -2.0 .. +2.0 step 0.25
        ev_row = QHBoxLayout()
        ev_row.addWidget(QLabel("画面曝光补偿 (EV)："))
        self.f10_ev_slider = QSlider(Qt.Horizontal)
        self.f10_ev_slider.setRange(-8, 8)
        self.f10_ev_val_lbl = QLabel("0.0 EV")
        self.f10_ev_val_lbl.setMinimumWidth(56)
        self.f10_ev_val_lbl.setStyleSheet("font-weight: 700; color: #38BDF8;")
        self.f10_ev_slider.valueChanged.connect(self._on_ev_slider_changed)
        ev_row.addWidget(self.f10_ev_slider, 1)
        ev_row.addWidget(self.f10_ev_val_lbl)
        sl_lay.addLayout(ev_row)

        # Modern Toggle Switches Grid (2x2)
        sw_grid = QGridLayout()
        sw_grid.setHorizontalSpacing(24)
        sw_grid.setVerticalSpacing(10)
        self.sw_nvapi_cvv = ToggleSwitch(True)
        self.sw_motion_blur = ToggleSwitch(False)
        self.sw_vrs = ToggleSwitch(False)
        self.sw_particle_shadows = ToggleSwitch(False)

        sw_items = [
            ("NVAPI CPU 直写显存 (nvapi_cvv)", self.sw_nvapi_cvv),
            ("动态模糊 (motion_blur)", self.sw_motion_blur),
            ("可变速率着色 (vrs_enabled)", self.sw_vrs),
            ("粒子阴影 (shadow_particle_shadows)", self.sw_particle_shadows),
        ]
        for idx, (lbl_txt, sw) in enumerate(sw_items):
            r, c = idx // 2, (idx % 2) * 2
            sw_grid.addWidget(QLabel(lbl_txt), r, c)
            sw_grid.addWidget(sw, r, c + 1, Qt.AlignRight)
        sl_lay.addLayout(sw_grid)
        lay.addWidget(slider_card)

        # Controls & First-Person Lock Card
        ctrl_card = QFrame()
        ctrl_card.setProperty("class", "Card")
        c_lay = QVBoxLayout(ctrl_card)
        c_lay.setContentsMargins(18, 14, 18, 14)
        c_lay.setSpacing(10)

        ct = QLabel("键鼠操控与第一人称冲突修复（源自实战经验集成）")
        ct.setProperty("class", "CardTitle")
        c_lay.addWidget(ct)

        self.chk_kb_drive = QCheckBox("开启 W / S 键盘油门刹车（keyboard_driving = 1）")
        self.chk_lmb_melee = QCheckBox("开启空手鼠标左键挥拳攻击（lmb_melee = 1，防止更新后失效）")
        self.chk_lock_fp = QCheckBox("彻底锁定关闭第一人称视角（同时锁定 Larp F7 并解绑 WorldSmith F5 冲突热键）")
        for chk in (self.chk_kb_drive, self.chk_lmb_melee, self.chk_lock_fp):
            chk.setStyleSheet("font-size: 12.5px; color: #E2E8F0;")
            c_lay.addWidget(chk)

        lay.addWidget(ctrl_card)
        lay.addStretch()
        return page

    # ── Page 4: Path Management, GitHub Updater & Backups ───────────────────
    def _build_paths_update_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(16)

        t = QLabel("目录管理、GitHub 一键升级与安全备份")
        t.setProperty("class", "SectionTitle")
        lay.addWidget(t)

        # Directory Binding Card
        dir_card = QFrame()
        dir_card.setProperty("class", "Card")
        d_lay = QVBoxLayout(dir_card)
        d_lay.setContentsMargins(18, 16, 18, 16)
        d_lay.setSpacing(10)

        d_lay.addWidget(self._make_card_title("目录管理中心"))

        r1 = QHBoxLayout()
        r1.addWidget(QLabel("LARP 启动器目录："))
        self.path_larp_edit = QLineEdit(self.state.get("larp_dir", ""))
        b_larp = QPushButton("重新绑定")
        b_larp.setProperty("class", "SecondaryBtn")
        b_larp.clicked.connect(self._rebind_larp_dir)
        r1.addWidget(self.path_larp_edit, 1)
        r1.addWidget(b_larp)
        d_lay.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("GTA6 游戏根目录："))
        self.path_game_edit = QLineEdit(self.state.get("game_dir", ""))
        b_game = QPushButton("重新绑定")
        b_game.setProperty("class", "SecondaryBtn")
        b_game.clicked.connect(self._rebind_game_dir)
        r2.addWidget(self.path_game_edit, 1)
        r2.addWidget(b_game)
        d_lay.addLayout(r2)

        quick = QHBoxLayout()
        for label, getter in [
            ("📂 打开 LARP 目录", lambda: self.state.get("larp_dir", "")),
            ("🎮 打开 GTA6 目录", lambda: self.state.get("game_dir", "")),
            ("⚙ 打开配置目录", lambda: str(Path(self.state.get("larp_dir", "")) / "data" / "7952987A")),
            ("📄 打开日志目录", lambda: str(Path(self.state.get("larp_dir", "")) / "logs")),
            ("🛡 打开备份目录", lambda: str(Path(self.state.get("larp_dir", "")) / "backup")),
        ]:
            btn = QPushButton(label)
            btn.setProperty("class", "SecondaryBtn")
            btn.clicked.connect(lambda _c=False, g=getter: self._open_folder(g()))
            quick.addWidget(btn)
        d_lay.addLayout(quick)
        lay.addWidget(dir_card)

        # GitHub One-Click Upgrade Card
        gh_card = QFrame()
        gh_card.setProperty("class", "Card")
        gh_lay = QVBoxLayout(gh_card)
        gh_lay.setContentsMargins(18, 16, 18, 16)
        gh_lay.setSpacing(10)

        gh_top = QHBoxLayout()
        gh_top.addWidget(self._make_card_title("GitHub Releases 一键热更新（严格保留个人配置与日志）"))
        self.gh_ver_badge = StatusBadge("未检查更新", "gray")
        gh_top.addStretch()
        gh_top.addWidget(self.gh_ver_badge)
        gh_lay.addLayout(gh_top)

        repo_row = QHBoxLayout()
        repo_row.addWidget(QLabel("自定义 GitHub 仓库 (owner/repo)："))
        self.gh_repo_edit = QLineEdit(self.state.get("github_repo", DEFAULT_GITHUB_REPO))
        repo_row.addWidget(self.gh_repo_edit, 1)
        gh_lay.addLayout(repo_row)

        gh_ver_row = QHBoxLayout()
        gh_ver_row.addWidget(QLabel("选择目标更新版本："))
        self.gh_ver_combo = QComboBox()
        self.gh_ver_combo.addItem("（尚未获取列表，点击右侧检查或直接点一键热更新）")
        self.gh_ver_combo.currentIndexChanged.connect(self._on_gh_ver_selected)
        gh_ver_row.addWidget(self.gh_ver_combo, 1)
        gh_lay.addLayout(gh_ver_row)

        gh_act_row = QHBoxLayout()
        self.gh_pre_chk = QCheckBox("包含预发布测试版 (Pre-release，如 v1.3.0-rc.1)")
        self.gh_pre_chk.toggled.connect(lambda _c: self._check_github_updates())
        self.gh_check_btn = QPushButton("检查最新版本")
        self.gh_check_btn.setProperty("class", "SecondaryBtn")
        self.gh_check_btn.clicked.connect(self._check_github_updates)
        self.gh_upgrade_btn = QPushButton("🚀 一键热更新")
        self.gh_upgrade_btn.setProperty("class", "PrimaryBtn")
        self.gh_upgrade_btn.setCursor(Qt.PointingHandCursor)
        self.gh_upgrade_btn.setEnabled(True)
        self.gh_upgrade_btn.clicked.connect(self._run_github_upgrade)

        gh_act_row.addWidget(self.gh_pre_chk)
        gh_act_row.addStretch()
        gh_act_row.addWidget(self.gh_check_btn)
        gh_act_row.addWidget(self.gh_upgrade_btn)
        gh_lay.addLayout(gh_act_row)

        self.gh_info_lbl = QLabel("点击【检查最新版本】比对本地版本与 GitHub Releases 远程发行版。")
        self.gh_info_lbl.setProperty("class", "Muted")
        self.gh_info_lbl.setWordWrap(True)
        self.gh_bar = QProgressBar()
        self.gh_bar.setRange(0, 100)
        self.gh_bar.setValue(0)
        self.gh_bar.setFixedHeight(9)
        gh_lay.addWidget(self.gh_info_lbl)
        gh_lay.addWidget(self.gh_bar)
        lay.addWidget(gh_card)

        # Backup & Recovery Card
        bak_card = QFrame()
        bak_card.setProperty("class", "Card")
        b_lay = QVBoxLayout(bak_card)
        b_lay.setContentsMargins(18, 15, 18, 15)
        b_lay.setSpacing(10)
        b_lay.addWidget(self._make_card_title("配置文件自动备份与一键还原"))
        self.bak_info_lbl = QLabel()
        self.bak_info_lbl.setProperty("class", "Muted")
        b_lay.addWidget(self.bak_info_lbl)

        b_row = QHBoxLayout()
        b_manual = QPushButton("立即手动备份当前配置")
        b_manual.setProperty("class", "SecondaryBtn")
        b_manual.clicked.connect(self._manual_backup)
        b_restore = QPushButton("一键还原最近一次备份")
        b_restore.setProperty("class", "SecondaryBtn")
        b_restore.clicked.connect(self._restore_latest_backup)
        b_reset = QPushButton("一键恢复默认配置")
        b_reset.setProperty("class", "DangerBtn")
        b_reset.clicked.connect(self._restore_defaults)
        b_row.addWidget(b_manual)
        b_row.addWidget(b_restore)
        b_row.addWidget(b_reset)
        b_row.addStretch()
        b_lay.addLayout(b_row)
        lay.addWidget(bak_card)

        lay.addStretch()
        return page

    # ── Page 5: Launch & Utility Toolbox ────────────────────────────────────
    def _build_toolbox_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 22)
        lay.setSpacing(16)

        t = QLabel("游戏启动器与实用工具箱")
        t.setProperty("class", "SectionTitle")
        lay.addWidget(t)

        # Launch Options Card
        l_card = QFrame()
        l_card.setProperty("class", "CardAccent")
        ll = QVBoxLayout(l_card)
        ll.setContentsMargins(18, 16, 18, 16)
        ll.setSpacing(10)
        ll.addWidget(self._make_card_title("一键启动游戏（内置游玩时长监测与日志就绪提醒）"))

        opt_row = QHBoxLayout()
        opt_row.addWidget(QLabel("模拟主机配置："))
        self.launch_console_cb = QComboBox()
        self.launch_console_cb.addItems(["Xbox Series X (series-x.cmd)", "Xbox Series S (series-s.cmd)"])
        if self.state.get("console_mode") == "series-s":
            self.launch_console_cb.setCurrentIndex(1)
        opt_row.addWidget(self.launch_console_cb)
        opt_row.addStretch()
        ll.addLayout(opt_row)

        self.chk_skip_intro = QCheckBox("跳过游戏开场动画（默认 -skipToIIS）")
        self.chk_skip_intro.setChecked(bool(self.state.get("skip_intro", True)))
        self.chk_auto_clean = QCheckBox("启动前自动清理后台高显存虚拟屏进程（MuMu / 向日葵 / GameViewer）")
        self.chk_auto_clean.setChecked(bool(self.state.get("auto_clean_bg_on_launch", False)))
        ll.addWidget(self.chk_skip_intro)
        ll.addWidget(self.chk_auto_clean)

        extra_row = QHBoxLayout()
        extra_row.addWidget(QLabel("附加启动参数（可选）："))
        self.extra_args_edit = QLineEdit()
        self.extra_args_edit.setPlaceholderText("例如：-Intro 或留空")
        extra_row.addWidget(self.extra_args_edit, 1)
        ll.addLayout(extra_row)

        launch_btn = QPushButton("▶  立即启动游戏")
        launch_btn.setProperty("class", "PrimaryBtn")
        launch_btn.setMinimumHeight(38)
        launch_btn.clicked.connect(self._launch_game)
        ll.addWidget(launch_btn)
        lay.addWidget(l_card)

        # Terrain & Texture Blur Repair Card
        tex_card = QFrame()
        tex_card.setProperty("class", "Card")
        tl = QVBoxLayout(tex_card)
        tl.setContentsMargins(18, 16, 18, 16)
        tl.setSpacing(10)

        t_hdr = QHBoxLayout()
        t_hdr.addWidget(self._make_card_title("🎨 地形与材质模糊一键修复（Terrain & Texture Repair）"))
        t_hdr.addStretch()
        self.tex_fix_badge = StatusBadge("自动备份保护", "green")
        t_hdr.addWidget(self.tex_fix_badge)
        tl.addLayout(t_hdr)

        t_desc = QLabel(
            "专治 GTA6 地形发糊、贴图反复降级加载：自动解除默认过低的 stream_budget 限制，开启负值 Mip 锐度偏移 (texture_level_bias = -1)、"
            "全精度流式材质、加快每帧贴图升级速度并开启地面深层/视差细节（8GB 显卡自动平衡次要特效显存防止掉帧）。"
        )
        t_desc.setProperty("class", "Muted")
        t_desc.setWordWrap(True)
        tl.addWidget(t_desc)

        t_row = QHBoxLayout()
        t_row.addWidget(QLabel("修复策略："))
        self.tex_mode_cb = QComboBox()
        self.tex_mode_cb.addItems([
            "智能适配显存（推荐：8GB 卡自动调至 2650MB 防爆 + 负值 Mip 锐化）",
            "大显存高清拉满（适合 12GB/16GB+ 显卡：5800MB 预算 + 超高流式）",
        ])
        t_row.addWidget(self.tex_mode_cb, 1)
        self.tool_tex_fix_btn = QPushButton("🎨 立即修复地形材质模糊")
        self.tool_tex_fix_btn.setProperty("class", "PrimaryBtn")
        self.tool_tex_fix_btn.setCursor(Qt.PointingHandCursor)
        self.tool_tex_fix_btn.clicked.connect(
            lambda: self._run_texture_repair(ultra_mode=(self.tex_mode_cb.currentIndex() == 1))
        )
        t_row.addWidget(self.tool_tex_fix_btn)
        tl.addLayout(t_row)
        lay.addWidget(tex_card)

        # Trainer Manager & One-Click Switcher Card (Menyoo DX12 / WorldSmith)
        tr_card = QFrame()
        tr_card.setProperty("class", "Card")
        trl = QVBoxLayout(tr_card)
        trl.setContentsMargins(18, 16, 18, 16)
        trl.setSpacing(10)

        tr_hdr = QHBoxLayout()
        tr_hdr.addWidget(self._make_card_title("🎮 游戏修改器管理与一键换装（Menyoo DX12 / WorldSmith）"))
        tr_hdr.addStretch()
        self.trainer_badge = StatusBadge("检测中...", "gray")
        tr_hdr.addWidget(self.trainer_badge)
        trl.addLayout(tr_hdr)

        self.trainer_info_lbl = QLabel(
            "采用官方 mods\\MenyooDX12.dll 兼容模式部署，不改动 bin\\dxgi.dll，与 DLSS 补帧完美共存；自动备份旧修改器，随时一键互切。"
        )
        self.trainer_info_lbl.setProperty("class", "Muted")
        self.trainer_info_lbl.setWordWrap(True)
        trl.addWidget(self.trainer_info_lbl)

        tr_cfg_row = QHBoxLayout()
        tr_cfg_row.addWidget(QLabel("Menyoo 呼出热键："))
        self.menyoo_key_cb = QComboBox()
        self.menyoo_key_cb.addItems(["F8", "F4", "Insert", "F7"])
        tr_cfg_row.addWidget(self.menyoo_key_cb)
        tr_cfg_row.addSpacing(12)
        tr_cfg_row.addWidget(QLabel("界面语言："))
        self.menyoo_lang_cb = QComboBox()
        self.menyoo_lang_cb.addItems(["zh-CN", "en-US"])
        tr_cfg_row.addWidget(self.menyoo_lang_cb)
        self.menyoo_save_cfg_btn = QPushButton("应用热键/语言")
        self.menyoo_save_cfg_btn.setProperty("class", "SecondaryBtn")
        self.menyoo_save_cfg_btn.setCursor(Qt.PointingHandCursor)
        self.menyoo_save_cfg_btn.clicked.connect(self._save_menyoo_cfg)
        tr_cfg_row.addWidget(self.menyoo_save_cfg_btn)
        tr_cfg_row.addStretch()
        trl.addLayout(tr_cfg_row)

        tr_btn_row = QHBoxLayout()
        self.btn_install_menyoo = QPushButton("⚡ 一键换装 Menyoo DX12（内置免下载）")
        self.btn_install_menyoo.setProperty("class", "PrimaryBtn")
        self.btn_install_menyoo.setCursor(Qt.PointingHandCursor)
        self.btn_install_menyoo.clicked.connect(self._install_menyoo_offline)

        self.btn_switch_ws = QPushButton("🔄 一键换装 WorldSmith（内置免下载）")
        self.btn_switch_ws.setProperty("class", "SecondaryBtn")
        self.btn_switch_ws.setCursor(Qt.PointingHandCursor)
        self.btn_switch_ws.clicked.connect(self._switch_to_worldsmith)

        self.btn_online_menyoo = QPushButton("🌐 在线更新 Menyoo")
        self.btn_online_menyoo.setProperty("class", "SecondaryBtn")
        self.btn_online_menyoo.setCursor(Qt.PointingHandCursor)
        self.btn_online_menyoo.clicked.connect(self._install_menyoo_github)

        self.btn_import_menyoo = QPushButton("📦 本地导入")
        self.btn_import_menyoo.setProperty("class", "SecondaryBtn")
        self.btn_import_menyoo.setCursor(Qt.PointingHandCursor)
        self.btn_import_menyoo.clicked.connect(self._import_menyoo_zip)

        self.btn_disable_trainer = QPushButton("停用/备份")
        self.btn_disable_trainer.setProperty("class", "DangerBtn")
        self.btn_disable_trainer.setCursor(Qt.PointingHandCursor)
        self.btn_disable_trainer.clicked.connect(self._disable_trainers)

        tr_btn_row.addWidget(self.btn_install_menyoo)
        tr_btn_row.addWidget(self.btn_switch_ws)
        tr_btn_row.addWidget(self.btn_online_menyoo)
        tr_btn_row.addWidget(self.btn_import_menyoo)
        tr_btn_row.addWidget(self.btn_disable_trainer)
        tr_btn_row.addStretch()
        trl.addLayout(tr_btn_row)

        self.trainer_bar = QProgressBar()
        self.trainer_bar.setRange(0, 100)
        self.trainer_bar.setValue(0)
        self.trainer_bar.setFixedHeight(8)
        self.trainer_bar.setVisible(False)
        trl.addWidget(self.trainer_bar)

        tr_tip = QLabel(
            "💡 Menyoo 跳过检查点位置：进游戏按 F8 → 其他选项 → 任务启动器 → 跳过当前任务阶段/检查点（按 Tab 可置顶到主菜单收藏夹）。"
        )
        tr_tip.setWordWrap(True)
        tr_tip.setStyleSheet(
            "background-color: #0E131D; border: 1px solid #1E293B; border-radius: 8px;"
            "padding: 8px 12px; font-size: 12px; color: #94A3B8;"
        )
        trl.addWidget(tr_tip)
        lay.addWidget(tr_card)

        # Utility Tools Card
        u_card = QFrame()
        u_card.setProperty("class", "Card")
        ul = QVBoxLayout(u_card)
        ul.setContentsMargins(18, 16, 18, 16)
        ul.setSpacing(12)
        ul.addWidget(self._make_card_title("系统维护与着色器缓存工具"))

        # Shader Cache Cleaner
        sc_row = QHBoxLayout()
        sc_info = QLabel("清理损坏或过期的 DirectX / NVIDIA 驱动着色器缓存（解决更新后莫名卡顿/掉帧）。")
        sc_info.setProperty("class", "Muted")
        sc_info.setWordWrap(True)
        self.chk_clear_larp_pipe = QCheckBox("同时清理 Larp pipelines 缓存（下次需重编译）")
        sc_btn = QPushButton("🧹 一键清理着色器缓存")
        sc_btn.setProperty("class", "DangerBtn")
        sc_btn.clicked.connect(self._clear_shader_cache)
        sc_row.addWidget(sc_info, 1)
        sc_row.addWidget(sc_btn)
        ul.addLayout(sc_row)
        ul.addWidget(self.chk_clear_larp_pipe)

        # NVIDIA Shader Heap Profile Check
        nv_row = QHBoxLayout()
        self.nv_heap_lbl = QLabel("NVIDIA 着色器堆（防止 0x887A0005 崩溃）：未查询")
        self.nv_heap_lbl.setProperty("class", "Muted")
        nv_btn = QPushButton("检测 nv-profile 状态")
        nv_btn.setProperty("class", "SecondaryBtn")
        nv_btn.clicked.connect(self._check_nv_profile)
        nv_row.addWidget(self.nv_heap_lbl, 1)
        nv_row.addWidget(nv_btn)
        ul.addLayout(nv_row)

        # Audio Quick Fix Tip Card
        audio_lbl = QLabel(
            "🎧 耳机无声快速排查提示：更换 7.1 USB 耳机后若无声，按 Win+R 输入 mmsys.cpl 将耳机配置为【立体声】并开启一次【适用于耳机的 Windows Sonic】空间音效即可恢复。"
        )
        audio_lbl.setWordWrap(True)
        audio_lbl.setStyleSheet(
            "background-color: #0E131D; border: 1px solid #1E293B; border-radius: 8px;"
            "padding: 10px 12px; font-size: 12px; color: #94A3B8;"
        )
        ul.addWidget(audio_lbl)

        lay.addWidget(u_card)
        lay.addStretch()
        return page

    @staticmethod
    def _make_card_title(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("class", "CardTitle")
        return lbl

    # ── Logic & Data Sync ───────────────────────────────────────────────────
    def log_message(self, msg: str) -> None:
        self.log_console.append_log(msg)

    def _sync_all_views(self) -> None:
        larp_dir = self.state.get("larp_dir", "")
        self.cfg = ConfigManager(larp_dir, logger=self.log_message)
        ver = parse_local_larp_version(larp_dir) if larp_dir else "未绑定"
        self.brand_ver_lbl.setText(f"LarpCity · {ver}")

        self.path_larp_edit.setText(larp_dir)
        self.path_game_edit.setText(self.state.get("game_dir", ""))

        # Sync preset description & mode badge
        pid = self.state.get("active_preset", "medium")
        if pid not in GRAPHICS_PRESETS:
            pid = "medium"
        self.preset_seg.set_current(pid)
        self._render_preset_info(pid)
        self._refresh_mode_badge()
        self._refresh_backup_count()
        self._refresh_stream_budget_ui()
        self._refresh_trainer_ui()
        self._load_f10_into_ui()
        self._check_nv_profile()

        # Sync DLSS FG state from actual launch.ps1 & real DLL presence
        env = self.cfg.read_launch_env()
        ok_mfg, _ = self.cfg.check_mfg_components()
        mfg_on = (env.get("LARP_MFG_UNLOCKER") == "1" and ok_mfg) or (
            self.hw.is_rtx_40_or_50 and env.get("LARP_FRAME_GENERATOR") == "dlss"
        )
        self.state.set("rtx30_dlss_fg_enabled", mfg_on)
        self._sync_rtx30_fg_controls(mfg_on)

    def _render_preset_info(self, pid: str) -> None:
        p = GRAPHICS_PRESETS[pid]
        self.preset_desc_lbl.setText(f"【{p['label']}】{p['description']}")
        sb = p["options"]["stream_budget"]
        res = p["settings"]["resolution"]
        up = f"{p['settings']['upscaler'].upper()} ({p['settings']['upscaler_mode']})"
        self.preset_meta_lbl.setText(
            f"定位：{p['badge']}  |  模拟主机：{p['console'].upper()}  |  分辨率：{res}  |  超分：{up}  |  流式预算：{sb} MB"
        )

    def _refresh_mode_badge(self) -> None:
        mode = self.state.get("optimization_mode", "preset")
        self.dual_mode_seg.set_current(mode)
        if mode == "recommended":
            self.mode_indicator_badge.set_status("当前生效：模式 A · 日志智能推荐设置", "green")
        else:
            pid = self.state.get("active_preset", "medium")
            label = GRAPHICS_PRESETS.get(pid, {}).get("short_label", pid)
            self.mode_indicator_badge.set_status(f"当前生效：模式 B · 自定义预设 ({label})", "blue")

    def _trigger_hw_scan(self, slow: bool = False) -> None:
        if self._hw_worker and self._hw_worker.isRunning():
            return
        self._hw_worker = HardwareScanWorker(slow=slow)
        self._hw_worker.done.connect(self._on_hw_scan_done)
        self._hw_worker.start()

    def _on_hw_scan_done(self, snap: HardwareSnapshot) -> None:
        # Preserve slow fields if quick tick
        if snap.system_disk_gpt is None and self.hw.system_disk_gpt is not None:
            snap.system_disk_gpt = self.hw.system_disk_gpt
        if not snap.virtual_display_adapters and self.hw.virtual_display_adapters:
            snap.virtual_display_adapters = self.hw.virtual_display_adapters
        self.hw = snap

        # Update cards
        self.card_cpu.update_metric(
            f"{snap.cpu_name}",
            f"{snap.cpu_cores} 核 {snap.cpu_threads} 线程 · 内存 {snap.ram_total_gb} GB（可用 {snap.ram_free_gb} GB）\n{snap.os_name} ({snap.os_build})",
            "正常" if snap.ram_total_gb >= 16 else "内存偏紧",
            "green" if snap.ram_total_gb >= 16 else "yellow",
        )

        hags_txt = "HAGS 已开启" if snap.hags_enabled else "HAGS 未开启"
        self.card_gpu.update_metric(
            snap.gpu_name,
            f"驱动版本：{snap.gpu_driver} · 架构：{snap.gpu_arch or '未知'} · {hags_txt} · 温度 {snap.gpu_temp_c:.0f}°C",
            "RTX 30 系" if snap.is_rtx_30_series else ("就绪" if snap.nvidia_smi_ok else "未检测"),
            "blue" if snap.is_rtx_30_series else ("green" if snap.nvidia_smi_ok else "red"),
        )

        vram_pct = int((snap.vram_used_mib / snap.vram_total_mib) * 100) if snap.vram_total_mib else 0
        vram_level = "green" if snap.vram_used_mib < 1000 else ("yellow" if vram_pct < 85 else "red")
        self.card_vram.update_metric(
            f"已用 {snap.vram_used_mib} / {snap.vram_total_mib} MiB",
            f"剩余可用显存：{snap.vram_free_mib} MiB · 当前 GPU 负载：{snap.gpu_util_pct}%",
            f"空闲 {snap.vram_free_mib} MiB",
            vram_level,
            bar_pct=vram_pct,
        )

        if snap.rebar_enabled:
            self.card_rebar.update_metric(
                f"BAR1: {snap.bar1_total_mib} MiB",
                "Resizable BAR 已生效，CPU 可高速直写全部显存。",
                "已开启",
                "green",
            )
        else:
            self.card_rebar.update_metric(
                f"BAR1: {snap.bar1_total_mib or 256} MiB",
                "BIOS Resizable BAR 未开启（可在右侧查看主板 BIOS 开启向导）。",
                "未开启",
                "yellow",
            )

        # Background apps & virtual display adapters
        lines: list[str] = []
        if snap.virtual_display_adapters:
            lines.append("检测到虚拟显示驱动：" + "、".join(snap.virtual_display_adapters))
        if snap.vram_hungry_apps:
            app_strs = [f"{a.name}（{a.label}，内存 {a.memory_mb} MB）" for a in snap.vram_hungry_apps]
            lines.append("运行中的高显存/后台进程：" + "；".join(app_strs))
            self.clean_bg_btn.setEnabled(True)
        else:
            lines.append("✓ 当前未检测到常见高显存虚拟屏/浏览器后台进程，桌面显存环境干净。")
            self.clean_bg_btn.setEnabled(False)
        self.bg_apps_lbl.setText("\n".join(lines))

        # DLSS FG Card eligibility (RTX 20/30 via bundled Streamline+MFGUnlocker, RTX 40/50 Native)
        ok_dll, missing = self.cfg.check_mfg_components()
        ok_dlss, _ = self.cfg.check_dlss_upscaler_dll()
        has_pack = self.cfg.has_bundled_dlss_pack()
        if snap.is_rtx_40_or_50:
            self.rtx30_fg_switch.setEnabled(True)
            self.home_force_dlss_fg_btn.setEnabled(True)
            self.rtx30_fg_action_btn.setEnabled(True)
            dlss_txt = "✓ nvngx_dlss.dll 就绪" if ok_dlss else ("✓ 已内置 DLSS 库（开启自动释放）" if has_pack else "⚠ 缺少 bin\\dlss\\nvngx_dlss.dll")
            self.rtx30_status_lbl.setText(f"已识别 RTX 40/50 系显卡 ({snap.gpu_name}) · 支持原生 DLSS 补帧 · {dlss_txt}")
            self.home_dlss_desc.setText(
                f"已识别 {snap.gpu_name}（支持原生 DLSS 2x 帧生成，无需 MFGUnlocker）· {dlss_txt} · 开启后自动配置且保留 F10 实时可调。"
            )
        elif snap.is_rtx_30_series or snap.is_rtx_20_series:
            self.rtx30_fg_switch.setEnabled(True)
            self.home_force_dlss_fg_btn.setEnabled(True)
            self.rtx30_fg_action_btn.setEnabled(True)
            hags_txt = "HAGS 已开" if snap.hags_enabled else "⚠ HAGS 未开启"
            if ok_dll:
                comp_txt = f"✓ 补帧组件完整 · {hags_txt}"
            elif has_pack:
                comp_txt = f"✓ 已内置全套离线补帧 DLL（点开启自动释放，免下载） · {hags_txt}"
            else:
                comp_txt = f"❌ 缺少补帧组件（点【导入补帧/DLSS 组件】补齐）：{len(missing)} 项"
            self.rtx30_status_lbl.setText(f"已识别 {snap.gpu_name} · {comp_txt}")
            self.home_dlss_desc.setText(
                f"本启动器已内置 MFGUnlocker + Streamline + nvngx_dlssg 全套组件，点开启自动离线释放到 Larp 目录并配置好！当前状态：{comp_txt}"
            )
        else:
            self.rtx30_fg_switch.setEnabled(False)
            self.home_force_dlss_fg_btn.setEnabled(False)
            self.rtx30_fg_action_btn.setEnabled(False)
            self.rtx30_status_lbl.setText(
                f"当前显卡为 {snap.gpu_name}（非 NVIDIA RTX 显卡），无法开启 NVIDIA DLSS 补帧，请在 F10 使用原生 FSR 3.1.6 补帧。"
            )
        env = self.cfg.read_launch_env()
        actual_on = (env.get("LARP_MFG_UNLOCKER") == "1" and ok_dll) or (
            snap.is_rtx_40_or_50 and env.get("LARP_FRAME_GENERATOR") == "dlss"
        )
        self.state.set("rtx30_dlss_fg_enabled", actual_on)
        self._sync_rtx30_fg_controls(actual_on)

    def _refresh_log_analysis(self) -> None:
        res = analyze_larp_logs(self.state.get("larp_dir", ""), self.hw)
        self.log_res = res

        if res.gate_passed:
            self.gate_badge.set_status("日志门禁已解锁", "green")
            self.gate_msg_lbl.setText(res.gate_reason)
            self.telemetry_summary_lbl.setText(
                f"实测均值：{res.avg_fps} FPS（最低 {res.min_fps} FPS） · 显存峰值：{res.peak_vram_used_mb} / {res.min_vram_budget_mb} MB · "
                f"超限次数：{res.vram_overflow_count} · 最高流式拒绝：{res.max_stream_refusals_per_min:,} 次/分\n"
                f"核心瓶颈：{res.bottleneck_summary}"
            )
            self.findings_lbl.setText("\n".join(f"• {f}" for f in res.findings))
            self.smart_opt_btn.setEnabled(True)
        else:
            self.gate_badge.set_status("需先游玩 3~5 分钟", "yellow")
            self.gate_msg_lbl.setText(res.gate_reason)
            self.telemetry_summary_lbl.setText("尚未满足日志门禁条件，智能优化按钮已锁定以避免盲目调参。")
            self.findings_lbl.setText(
                "• 请点击左侧【一键启动游戏】进入实际 3D 场景跑图/驾车 3~5 分钟。\n"
                "• 启动器后台将自动计时，满足条件后会弹出桌面提醒，届时即可解锁专属精准调优方案。"
            )
            self.smart_opt_btn.setEnabled(False)

    # ── User Actions ────────────────────────────────────────────────────────
    def _on_preset_selected(self, preset_id: str) -> None:
        self._render_preset_info(preset_id)
        try:
            preset = self.cfg.apply_preset(
                preset_id,
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self.state.set("active_preset", preset_id)
            self.state.set("optimization_mode", "preset")
            self.state.set("console_mode", preset["console"])
            self.launch_console_cb.setCurrentIndex(1 if preset["console"] == "series-s" else 0)
            self._refresh_mode_badge()
            self._refresh_backup_count()
        except Exception as exc:
            QMessageBox.critical(self, "写入预设失败", str(exc))

    def _apply_smart_recommendation(self) -> None:
        if not self.log_res.gate_passed or not self.log_res.recommended_plan:
            QMessageBox.information(self, "尚未解锁", self.log_res.gate_reason)
            return
        try:
            self.cfg.apply_recommended_plan(
                self.log_res.recommended_plan,
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self.state.set("last_recommended_plan", self.log_res.recommended_plan)
            self.state.set("optimization_mode", "recommended")
            self.state.set("console_mode", self.log_res.recommended_plan.get("console", "series-x"))
            self._refresh_mode_badge()
            self._refresh_backup_count()
            QMessageBox.information(
                self,
                "智能优化已生效",
                "已自动备份旧配置，并依据您的真实游玩日志写入专属优化方案！\n重启游戏即可体验。",
            )
        except Exception as exc:
            QMessageBox.critical(self, "智能优化失败", str(exc))

    def _on_dual_mode_changed(self, mode: str) -> None:
        if mode == "recommended":
            plan = self.log_res.recommended_plan or self.state.get("last_recommended_plan")
            if not plan:
                QMessageBox.warning(
                    self,
                    "尚无智能推荐方案",
                    "请先满足 3~5 分钟游玩日志门禁并生成智能推荐配置，再切换到模式 A。",
                )
                self.dual_mode_seg.set_current("preset")
                return
            self.cfg.apply_recommended_plan(
                plan,
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self.state.set("optimization_mode", "recommended")
            self._refresh_mode_badge()
        else:
            pid = self.state.get("active_preset", "medium")
            self.cfg.apply_preset(
                pid,
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self.state.set("optimization_mode", "preset")
            self._refresh_mode_badge()
        self._refresh_backup_count()

    def _sync_rtx30_fg_controls(self, enabled: bool) -> None:
        self.rtx30_fg_switch.setChecked(enabled, emit_signal=False)
        if enabled:
            self.home_dlss_fg_badge.set_status("DLSS 2x 强制补帧已开启", "green")
            self.home_force_dlss_fg_btn.setText("关闭强制 DLSS 补帧（切回原生 FSR）")
            self.home_force_dlss_fg_btn.setProperty("class", "DangerBtn")
            self.rtx30_fg_action_btn.setText("关闭强制 DLSS 补帧")
            self.rtx30_fg_action_btn.setProperty("class", "DangerBtn")
        else:
            self.home_dlss_fg_badge.set_status("DLSS 强制补帧未开启", "yellow")
            self.home_force_dlss_fg_btn.setText("⚡ 强制开启 DLSS 补帧（RTX 30 系）")
            self.home_force_dlss_fg_btn.setProperty("class", "PrimaryBtn")
            self.rtx30_fg_action_btn.setText("⚡ 强制开启 DLSS 补帧")
            self.rtx30_fg_action_btn.setProperty("class", "PrimaryBtn")
        for b in (self.home_force_dlss_fg_btn, self.rtx30_fg_action_btn):
            b.style().unpolish(b)
            b.style().polish(b)
            b.update()

    def _on_home_dlss_fg_btn_clicked(self) -> None:
        currently_on = bool(self.state.get("rtx30_dlss_fg_enabled", False))
        self._on_rtx30_fg_intent(not currently_on)

    def _preview_rtx30_risk_dialog(self) -> None:
        ver = parse_local_larp_version(self.state.get("larp_dir", ""))
        dlg = Rtx30FrameGenRiskDialog(self.hw, larp_version=ver, parent=self)
        if dlg.exec() == Rtx30FrameGenRiskDialog.Accepted:
            if not self.state.get("rtx30_dlss_fg_enabled", False):
                ok, msg = self.cfg.set_rtx30_dlss_fg(
                    True,
                    is_native_rtx40_plus=self.hw.is_rtx_40_or_50,
                    hags_enabled=self.hw.hags_enabled,
                )
                self.state.set("rtx30_dlss_fg_enabled", ok)
                self._sync_rtx30_fg_controls(ok)
                self._refresh_backup_count()
                self._refresh_stream_budget_ui()
                (QMessageBox.information if ok else QMessageBox.warning)(
                    self, "已强制开启 DLSS 补帧" if ok else "缺少必需组件", msg
                )

    def _import_mfg_components(self) -> None:
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            "选择包含 MFGUnlocker.dll / Streamline (sl.*.dll) 的 ZIP 压缩包",
            "",
            "ZIP 压缩包 (*.zip);;DLL 文件 (*.dll);;所有文件 (*.*)",
        )
        if not fpath:
            return
        ok, msg = self.cfg.import_mfg_components(fpath)
        self._trigger_hw_scan(slow=False)
        (QMessageBox.information if ok else QMessageBox.warning)(self, "导入补帧组件", msg)

    def _force_enable_dlss_upscaler(self) -> None:
        try:
            ok, msg = self.cfg.force_enable_dlss_upscaler(
                mode="balanced",
                preset="K",
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self._load_f10_into_ui()
            self._refresh_backup_count()
            (QMessageBox.information if ok else QMessageBox.warning)(
                self, "已强制开启 DLSS 超分" if ok else "缺少 DLSS 运行库", msg
            )
        except Exception as exc:
            QMessageBox.critical(self, "写入失败", str(exc))

    def _on_rtx30_fg_intent(self, desired_on: bool) -> None:
        if desired_on:
            if self.hw.is_rtx_40_or_50:
                ok, msg = self.cfg.set_rtx30_dlss_fg(
                    True, is_native_rtx40_plus=True, hags_enabled=self.hw.hags_enabled
                )
                self.state.set("rtx30_dlss_fg_enabled", ok)
                self._sync_rtx30_fg_controls(ok)
                self._refresh_backup_count()
                self._load_f10_into_ui()
                (QMessageBox.information if ok else QMessageBox.warning)(
                    self, "已强制开启原生 DLSS 补帧" if ok else "开启失败", msg
                )
                return

            ver = parse_local_larp_version(self.state.get("larp_dir", ""))
            dlg = Rtx30FrameGenRiskDialog(self.hw, larp_version=ver, parent=self)
            if dlg.exec() == Rtx30FrameGenRiskDialog.Accepted:
                ok, msg = self.cfg.set_rtx30_dlss_fg(
                    True,
                    is_native_rtx40_plus=False,
                    hags_enabled=self.hw.hags_enabled,
                )
                self.state.set("rtx30_dlss_fg_enabled", ok)
                self._sync_rtx30_fg_controls(ok)
                self._refresh_backup_count()
                self._refresh_stream_budget_ui()
                self._load_f10_into_ui()
                (QMessageBox.information if ok else QMessageBox.warning)(
                    self, "已强制开启 DLSS 补帧" if ok else "缺少补帧组件（开启未生效）", msg
                )
            else:
                self._sync_rtx30_fg_controls(False)
                self.log_message("[DLSS补帧] 用户取消开启 RTX 30 系强制 DLSS 补帧。")
        else:
            ok, msg = self.cfg.set_rtx30_dlss_fg(False, is_native_rtx40_plus=self.hw.is_rtx_40_or_50)
            self.state.set("rtx30_dlss_fg_enabled", False)
            self._sync_rtx30_fg_controls(False)
            self._refresh_backup_count()
            self._load_f10_into_ui()
            QMessageBox.information(self, "已关闭强制 DLSS 补帧", msg)

    def _on_ev_slider_changed(self, steps: int) -> None:
        ev = steps * 0.25
        if ev > 0:
            self.f10_ev_val_lbl.setText(f"+{ev:.2f}".rstrip("0").rstrip(".") + " EV")
        elif ev < 0:
            self.f10_ev_val_lbl.setText(f"{ev:.2f}".rstrip("0").rstrip(".") + " EV")
        else:
            self.f10_ev_val_lbl.setText("0.0 EV")

    @staticmethod
    def _format_ev_value(steps: int) -> str:
        ev = steps * 0.25
        if ev == 0:
            return "0.0"
        if abs(ev) in (1.0, 1.5, 2.0, 0.5):
            return f"{ev:+.1f}"
        return f"{ev:+.2f}"

    def _load_f10_into_ui(self) -> None:
        snap = self.cfg.read_f10_snapshot()
        for key, cb in self._f10_combos.items():
            val = snap.get(key, "default")
            idx = cb.findText(val)
            cb.setCurrentIndex(idx if idx >= 0 else 0)

        # Sharpening slider
        raw_sh = snap.get("upscaler_sharpening", "0.2")
        try:
            sh_int = 0 if raw_sh in ("off", "default") else max(0, min(10, round(float(raw_sh) * 10)))
        except ValueError:
            sh_int = 2
        self.f10_sharp_slider.setValue(sh_int)
        self.f10_sharp_val_lbl.setText("off" if sh_int == 0 else f"{sh_int / 10:.1f}".rstrip("0").rstrip("."))

        # Exposure EV slider
        raw_ev = snap.get("exposure", "0.0")
        try:
            ev_steps = 0 if raw_ev == "default" else max(-8, min(8, round(float(raw_ev) / 0.25)))
        except ValueError:
            ev_steps = 0
        self.f10_ev_slider.setValue(ev_steps)
        self._on_ev_slider_changed(ev_steps)

        # Toggle switches
        self.sw_nvapi_cvv.setChecked(snap.get("nvapi_cvv", "on") == "on", emit_signal=False)
        self.sw_motion_blur.setChecked(snap.get("motion_blur", "off") == "on", emit_signal=False)
        self.sw_vrs.setChecked(snap.get("vrs_enabled", "default") == "on", emit_signal=False)
        self.sw_particle_shadows.setChecked(snap.get("shadow_particle_shadows", "off") == "on", emit_signal=False)

        idx_fps = self.f10_fps_cb.findText(snap.get("frame_rate", "60"))
        self.f10_fps_cb.setCurrentIndex(max(0, idx_fps))
        self.f10_stream_edit.setText(snap.get("stream_budget", "default"))

        idx_dp = self.f10_dlss_preset_cb.findText(snap.get("dlss_preset", "K"))
        self.f10_dlss_preset_cb.setCurrentIndex(max(0, idx_dp))
        self.f10_kept_mips_edit.setText(snap.get("kept_mips_mb", ""))

        self.chk_kb_drive.setChecked(snap.get("keyboard_driving", "1") == "1")
        self.chk_lmb_melee.setChecked(snap.get("lmb_melee", "1") == "1")
        self.chk_lock_fp.setChecked(snap.get("lock_disable_fp", "1") == "1")

    def _save_f10_from_ui(self) -> None:
        sb = self.f10_stream_edit.text().strip().lower() or "default"
        if sb != "default" and not sb.isdigit():
            QMessageBox.warning(self, "参数错误", "stream_budget 必须为 default 或正整数（MB），例如 2650。")
            return
        values = {k: cb.currentText() for k, cb in self._f10_combos.items()}
        sh_v = self.f10_sharp_slider.value()
        values["upscaler_sharpening"] = "off" if sh_v == 0 else ("1" if sh_v == 10 else f"{sh_v / 10:.1f}")
        values["exposure"] = self._format_ev_value(self.f10_ev_slider.value())
        values["nvapi_cvv"] = "on" if self.sw_nvapi_cvv.isChecked() else "off"
        values["motion_blur"] = "on" if self.sw_motion_blur.isChecked() else "off"
        values["vrs_enabled"] = "on" if self.sw_vrs.isChecked() else "default"
        values["shadow_particle_shadows"] = "on" if self.sw_particle_shadows.isChecked() else "off"
        values["frame_rate"] = self.f10_fps_cb.currentText()
        values["stream_budget"] = sb
        values["dlss_preset"] = self.f10_dlss_preset_cb.currentText()
        values["kept_mips_mb"] = self.f10_kept_mips_edit.text().strip()
        values["keyboard_driving"] = "1" if self.chk_kb_drive.isChecked() else "0"
        values["lmb_melee"] = "1" if self.chk_lmb_melee.isChecked() else "0"
        values["lock_disable_fp"] = "1" if self.chk_lock_fp.isChecked() else "0"

        try:
            self.cfg.save_f10_snapshot(
                values,
                rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
            )
            self._refresh_backup_count()
            QMessageBox.information(self, "保存成功", "F10 与键鼠参数已自动备份并写入配置文件！")
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", str(exc))

    def _open_bios_dialog(self) -> None:
        dlg = BiosRebarGuideDialog(self.hw, self)
        dlg.exec()
        self._trigger_hw_scan(slow=False)

    def _clean_bg_processes(self) -> None:
        if not self.hw.vram_hungry_apps:
            return
        names = [a.name for a in self.hw.vram_hungry_apps]
        ans = QMessageBox.question(
            self,
            "确认清理后台进程",
            "将尝试关闭以下占用显存/虚拟屏的后台进程以释放显存：\n\n"
            + "\n".join(f"• {a.name}（{a.label}）" for a in self.hw.vram_hungry_apps)
            + "\n\n是否继续？",
        )
        if ans != QMessageBox.Yes:
            return
        killed, errs = kill_background_apps(names)
        self.log_message(f"[显存清理] 已尝试结束 {killed} 个后台进程" + (f"（{len(errs)} 个权限受限）" if errs else "。"))
        QTimer.singleShot(1200, lambda: self._trigger_hw_scan(slow=False))

    # ── Paths, GitHub Updater & Backups ─────────────────────────────────────
    def _rebind_larp_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择新的 LARP 启动器目录", self.state.get("larp_dir", ""))
        if not d:
            return
        vr = validate_larp_dir(d)
        if not vr.valid:
            QMessageBox.warning(self, "目录无效", vr.message)
            return
        self.state.set("larp_dir", d)
        if vr.detected_game_dir:
            self.state.set("game_dir", vr.detected_game_dir)
        self._sync_all_views()
        self.log_message(f"[路径管理] 已切换 LARP 目录为：{d}")

    def _rebind_game_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择新的 GTA6 游戏根目录", self.state.get("game_dir", ""))
        if not d:
            return
        gr = validate_game_dir(d)
        if not gr.valid:
            QMessageBox.warning(self, "游戏目录无效", gr.message)
            return
        self.state.set("game_dir", gr.detected_game_dir)
        self.cfg.write_game_dir_txt(gr.detected_game_dir)
        self._sync_all_views()

    def _open_folder(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.exists():
            QMessageBox.warning(self, "目录不存在", f"未找到目录：{p}")
            return
        os.startfile(str(p))

    def _check_github_updates(self) -> None:
        if self._gh_check_worker and self._gh_check_worker.isRunning():
            return
        repo = self.gh_repo_edit.text().strip() or DEFAULT_GITHUB_REPO
        self.state.set("github_repo", repo)
        self.gh_check_btn.setEnabled(False)
        self.gh_ver_badge.set_status("检查中...", "blue")
        self.gh_info_lbl.setText(f"正在查询 GitHub ({repo}) Releases...")

        self._gh_check_worker = GitHubCheckWorker(repo, include_pre=self.gh_pre_chk.isChecked())
        self._gh_check_worker.done.connect(self._on_gh_check_done)
        self._gh_check_worker.failed.connect(self._on_gh_check_failed)
        self._gh_check_worker.start()

    def _on_gh_ver_selected(self, idx: int) -> None:
        if 0 <= idx < len(self._available_releases):
            self.latest_release = self._available_releases[idx]

    def _on_gh_check_done(self, releases: list[ReleaseInfo], all_releases: list[ReleaseInfo]) -> None:
        self.gh_check_btn.setEnabled(True)
        self._available_releases = list(releases or [])
        self.gh_ver_combo.blockSignals(True)
        self.gh_ver_combo.clear()

        if not self._available_releases:
            self.latest_release = None
            self.gh_ver_combo.addItem("未找到可用 Windows NVIDIA 发行版")
            self.gh_ver_combo.blockSignals(False)
            self.gh_ver_badge.set_status("未找到发行版", "yellow")
            self.gh_info_lbl.setText("未找到可用的 Windows NVIDIA 发行版，可尝试勾选【包含预发布测试版】重试。")
            self._auto_upgrade_after_check = False
            return

        for r in self._available_releases:
            kind = "预发布" if r.prerelease else "正式版"
            pkg = r.update_asset or r.full_asset
            sz = f"{pkg.size_bytes / 1048576:.1f} MB" if pkg else "?"
            self.gh_ver_combo.addItem(f"{r.tag_name}（{kind} · {r.published_at[:10]} · {sz}）")
        self.gh_ver_combo.setCurrentIndex(0)
        self.gh_ver_combo.blockSignals(False)

        latest = self._available_releases[0]
        self.latest_release = latest
        local_ver = parse_local_larp_version(self.state.get("larp_dir", ""))
        pre_tag = "（预发布测试版）" if latest.prerelease else "（正式稳定版）"

        newer_pre_hint = ""
        if not self.gh_pre_chk.isChecked() and all_releases:
            newest_any = all_releases[0]
            if newest_any.prerelease and newest_any.tag_name.lower() != latest.tag_name.lower():
                newer_pre_hint = f"（另有较新测试版 {newest_any.tag_name}，勾选上方【包含预发布测试版】即可升级）"

        if local_ver.lower() == latest.tag_name.lower():
            self.gh_ver_badge.set_status(f"已是最新 {local_ver}", "green")
            self.gh_info_lbl.setText(
                f"本地版本 {local_ver} 已与当前所选 {latest.tag_name} {pre_tag} 一致{newer_pre_hint}。您仍可在下拉框选择其他版本或点击一键热更新覆盖修复。"
            )
        else:
            self.gh_ver_badge.set_status(f"可更新：{local_ver} → {latest.tag_name}", "yellow")
            self.gh_info_lbl.setText(
                f"发现可用版本 {latest.tag_name} {pre_tag}（发布于 {latest.published_at[:10]}）{newer_pre_hint}，点击【一键热更新】自动保留全部配置、Mods 与日志。"
            )
        self.gh_upgrade_btn.setEnabled(True)
        self.log_message(f"[GitHub] 本地 {local_ver} / 远程可用 {len(self._available_releases)} 个版本（最新 {latest.tag_name}）")

        if self._auto_upgrade_after_check:
            self._auto_upgrade_after_check = False
            self._run_github_upgrade()

    def _on_gh_check_failed(self, err: str) -> None:
        self.gh_check_btn.setEnabled(True)
        self._auto_upgrade_after_check = False
        self.gh_ver_badge.set_status("连接失败", "red")
        self.gh_info_lbl.setText(err)
        self.log_message(f"[GitHub] 检查更新失败：{err}")

    def _run_github_upgrade(self) -> None:
        if self._gh_upd_worker and self._gh_upd_worker.isRunning():
            return
        if not self.latest_release:
            # Auto-check first, then start upgrading once fetched!
            self._auto_upgrade_after_check = True
            self._check_github_updates()
            return
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再执行热更新。")
            return

        local_ver = parse_local_larp_version(self.state.get("larp_dir", ""))
        target_tag = self.latest_release.tag_name
        pkg = self.latest_release.update_asset or self.latest_release.full_asset
        pkg_name = pkg.name if pkg else "未知更新包"
        if (
            QMessageBox.question(
                self,
                "确认执行一键热更新",
                f"当前本地版本：{local_ver}\n目标更新版本：{target_tag}\n将下载安装包：{pkg_name}\n\n"
                "更新前会自动备份当前配置，并严格保留存档 (data)、着色器缓存 (cache)、Mods 与日志。\n是否立即开始更新？",
            )
            != QMessageBox.Yes
        ):
            return

        # Auto backup and snapshot managed env before update
        self.cfg.create_backup("before-github-update")
        saved_f10 = self.cfg.read_f10_snapshot()

        self.gh_upgrade_btn.setEnabled(False)
        self.gh_check_btn.setEnabled(False)
        self.gh_ver_combo.setEnabled(False)
        self.gh_bar.setRange(0, 0)
        self.gh_info_lbl.setText(f"正在从 GitHub 下载 {pkg_name}...")

        self._saved_f10_for_post_update = saved_f10
        self._gh_upd_worker = GitHubUpdateWorker(self.latest_release, self.state.get("larp_dir", ""))
        self._gh_upd_worker.progress.connect(self._on_gh_upd_progress)
        self._gh_upd_worker.done.connect(self._on_gh_upd_done)
        self._gh_upd_worker.start()

    def _on_gh_upd_progress(self, dl: int, total: int, speed: float, msg: str) -> None:
        if total > 0:
            self.gh_bar.setRange(0, 100)
            pct = int((dl / total) * 100)
            self.gh_bar.setValue(pct)
            self.gh_info_lbl.setText(f"{msg} {dl / 1048576:.1f}/{total / 1048576:.1f} MB ({pct}%) · {speed:.2f} MB/s")
        else:
            self.gh_bar.setRange(0, 0)
            self.gh_info_lbl.setText(msg)

    def _on_gh_upd_done(self, ok: bool, msg: str) -> None:
        self.gh_check_btn.setEnabled(True)
        self.gh_upgrade_btn.setEnabled(True)
        self.gh_ver_combo.setEnabled(True)
        self.gh_bar.setRange(0, 100)
        self.gh_bar.setValue(100 if ok else 0)
        if ok:
            # Re-apply user's preserved optimizations onto the new launch.ps1
            try:
                self.cfg.save_f10_snapshot(
                    self._saved_f10_for_post_update,
                    rtx30_dlss_fg_enabled=bool(self.state.get("rtx30_dlss_fg_enabled", False)),
                )
            except Exception as exc:
                self.log_message(f"[热更新] 重新合并 launch.ps1 优化项时出现警告：{exc}")
            self._sync_all_views()
            self.gh_info_lbl.setText(msg)
            self.log_message(f"[热更新] {msg}")
            QMessageBox.information(self, "热更新完成", msg)
        else:
            self.gh_info_lbl.setText(f"热更新失败：{msg}")
            self.log_message(f"[热更新] 失败：{msg}")
            QMessageBox.critical(self, "热更新失败", msg)

    def _refresh_backup_count(self) -> None:
        baks = self.cfg.list_backups()
        if baks:
            self.bak_info_lbl.setText(f"当前共有 {len(baks)} 份自动备份，最近备份：{baks[0].name}")
        else:
            self.bak_info_lbl.setText("当前尚无由本工具创建的备份记录（任意配置写入前均会自动创建）。")

    def _manual_backup(self) -> None:
        dest = self.cfg.create_backup("manual")
        self._refresh_backup_count()
        QMessageBox.information(self, "备份成功", f"已将当前全部配置文件备份至：\n{dest}")

    def _restore_latest_backup(self) -> None:
        ok, msg = self.cfg.restore_latest_backup()
        self._sync_all_views()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "还原结果", msg)

    def _restore_defaults(self) -> None:
        if QMessageBox.question(self, "确认恢复默认", "将先自动备份当前配置，然后恢复默认设置。是否继续？") != QMessageBox.Yes:
            return
        ok, msg = self.cfg.restore_factory_defaults()
        self.state.set("rtx30_dlss_fg_enabled", False)
        self._sync_all_views()
        QMessageBox.information(self, "已恢复默认", msg)

    # ── Stream Budget & Trainer Switcher Actions ────────────────────────────
    def _refresh_stream_budget_ui(self) -> None:
        raw = self.cfg.read_stream_budget()
        if raw.isdigit():
            val = int(raw)
            step = max(36, min(124, round(val / 50)))
            self.sb_slider.blockSignals(True)
            self.sb_slider.setValue(step)
            self.sb_slider.blockSignals(False)
            self.sb_val_lbl.setText(f"{val} MB")
            self.sb_current_badge.set_status(f"当前：{val} MB", "green")
        else:
            self.sb_current_badge.set_status("当前：default（自动）", "blue")

    def _apply_stream_budget_slider(self) -> None:
        val = str(self.sb_slider.value() * 50)
        self._apply_stream_budget_quick(val)

    def _apply_stream_budget_quick(self, val: str) -> None:
        ok, msg = self.cfg.set_stream_budget(val)
        self._refresh_stream_budget_ui()
        self._load_f10_into_ui()
        self._refresh_backup_count()
        (QMessageBox.information if ok else QMessageBox.warning)(self, "显存流式预算已更新", msg)

    def _refresh_trainer_ui(self) -> None:
        larp_dir = self.state.get("larp_dir", "")
        if not larp_dir:
            return
        st = inspect_trainer_status(larp_dir)
        text, color = st.summary_badge
        self.trainer_badge.set_status(text, color)

        idx_k = self.menyoo_key_cb.findText(st.menyoo_open_key)
        if idx_k >= 0:
            self.menyoo_key_cb.setCurrentIndex(idx_k)
        idx_l = self.menyoo_lang_cb.findText(st.menyoo_lang)
        if idx_l >= 0:
            self.menyoo_lang_cb.setCurrentIndex(idx_l)

        if st.has_worldsmith:
            self.btn_switch_ws.setEnabled(False)
            self.btn_switch_ws.setText("✓ 当前已是 WorldSmith")
        elif st.has_worldsmith_backup or has_bundled_worldsmith():
            self.btn_switch_ws.setEnabled(True)
            self.btn_switch_ws.setText("🔄 一键换装 WorldSmith（内置免下载）")
        else:
            self.btn_switch_ws.setEnabled(False)
            self.btn_switch_ws.setText("🔄 切回 WorldSmith（无本地包）")

        if has_bundled_menyoo():
            self.btn_install_menyoo.setText(
                "⚡ 重装/修复 Menyoo DX12（内置免下载）" if st.has_menyoo else "⚡ 一键换装 Menyoo DX12（内置免下载）"
            )
        else:
            self.btn_install_menyoo.setText("⬇ 一键下载/换装 Menyoo DX12")

    def _install_menyoo_offline(self) -> None:
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再换装修改器。")
            return
        larp_dir = self.state.get("larp_dir", "")
        if not has_bundled_menyoo():
            self._install_menyoo_github()
            return
        ok, msg = install_bundled_menyoo(
            larp_dir,
            open_key_name=self.menyoo_key_cb.currentText(),
            language=self.menyoo_lang_cb.currentText(),
        )
        self._refresh_trainer_ui()
        self.trainer_info_lbl.setText(msg.splitlines()[0])
        self.log_message(f"[内置修改器] {msg.splitlines()[0]}")
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, "Menyoo 离线换装完成" if ok else "Menyoo 换装失败", msg
        )

    def _save_menyoo_cfg(self) -> None:
        ok, msg = configure_menyoo_ini(
            self.state.get("larp_dir", ""),
            open_key_name=self.menyoo_key_cb.currentText(),
            language=self.menyoo_lang_cb.currentText(),
        )
        self._refresh_trainer_ui()
        self.log_message(f"[修改器配置] {msg}")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Menyoo 配置", msg)

    def _install_menyoo_github(self) -> None:
        if self._menyoo_worker and self._menyoo_worker.isRunning():
            return
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再更换修改器。")
            return
        larp_dir = self.state.get("larp_dir", "")
        st = inspect_trainer_status(larp_dir)
        # If local Menyoo backup exists and not installed, offer instant restore vs fresh GitHub download
        if st.has_menyoo_backup and not st.has_menyoo:
            ans = QMessageBox.question(
                self,
                "检测到本地 Menyoo 备份",
                "检测到本地已有 Menyoo 备份，是否直接秒切恢复？\n选【Yes】本地秒恢复，选【No】从 GitHub 下载最新版。",
            )
            if ans == QMessageBox.Yes:
                ok, msg = switch_to_menyoo_from_backup(
                    larp_dir,
                    open_key_name=self.menyoo_key_cb.currentText(),
                    language=self.menyoo_lang_cb.currentText(),
                )
                self._refresh_trainer_ui()
                self.log_message(f"[修改器切换] {msg}")
                (QMessageBox.information if ok else QMessageBox.warning)(self, "修改器切换", msg)
                return

        self.btn_install_menyoo.setEnabled(False)
        self.btn_switch_ws.setEnabled(False)
        self.btn_import_menyoo.setEnabled(False)
        self.trainer_bar.setVisible(True)
        self.trainer_bar.setRange(0, 0)
        self.trainer_info_lbl.setText("正在连接 GitHub 获取最新版 Menyoo DX12（joeplenty/menyoo-dx12）...")

        self._menyoo_worker = MenyooInstallWorker(
            larp_dir,
            open_key=self.menyoo_key_cb.currentText(),
            language=self.menyoo_lang_cb.currentText(),
        )
        self._menyoo_worker.progress.connect(self._on_menyoo_progress)
        self._menyoo_worker.done.connect(self._on_menyoo_done)
        self._menyoo_worker.start()

    def _on_menyoo_progress(self, dl: int, total: int, speed: float, msg: str) -> None:
        if total > 0:
            self.trainer_bar.setRange(0, 100)
            pct = int((dl / total) * 100)
            self.trainer_bar.setValue(pct)
            self.trainer_info_lbl.setText(f"{msg} {dl / 1048576:.1f}/{total / 1048576:.1f} MB ({pct}%) · {speed:.2f} MB/s")
        else:
            self.trainer_bar.setRange(0, 0)
            self.trainer_info_lbl.setText(msg)

    def _on_menyoo_done(self, ok: bool, msg: str) -> None:
        self.btn_install_menyoo.setEnabled(True)
        self.btn_import_menyoo.setEnabled(True)
        self.trainer_bar.setRange(0, 100)
        self.trainer_bar.setValue(100 if ok else 0)
        self._refresh_trainer_ui()
        self.trainer_info_lbl.setText(msg.splitlines()[0])
        self.log_message(f"[修改器换装] {msg.splitlines()[0]}")
        (QMessageBox.information if ok else QMessageBox.warning)(
            self, "Menyoo 换装完成" if ok else "Menyoo 换装失败", msg
        )

    def _import_menyoo_zip(self) -> None:
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再导入修改器。")
            return
        fpath, _ = QFileDialog.getOpenFileName(
            self, "选择 Menyoo DX12 官方发行版 ZIP 压缩包", "", "ZIP 压缩包 (*.zip)"
        )
        if not fpath:
            return
        ok, msg = install_menyoo_from_zip(
            self.state.get("larp_dir", ""),
            fpath,
            open_key_name=self.menyoo_key_cb.currentText(),
            language=self.menyoo_lang_cb.currentText(),
        )
        self._refresh_trainer_ui()
        self.log_message(f"[本地导入修改器] {msg.splitlines()[0]}")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "本地导入修改器", msg)

    def _switch_to_worldsmith(self) -> None:
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再切换修改器。")
            return
        ok, msg = install_bundled_worldsmith(self.state.get("larp_dir", ""))
        self._refresh_trainer_ui()
        self.trainer_info_lbl.setText(msg.splitlines()[0])
        self.log_message(f"[修改器切换] {msg}")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "切换修改器", msg)

    def _disable_trainers(self) -> None:
        if self._is_larp_running():
            QMessageBox.warning(self, "请先关闭游戏", "检测到 larp.exe 正在运行，请先退出游戏后再停用修改器。")
            return
        if QMessageBox.question(self, "确认停用修改器", "将把当前修改器移至 backup 目录安全备份（不删除任何存档），是否继续？") != QMessageBox.Yes:
            return
        ok, msg = disable_all_trainers(self.state.get("larp_dir", ""))
        self._refresh_trainer_ui()
        self.log_message(f"[停用修改器] {msg}")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "修改器状态", msg)

    # ── Toolbox & Game Launcher ─────────────────────────────────────────────
    def _run_texture_repair(self, ultra_mode: bool = False) -> None:
        vram_mib = self.hw.vram_total_mib or 8192
        mode_txt = "大显存高清拉满 (5800 MB)" if ultra_mode else f"按当前显存 ({vram_mib} MiB) 智能适配"
        if (
            QMessageBox.question(
                self,
                "确认修复地形与材质模糊",
                f"将先自动备份当前全部配置，然后按【{mode_txt}】写入地形/材质清晰度优化参数"
                "（解除默认低流式预算限制 + 负值 Mip 偏置 + 加速贴图流送）。是否立即执行？",
            )
            != QMessageBox.Yes
        ):
            return
        ok, msg = self.cfg.repair_terrain_textures(vram_total_mib=vram_mib, ultra_mode=ultra_mode)
        self._sync_all_views()
        self.tex_fix_badge.set_status("✓ 已应用修复", "green")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "地形与材质修复完成", msg)

    def _clear_shader_cache(self) -> None:
        inc_larp = self.chk_clear_larp_pipe.isChecked()
        warn = "将清理 Windows DirectX 与 NVIDIA 驱动着色器缓存"
        if inc_larp:
            warn += "（含 Larp pipelines 缓存，下次启动将重新编译）"
        if QMessageBox.question(self, "确认清理着色器缓存", warn + "，是否继续？") != QMessageBox.Yes:
            return
        cnt, mb = self.cfg.clear_shader_caches(include_larp_pipelines=inc_larp)
        QMessageBox.information(self, "清理完成", f"已清理 {cnt} 个缓存文件，共释放约 {mb} MB 空间。")

    def _check_nv_profile(self) -> None:
        txt = self.cfg.read_nv_profile()
        self.nv_heap_lbl.setText(f"NVIDIA 着色器堆状态：{txt}")

    @staticmethod
    def _is_larp_running() -> bool:
        for p in psutil.process_iter(["name"]):
            try:
                if (p.info["name"] or "").lower() == "larp.exe":
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False

    def _launch_game(self) -> None:
        larp_dir = Path(self.state.get("larp_dir", ""))
        if not (larp_dir / "bin" / "launch.ps1").exists():
            QMessageBox.warning(self, "路径无效", "未找到 bin\\launch.ps1，请先在路径管理中重新绑定 LARP 目录。")
            return

        if self._is_larp_running():
            QMessageBox.information(self, "游戏已在运行", "检测到 larp.exe 已经在运行中。")
            return

        self.state.set("skip_intro", self.chk_skip_intro.isChecked())
        self.state.set("auto_clean_bg_on_launch", self.chk_auto_clean.isChecked())
        is_series_s = self.launch_console_cb.currentIndex() == 1
        self.state.set("console_mode", "series-s" if is_series_s else "series-x")

        if self.chk_auto_clean.isChecked() and self.hw.vram_hungry_apps:
            names = [a.name for a in self.hw.vram_hungry_apps]
            k, _ = kill_background_apps(names)
            self.log_message(f"[启动前清理] 自动关闭了 {k} 个后台高显存进程。")

        cmd = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(larp_dir / "bin" / "launch.ps1"),
        ]
        if is_series_s:
            cmd.append("-SeriesS")
        if not self.chk_skip_intro.isChecked():
            cmd.append("-Intro")
        extra = self.extra_args_edit.text().strip()
        if extra:
            cmd.extend(extra.split())

        try:
            subprocess.Popen(cmd, cwd=str(larp_dir), creationflags=subprocess.CREATE_NEW_CONSOLE)
            self._launch_ts = time.monotonic()
            self._notified_3min = False
            self.log_message(f"[启动游戏] 已启动 {'Series S' if is_series_s else 'Series X'} 模式，开始监测游玩时长...")
        except Exception as exc:
            QMessageBox.critical(self, "启动失败", str(exc))

    def _on_poll_tick(self) -> None:
        # Refresh lightweight GPU telemetry
        self._trigger_hw_scan(slow=False)

        running = self._is_larp_running()
        if running:
            if self._launch_ts is None:
                self._launch_ts = time.monotonic()
            elapsed = int(time.monotonic() - self._launch_ts)
            mm, ss = divmod(elapsed, 60)
            if elapsed >= MIN_PLAY_SECONDS:
                self.play_status_lbl.setText(f"● 游戏运行中 · 已游玩 {mm:02d}:{ss:02d}（✓ 已满足日志智能优化时长）")
                self.play_status_lbl.setStyleSheet("font-size: 11px; color: #34D399; font-weight: 600;")
                if not self._notified_3min:
                    self._notified_3min = True
                    self._notify_log_ready()
            else:
                self.play_status_lbl.setText(f"● 游戏运行中 · 已游玩 {mm:02d}:{ss:02d}（满 03:00 解锁日志智能优化）")
                self.play_status_lbl.setStyleSheet("font-size: 11px; color: #38BDF8;")
        else:
            if self._launch_ts is not None:
                self._launch_ts = None
                self._refresh_log_analysis()
            self.play_status_lbl.setText("● 游戏未运行")
            self.play_status_lbl.setStyleSheet("font-size: 11px; color: #64748B;")

    def _notify_log_ready(self) -> None:
        self.log_message("[游玩监测] 已游玩满 3 分钟，运行日志已就绪！现在可前往【智能日志优化】解锁专属调优。")
        self._refresh_log_analysis()
        if QSystemTrayIcon.isSystemTrayAvailable():
            if not self._tray.isVisible():
                self._tray.setIcon(QApplication.style().standardIcon(QApplication.style().StandardPixmap.SP_ComputerIcon))
                self._tray.show()
            self._tray.showMessage(
                "Larp Control Center — 智能优化已解锁",
                "已监测到您游玩超过 3 分钟并生成有效硬件负载日志，现在可前往【智能日志优化】生成专属配置方案！",
                QSystemTrayIcon.Information,
                6000,
            )

    def _show_disclaimer(self) -> None:
        DisclaimerDialog(self).exec()
