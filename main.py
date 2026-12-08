"""
Larp Control Center — Entry Point
Modern dark-mode desktop control & optimization suite for Larp (Xbox Series PC compatibility layer).
Author: lfeit
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.app_state import AppState, get_resource_path
from core.github_updater import validate_game_dir, validate_larp_dir
from ui.main_window import MainWindow
from ui.theme import DARK_QSS, apply_dark_palette, apply_windows_dark_titlebar
from ui.wizard_dialog import OnboardingWizardDialog


def _load_app_icon() -> QIcon:
    for rel in ("assets/app.ico", "assets/app.png"):
        p = get_resource_path(rel)
        if p.exists():
            return QIcon(str(p))
    return QIcon()


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    apply_dark_palette(app)
    app.setStyleSheet(DARK_QSS)

    icon = _load_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    state = AppState()
    larp_dir = state.get("larp_dir", "")
    game_dir = state.get("game_dir", "")

    # Highest-priority Onboarding Gatekeeper: verify bound LARP & GTA6 paths
    need_wizard = not (
        larp_dir
        and game_dir
        and validate_larp_dir(larp_dir).valid
        and validate_game_dir(game_dir).valid
    )

    if need_wizard:
        wizard = OnboardingWizardDialog(
            initial_larp_dir=larp_dir,
            initial_game_dir=game_dir,
            initial_repo=state.get("github_repo", "larpcity/larp"),
        )
        if not icon.isNull():
            wizard.setWindowIcon(icon)
        apply_windows_dark_titlebar(wizard)
        if wizard.exec() != OnboardingWizardDialog.Accepted:
            return 0
        state.set("larp_dir", wizard.result_larp_dir)
        state.set("game_dir", wizard.result_game_dir)
        state.set("github_repo", wizard.result_repo)

    win = MainWindow(state)
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
