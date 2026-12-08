"""
Interactive Dialogs for Larp Control Center:
  - Rtx30FrameGenRiskDialog: 4-point mandatory risk confirmation before forcing DLSS FG on RTX 30-series
  - BiosRebarGuideDialog: Motherboard BIOS step-by-step ReBAR/4G/CSM guide + GPT safety check + re-verify
  - DisclaimerDialog: Author attribution & compliance disclaimer popup
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.hardware_monitor import HardwareSnapshot, collect_hardware_snapshot
from core.presets import BIOS_GUIDES, DISCLAIMER_FULL
from ui.theme import apply_windows_dark_titlebar
from ui.widgets import StatusBadge


class Rtx30FrameGenRiskDialog(QDialog):
    """Mandatory warning modal before enabling RTX 30-series forced DLSS Frame Generation."""

    def __init__(self, hw: HardwareSnapshot, larp_version: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("注意事项与风险告知 — RTX 30 系强制 DLSS 补帧")
        self.setModal(True)
        self.setMinimumWidth(590)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        # Header with prominent warning icon
        header = QHBoxLayout()
        icon_lbl = QLabel("⚠")
        icon_lbl.setStyleSheet(
            "font-size: 30px; color: #F59E0B; background-color: rgba(245, 158, 11, 0.14);"
            "border: 1px solid rgba(245, 158, 11, 0.45); border-radius: 24px;"
            "min-width: 48px; max-width: 48px; min-height: 48px; max-height: 48px;"
        )
        icon_lbl.setAlignment(Qt.AlignCenter)

        title_box = QVBoxLayout()
        t1 = QLabel("RTX 30 系显卡强制开启 DLSS 补帧 — 风险确认")
        t1.setStyleSheet("font-size: 16px; font-weight: 700; color: #FDE68A;")
        t2 = QLabel(
            f"当前显卡：{hw.gpu_name}（{hw.vram_total_mib} MiB VRAM） | "
            f"HAGS 状态：{'已开启' if hw.hags_enabled else '未开启（请先开启！）'}"
        )
        t2.setProperty("class", "Muted")
        title_box.addWidget(t1)
        title_box.addWidget(t2)

        header.addWidget(icon_lbl)
        header.addSpacing(10)
        header.addLayout(title_box)
        header.addStretch()
        root.addLayout(header)

        # Live HAGS status banner
        hags_banner = QFrame()
        if hw.hags_enabled:
            hags_banner.setStyleSheet(
                "background-color: rgba(16, 185, 129, 0.10); border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 8px;"
            )
            hags_text = "✓ 已检测到您的 Windows 已开启【硬件加速 GPU 计划 (HAGS)】。"
        else:
            hags_banner.setStyleSheet(
                "background-color: rgba(239, 68, 68, 0.12); border: 1px solid rgba(239, 68, 68, 0.45); border-radius: 8px;"
            )
            hags_text = (
                "✕ 警告：检测到您当前尚未开启【硬件加速 GPU 计划 (HAGS)】！"
                "请先前往 Windows 设置 → 系统 → 显示 → 图形设置 中开启并重启电脑，否则补帧无法生效或直接闪退。"
            )
        hb_lay = QVBoxLayout(hags_banner)
        hb_lay.setContentsMargins(12, 8, 12, 8)
        hb_lbl = QLabel(hags_text)
        hb_lbl.setWordWrap(True)
        hb_lbl.setStyleSheet("font-size: 12px; font-weight: 600;")
        hb_lay.addWidget(hb_lbl)
        root.addWidget(hags_banner)

        # 4 mandatory core warnings card
        card = QFrame()
        card.setProperty("class", "Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(16, 14, 16, 14)
        c_lay.setSpacing(10)

        warnings = [
            (
                "1. 前置系统设置依赖（HAGS）",
                "必须提前在 Windows 图形设置中开启 “硬件加速 GPU 计划（HAGS）” 并重启电脑，否则补帧无法生效甚至可能导致游戏启动闪退。",
            ),
            (
                "2. 额外显存占用风险（500MB ~ 1GB）",
                "开启帧生成会额外消耗约 500MB ~ 1GB 显存。对于 8GB 显存显卡（如 RTX 3060 Ti / 3070），"
                "若原本显存已接近满载，开启后可能引发爆显存掉帧（掉至个位数帧）或贴图闪烁，系统将自动建议搭配较低的 stream_budget（如 2650 MB）使用。",
            ),
            (
                "3. 基础帧率与操作延迟 / 画面撕裂风险",
                "RTX 30 系依赖光流计算替代实现补帧，若游戏原生基础帧率低于 25~30 帧，强行补帧虽表面帧数翻倍，"
                "但可能出现明显的鼠标/手柄操作延迟（输入粘滞感）、UI 界面文字抖动或快速转视角时的边缘伪影/撕裂。",
            ),
            (
                "4. 驱动与版本兼容性风险",
                "属于底层 Streamline + MFGUnlocker 调用替代方案，极少数情况下可能与显卡驱动或特定 Larp 版本冲突（例如 v1.2.5 测试版存在 #3280 解锁器兼容问题，推荐使用稳定版 v1.2.4）或触发崩溃，如遇异常可随时回退关闭。",
            ),
        ]
        for head, body in warnings:
            h_lbl = QLabel(head)
            h_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #F8FAFC;")
            b_lbl = QLabel(body)
            b_lbl.setWordWrap(True)
            b_lbl.setStyleSheet("font-size: 12px; color: #94A3B8; margin-left: 8px;")
            c_lay.addWidget(h_lbl)
            c_lay.addWidget(b_lbl)

        if "1.2.5" in larp_version:
            note = QLabel("提示：检测到当前 LARP 为 v1.2.5，该版本存在已知第三方解锁器兼容问题 (#3280)，若补帧未激活建议切回稳定版 v1.2.4。")
            note.setWordWrap(True)
            note.setStyleSheet("font-size: 11px; color: #FBBF24; padding-top: 4px;")
            c_lay.addWidget(note)

        root.addWidget(card)

        # Dual action buttons
        btns = QHBoxLayout()
        btns.addStretch()
        cancel_btn = QPushButton("取消")
        cancel_btn.setProperty("class", "SecondaryBtn")
        cancel_btn.setMinimumWidth(110)
        cancel_btn.clicked.connect(self.reject)

        confirm_btn = QPushButton("我已知晓风险并强制开启")
        confirm_btn.setProperty("class", "DangerBtn")
        confirm_btn.setMinimumWidth(200)
        confirm_btn.clicked.connect(self.accept)

        btns.addWidget(cancel_btn)
        btns.addSpacing(8)
        btns.addWidget(confirm_btn)
        root.addLayout(btns)
        apply_windows_dark_titlebar(self)


class BiosRebarGuideDialog(QDialog):
    """Interactive BIOS ReBAR / Above 4G / CSM unlock guide with live GPT & BAR1 re-verification."""

    def __init__(self, hw: HardwareSnapshot, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("BIOS 性能解锁向导 — 开启 Resizable BAR (ReBAR)")
        self.setModal(True)
        self.setMinimumSize(650, 510)
        self._hw = hw

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        # Top status bar
        top_card = QFrame()
        top_card.setProperty("class", "Card")
        t_lay = QHBoxLayout(top_card)
        t_lay.setContentsMargins(14, 12, 14, 12)

        self.bar1_lbl = QLabel()
        self.bar1_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.rebar_badge = StatusBadge()

        self.recheck_btn = QPushButton("重启后重新验证")
        self.recheck_btn.setProperty("class", "PrimaryBtn")
        self.recheck_btn.clicked.connect(self._reverify)

        t_lay.addWidget(self.bar1_lbl)
        t_lay.addSpacing(10)
        t_lay.addWidget(self.rebar_badge)
        t_lay.addStretch()
        t_lay.addWidget(self.recheck_btn)
        root.addWidget(top_card)

        # GPT Partition Safety Alert
        self.gpt_banner = QFrame()
        gb_lay = QVBoxLayout(self.gpt_banner)
        gb_lay.setContentsMargins(12, 10, 12, 10)
        self.gpt_lbl = QLabel()
        self.gpt_lbl.setWordWrap(True)
        self.gpt_lbl.setStyleSheet("font-size: 12px;")
        gb_lay.addWidget(self.gpt_lbl)
        root.addWidget(self.gpt_banner)

        # Motherboard Tabs
        tabs = QTabWidget()
        for brand, info in BIOS_GUIDES.items():
            page = QWidget()
            p_lay = QVBoxLayout(page)
            p_lay.setContentsMargins(12, 12, 12, 12)
            p_lay.setSpacing(8)

            enter_lbl = QLabel(f"进入 BIOS 快捷键：{info['enter_key']}")
            enter_lbl.setStyleSheet("font-size: 13px; font-weight: 700; color: #38BDF8;")
            p_lay.addWidget(enter_lbl)

            for step in info["steps"]:
                s_lbl = QLabel(step)
                s_lbl.setWordWrap(True)
                s_lbl.setStyleSheet("font-size: 12px; color: #E2E8F0; line-height: 1.5;")
                p_lay.addWidget(s_lbl)
            p_lay.addStretch()
            tabs.addTab(page, brand)

        root.addWidget(tabs, 1)

        footer = QHBoxLayout()
        tip = QLabel("提示：开启后 nvidia-smi 的 BAR1 总量将从 256 MiB 跃升至 8192 MiB（与显存一致），显著降低 PCIe 拷贝延迟。")
        tip.setProperty("class", "Muted")
        tip.setWordWrap(True)
        close_btn = QPushButton("关闭")
        close_btn.setProperty("class", "SecondaryBtn")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(tip, 1)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._render_status(hw)
        apply_windows_dark_titlebar(self)

    def _render_status(self, hw: HardwareSnapshot) -> None:
        self.bar1_lbl.setText(f"当前 BAR1 总量：{hw.bar1_total_mib} MiB（物理显存 {hw.vram_total_mib} MiB）")
        if hw.rebar_enabled:
            self.rebar_badge.set_status("ReBAR 已生效", "green")
        else:
            self.rebar_badge.set_status("ReBAR 未开启 (256 MiB)", "yellow")

        if hw.system_disk_gpt is True:
            self.gpt_banner.setStyleSheet(
                "background-color: rgba(16, 185, 129, 0.10); border: 1px solid rgba(16, 185, 129, 0.35); border-radius: 8px;"
            )
            self.gpt_lbl.setText(
                "✓ 系统盘安全检测：C 盘当前为 GPT (GUID) 分区表，可以安全关闭 BIOS 中的 CSM 支持而不会影响 Windows 启动。"
            )
        elif hw.system_disk_gpt is False:
            self.gpt_banner.setStyleSheet(
                "background-color: rgba(239, 68, 68, 0.15); border: 1px solid rgba(239, 68, 68, 0.50); border-radius: 8px;"
            )
            self.gpt_lbl.setText(
                "⚠ 严重警告：检测到 C 盘为旧版 MBR 分区！请勿直接关闭 CSM，否则会导致无法引导进入 Windows！"
                "请先在管理员终端使用微软官方工具 `mbr2gpt /convert /allowFullOS` 无损转换分区后再改 BIOS。"
            )
        else:
            self.gpt_banner.setStyleSheet(
                "background-color: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.40); border-radius: 8px;"
            )
            self.gpt_lbl.setText(
                "⚠ 提醒：未能自动读取系统盘分区格式。在 BIOS 关闭 CSM 前，请先在【磁盘管理 → 右键 C 盘所在磁盘 → 属性 → 卷】确认分区形式为 GPT。"
            )

    def _reverify(self) -> None:
        self.recheck_btn.setEnabled(False)
        self.recheck_btn.setText("正在复检...")
        snap = collect_hardware_snapshot(include_slow_checks=True)
        self._hw = snap
        self._render_status(snap)
        self.recheck_btn.setText("重启后重新验证")
        self.recheck_btn.setEnabled(True)


class DisclaimerDialog(QDialog):
    """Compliance & author attribution modal."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("关于与免责声明 — Larp Control Center")
        self.setModal(True)
        self.setFixedWidth(480)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(14)

        lbl = QLabel(DISCLAIMER_FULL)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 12.5px; color: #CBD5E1; line-height: 1.55;")
        lay.addWidget(lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        ok_btn = QPushButton("我知道了")
        ok_btn.setProperty("class", "PrimaryBtn")
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(ok_btn)
        lay.addLayout(btn_row)
        apply_windows_dark_titlebar(self)
