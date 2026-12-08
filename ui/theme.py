"""
Modern Dark Flat QSS Theme (NVIDIA App / Hardware Control Center Aesthetic)
Uses strict Qt attribute selectors ([class="..."]) + explicit borders for 100% reliable
rendering under Qt6 Fusion dark palette.
Author: lfeit
"""

DARK_QSS = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    color: #E2E8F0;
    outline: none;
}

QMainWindow, QDialog, QWidget#CentralRoot, QStackedWidget, QScrollArea, QWidget#ScrollPage {
    background-color: #0B0E14;
}

QLabel {
    background-color: transparent;
}

QToolTip {
    background-color: #161E2B;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 8px;
}

QMessageBox {
    background-color: #10141C;
}

QMessageBox QPushButton {
    background-color: #1F2A3D;
    color: #F1F5F9;
    border: 1px solid #3B4D6B;
    border-radius: 7px;
    padding: 6px 16px;
    min-width: 72px;
    font-weight: 600;
}

QMessageBox QPushButton:hover {
    background-color: #2A3852;
    border-color: #76B900;
}

/* Sidebar */
QFrame#Sidebar {
    background-color: #10141C;
    border-right: 1px solid #1E2634;
}

QLabel#BrandTitle {
    font-size: 16px;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: 0.4px;
}

QLabel#BrandSub {
    font-size: 11px;
    color: #94A3B8;
}

QPushButton[class="NavButton"] {
    text-align: left;
    padding: 11px 14px;
    border-radius: 9px;
    border: 1px solid transparent;
    background-color: transparent;
    color: #B6C3D6;
    font-size: 13px;
    font-weight: 600;
}

QPushButton[class="NavButton"]:hover {
    background-color: #1A2232;
    border: 1px solid #2A364B;
    color: #FFFFFF;
}

QPushButton[class="NavButton"][active="true"] {
    background-color: rgba(118, 185, 0, 0.18);
    border: 1px solid rgba(118, 185, 0, 0.55);
    color: #D9F99D;
    font-weight: 700;
}

/* Cards */
QFrame[class="Card"] {
    background-color: #141A24;
    border: 1px solid #243044;
    border-radius: 12px;
}

QFrame[class="CardAccent"] {
    background-color: #141C24;
    border: 1px solid rgba(118, 185, 0, 0.42);
    border-radius: 12px;
}

QFrame[class="CardWarn"] {
    background-color: #1D1A14;
    border: 1px solid rgba(245, 158, 11, 0.48);
    border-radius: 12px;
}

QLabel[class="SectionTitle"] {
    font-size: 18px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel[class="CardTitle"] {
    font-size: 14px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel[class="Muted"] {
    font-size: 12px;
    color: #9FB0C9;
}

QLabel[class="KpiValue"] {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
}

/* Buttons — explicit borders & high-contrast states */
QPushButton[class="PrimaryBtn"] {
    background-color: #76B900;
    color: #080C04;
    font-weight: 700;
    font-size: 13px;
    padding: 9px 18px;
    border-radius: 8px;
    border: 1px solid #8CE000;
}

QPushButton[class="PrimaryBtn"]:hover {
    background-color: #88D600;
    border: 1px solid #A3F514;
    color: #050802;
}

QPushButton[class="PrimaryBtn"]:pressed {
    background-color: #629B00;
    border: 1px solid #76B900;
}

QPushButton[class="PrimaryBtn"]:disabled {
    background-color: #232D3F;
    border: 1px solid #334155;
    color: #94A3B8;
}

QPushButton[class="SecondaryBtn"] {
    background-color: #1F2A3D;
    color: #F1F5F9;
    font-weight: 600;
    font-size: 12px;
    padding: 8px 14px;
    border-radius: 8px;
    border: 1px solid #384966;
}

QPushButton[class="SecondaryBtn"]:hover {
    background-color: #2A3852;
    border: 1px solid #526991;
    color: #FFFFFF;
}

QPushButton[class="SecondaryBtn"]:pressed {
    background-color: #182130;
}

QPushButton[class="SecondaryBtn"]:disabled {
    background-color: #18202E;
    border: 1px solid #263247;
    color: #64748B;
}

QPushButton[class="DangerBtn"] {
    background-color: #3A181F;
    color: #FECACA;
    font-weight: 700;
    font-size: 12px;
    padding: 8px 14px;
    border-radius: 8px;
    border: 1px solid #DC2626;
}

QPushButton[class="DangerBtn"]:hover {
    background-color: #4E1E28;
    border: 1px solid #EF4444;
    color: #FFFFFF;
}

QPushButton[class="DangerBtn"]:disabled {
    background-color: #231A1D;
    border: 1px solid #3F272B;
    color: #7F5A60;
}

/* Segmented Control */
QFrame#SegmentedFrame {
    background-color: #0D1119;
    border: 1px solid #28354B;
    border-radius: 10px;
}

QPushButton[class="SegmentBtn"] {
    background-color: #141B27;
    color: #CBD5E1;
    border: 1px solid #222E42;
    border-radius: 7px;
    padding: 9px 12px;
    font-size: 12.5px;
    font-weight: 600;
}

QPushButton[class="SegmentBtn"]:hover {
    color: #FFFFFF;
    background-color: #1E293B;
    border: 1px solid #3B4D6B;
}

QPushButton[class="SegmentBtn"][selected="true"] {
    background-color: #76B900;
    border: 1px solid #8CE000;
    color: #080C04;
    font-weight: 700;
}

/* Checkboxes */
QCheckBox {
    spacing: 8px;
    color: #E2E8F0;
    background: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0E131D;
}

QCheckBox::indicator:hover {
    border-color: #76B900;
}

QCheckBox::indicator:checked {
    background-color: #76B900;
    border-color: #8CE000;
}

/* Inputs & Comboboxes */
QLineEdit, QComboBox, QSpinBox {
    background-color: #0E131D;
    border: 1px solid #32415B;
    border-radius: 7px;
    padding: 6px 10px;
    color: #F8FAFC;
    font-size: 12px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #76B900;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #141B26;
    border: 1px solid #384966;
    color: #F1F5F9;
    selection-background-color: #76B900;
    selection-color: #080C04;
}

/* Progress Bar */
QProgressBar {
    background-color: #0D1118;
    border: 1px solid #263247;
    border-radius: 5px;
    height: 8px;
    text-align: center;
    font-size: 10px;
    color: transparent;
}

QProgressBar::chunk {
    background-color: #76B900;
    border-radius: 4px;
}

/* Sliders (F10 Sync Panel) */
QSlider::groove:horizontal {
    height: 6px;
    background: #1B2435;
    border: 1px solid #2C3A52;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #76B900;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #A3E635;
    border: 2px solid #0B0E14;
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 9px;
}

QSlider::handle:horizontal:hover {
    background: #BEF264;
}

/* Scroll Areas */
QScrollArea {
    border: none;
    background-color: #0B0E14;
}

QScrollBar:vertical {
    background: #0D1118;
    width: 8px;
    border-radius: 4px;
}

QScrollBar::handle:vertical {
    background: #2E3B52;
    min-height: 28px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #475C80;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

/* Terminal / Log Console */
QPlainTextEdit#LogConsole {
    background-color: #090C11;
    border: 1px solid #1E2634;
    border-radius: 8px;
    color: #93C5FD;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 11px;
    padding: 6px;
}

/* Low-opacity Muted Signature Footer */
QPushButton#AuthorFooterBtn {
    background: transparent;
    border: none;
    color: rgba(148, 163, 184, 0.50);
    font-size: 11px;
    padding: 4px 6px;
    text-align: right;
}

QPushButton#AuthorFooterBtn:hover {
    color: rgba(226, 232, 240, 0.85);
    text-decoration: underline;
}

QPushButton#SidebarFooterBtn {
    background: transparent;
    border: none;
    color: rgba(148, 163, 184, 0.45);
    font-size: 10.5px;
    padding: 4px 4px;
    text-align: left;
}

QPushButton#SidebarFooterBtn:hover {
    color: rgba(226, 232, 240, 0.82);
}

/* Tabs (BIOS dialog) */
QTabWidget::pane {
    border: 1px solid #263247;
    border-radius: 8px;
    background-color: #111620;
    padding: 8px;
}

QTabBar::tab {
    background-color: #161E2C;
    color: #CBD5E1;
    border: 1px solid #263247;
    padding: 8px 14px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 4px;
    font-size: 12px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #76B900;
    border-color: #8CE000;
    color: #080C04;
    font-weight: 700;
}
"""


def apply_dark_palette(app) -> None:
    """Force Qt Fusion dark palette so no viewport, dialog, or tooltip ever falls back to light gray/white."""
    from PySide6.QtGui import QColor, QPalette

    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#0B0E14"))
    pal.setColor(QPalette.WindowText, QColor("#E2E8F0"))
    pal.setColor(QPalette.Base, QColor("#0E131D"))
    pal.setColor(QPalette.AlternateBase, QColor("#141A24"))
    pal.setColor(QPalette.ToolTipBase, QColor("#161E2B"))
    pal.setColor(QPalette.ToolTipText, QColor("#F1F5F9"))
    pal.setColor(QPalette.Text, QColor("#E2E8F0"))
    pal.setColor(QPalette.Button, QColor("#1F2A3D"))
    pal.setColor(QPalette.ButtonText, QColor("#F1F5F9"))
    pal.setColor(QPalette.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.Link, QColor("#76B900"))
    pal.setColor(QPalette.Highlight, QColor("#76B900"))
    pal.setColor(QPalette.HighlightedText, QColor("#080C04"))
    pal.setColor(QPalette.PlaceholderText, QColor("#64748B"))
    app.setPalette(pal)


def apply_windows_dark_titlebar(widget) -> None:
    """Enable native Windows 10/11 dark window title bar via DWM."""
    try:
        import ctypes

        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        dwmapi = ctypes.windll.dwmapi
        res = dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        if res != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass
