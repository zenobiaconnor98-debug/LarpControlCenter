"""
Reusable modern dark-mode custom widgets for Larp Control Center:
  - StatusBadge (green / yellow / red / blue indicator pills)
  - MetricCard (hardware telemetry overview card)
  - SegmentedControl (NVIDIA App-style segmented option bar)
  - ToggleSwitch (animated pill toggle switch)
  - CollapsibleLogConsole (expandable bottom execution terminal)
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class StatusBadge(QLabel):
    PALETTES = {
        "green": ("rgba(16, 185, 129, 0.16)", "#34D399", "rgba(16, 185, 129, 0.42)"),
        "yellow": ("rgba(245, 158, 11, 0.16)", "#FBBF24", "rgba(245, 158, 11, 0.42)"),
        "red": ("rgba(239, 68, 68, 0.16)", "#F87171", "rgba(239, 68, 68, 0.42)"),
        "blue": ("rgba(56, 189, 248, 0.16)", "#38BDF8", "rgba(56, 189, 248, 0.42)"),
        "gray": ("rgba(148, 163, 184, 0.14)", "#94A3B8", "rgba(148, 163, 184, 0.30)"),
    }

    def __init__(self, text: str = "检测中", level: str = "gray", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.set_status(text, level)

    def set_status(self, text: str, level: str = "gray") -> None:
        bg, fg, border = self.PALETTES.get(level, self.PALETTES["gray"])
        self.setText(f"● {text}")
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border};"
            "border-radius: 10px; padding: 3px 9px; font-size: 11px; font-weight: 600;"
        )


class MetricCard(QFrame):
    def __init__(
        self,
        title: str,
        value: str = "--",
        subtitle: str = "",
        show_bar: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("class", "Card")
        self.setObjectName("MetricCard")
        self.setStyleSheet(
            "QFrame#MetricCard { background-color: #141A24; border: 1px solid #222C3D; border-radius: 12px; }"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self.title_lbl = QLabel(title)
        self.title_lbl.setProperty("class", "Muted")
        self.badge = StatusBadge("检测中", "gray")
        top.addWidget(self.title_lbl)
        top.addStretch()
        top.addWidget(self.badge)
        layout.addLayout(top)

        self.value_lbl = QLabel(value)
        self.value_lbl.setStyleSheet("font-size: 16px; font-weight: 700; color: #F8FAFC;")
        self.value_lbl.setWordWrap(True)
        layout.addWidget(self.value_lbl)

        self.bar: QProgressBar | None = None
        if show_bar:
            self.bar = QProgressBar()
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
            self.bar.setFixedHeight(7)
            layout.addWidget(self.bar)

        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setProperty("class", "Muted")
        self.sub_lbl.setWordWrap(True)
        layout.addWidget(self.sub_lbl)

    def update_metric(
        self,
        value: str,
        subtitle: str,
        badge_text: str,
        badge_level: str,
        bar_pct: int | None = None,
    ) -> None:
        self.value_lbl.setText(value)
        self.sub_lbl.setText(subtitle)
        self.badge.set_status(badge_text, badge_level)
        if self.bar is not None and bar_pct is not None:
            pct = max(0, min(100, bar_pct))
            self.bar.setValue(pct)
            color = "#76B900" if pct < 75 else ("#F59E0B" if pct < 90 else "#EF4444")
            self.bar.setStyleSheet(
                "QProgressBar { background-color: #0D1118; border: 1px solid #222C3D; border-radius: 4px; }"
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 3px; }}"
            )


class SegmentedControl(QFrame):
    selectionChanged = Signal(str)

    def __init__(self, items: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SegmentedFrame")
        self._buttons: dict[str, QPushButton] = {}
        self._current: str = ""

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        for key, label in items:
            btn = QPushButton(label)
            btn.setProperty("class", "SegmentBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.clicked.connect(lambda _checked=False, k=key: self._on_click(k))
            layout.addWidget(btn)
            self._buttons[key] = btn

    def _on_click(self, key: str) -> None:
        if key != self._current:
            self.set_current(key)
            self.selectionChanged.emit(key)

    def set_current(self, key: str) -> None:
        self._current = key
        for k, btn in self._buttons.items():
            is_sel = k == key
            btn.setProperty("selected", "true" if is_sel else "false")
            if is_sel:
                btn.setStyleSheet(
                    "QPushButton { background-color: #76B900; border: 1px solid #8CE000; "
                    "color: #080C04; border-radius: 7px; padding: 9px 12px; font-size: 12.5px; font-weight: 700; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: #141B27; border: 1px solid #222E42; "
                    "color: #CBD5E1; border-radius: 7px; padding: 9px 12px; font-size: 12.5px; font-weight: 600; }"
                    "QPushButton:hover { background-color: #1E293B; border-color: #3B4D6B; color: #FFFFFF; }"
                )
            btn.update()

    def current(self) -> str:
        return self._current


class ToggleSwitch(QWidget):
    toggled = Signal(bool)
    clickedWithIntent = Signal(bool)  # emits desired next state before/on click

    def __init__(self, checked: bool = False, intercept_on: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._intercept_on = intercept_on
        self._knob_pos = 1.0 if checked else 0.0
        self.setFixedSize(46, 24)
        self.setCursor(Qt.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"knob_pos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_knob_pos(self) -> float:
        return self._knob_pos

    def set_knob_pos(self, val: float) -> None:
        self._knob_pos = val
        self.update()

    knob_pos = Property(float, get_knob_pos, set_knob_pos)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool, emit_signal: bool = False) -> None:
        self._checked = checked
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()
        if emit_signal:
            self.toggled.emit(self._checked)

    def mouseReleaseEvent(self, event) -> None:
        if not self.isEnabled():
            return
        if event.button() == Qt.LeftButton:
            desired = not self._checked
            if self._intercept_on and desired:
                # Let caller confirm via risk dialog before flipping
                self.clickedWithIntent.emit(True)
            else:
                self.setChecked(desired, emit_signal=True)
                self.clickedWithIntent.emit(desired)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        radius = rect.height() / 2.0

        if not self.isEnabled():
            track_color = QColor("#1F2633")
            knob_color = QColor("#475569")
        elif self._checked:
            track_color = QColor("#76B900")
            knob_color = QColor("#0B0F06")
        else:
            track_color = QColor("#263247")
            knob_color = QColor("#CBD5E1")

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        p.fillPath(path, track_color)

        margin = 3.0
        knob_d = rect.height() - margin * 2
        x = rect.left() + margin + self._knob_pos * (rect.width() - margin * 2 - knob_d)
        y = rect.top() + margin
        p.setBrush(knob_color)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(x, y, knob_d, knob_d))


class CollapsibleLogConsole(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._expanded = False
        self.setStyleSheet(
            "CollapsibleLogConsole { background-color: #0D1119; border-top: 1px solid #1E2634; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 6, 14, 6)
        root.setSpacing(6)

        header = QHBoxLayout()
        self.toggle_btn = QPushButton("▸ 运行日志终端（点击展开）")
        self.toggle_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #94A3B8; "
            "font-size: 12px; font-weight: 600; text-align: left; padding: 2px 4px; }"
            "QPushButton:hover { color: #F1F5F9; }"
        )
        self.toggle_btn.clicked.connect(self.toggle)

        self.clear_btn = QPushButton("清空")
        self.clear_btn.setProperty("class", "SecondaryBtn")
        self.clear_btn.setFixedHeight(24)
        self.clear_btn.setVisible(False)
        self.clear_btn.clicked.connect(self.clear)

        header.addWidget(self.toggle_btn)
        header.addStretch()
        header.addWidget(self.clear_btn)
        root.addLayout(header)

        self.console = QPlainTextEdit()
        self.console.setObjectName("LogConsole")
        self.console.setReadOnly(True)
        self.console.setFixedHeight(135)
        self.console.setVisible(False)
        root.addWidget(self.console)

    def toggle(self) -> None:
        self._expanded = not self._expanded
        self.console.setVisible(self._expanded)
        self.clear_btn.setVisible(self._expanded)
        self.toggle_btn.setText(
            "▾ 运行日志终端（点击折叠）" if self._expanded else "▸ 运行日志终端（点击展开）"
        )

    def append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.console.appendPlainText(f"[{ts}] {msg}")
        sb = self.console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def clear(self) -> None:
        self.console.clear()
