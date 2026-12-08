"""
First-Launch Onboarding & Deployment Wizard for Larp Control Center.
Handles both:
  - Case A: Bind existing local LARP launcher folder & auto-discover/validate GTA6 game root
  - Case B: Fresh auto-install from GitHub Releases API (with progress bar, live speed & timeout hint)
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.github_updater import (
    deploy_fresh_install,
    fetch_latest_releases,
    validate_game_dir,
    validate_larp_dir,
)
from core.presets import DEFAULT_GITHUB_REPO, DISCLAIMER_SHORT
from ui.dialogs import DisclaimerDialog
from ui.widgets import SegmentedControl, StatusBadge


class FreshInstallWorker(QThread):
    progress = Signal(int, int, float, str)
    finished_ok = Signal(str, str)  # larp_dir, version_tag
    failed = Signal(str)

    def __init__(self, repo: str, install_parent: str, game_dir: str) -> None:
        super().__init__()
        self.repo = repo
        self.install_parent = install_parent
        self.game_dir = game_dir

    def run(self) -> None:
        try:
            self.progress.emit(0, 0, 0.0, f"正在连接 GitHub ({self.repo}) 获取最新版本...")
            releases = fetch_latest_releases(self.repo, include_prerelease=False, timeout=15)
            if not releases:
                raise RuntimeError("该 GitHub 仓库未找到可用的 Windows NVIDIA 正式发行版。")
            latest = releases[0]
            deployed = deploy_fresh_install(
                latest,
                self.install_parent,
                self.game_dir,
                progress_cb=lambda d, t, s, m: self.progress.emit(d, t, s, m),
            )
            self.finished_ok.emit(str(deployed), latest.tag_name)
        except Exception as exc:
            self.failed.emit(str(exc))


class OnboardingWizardDialog(QDialog):
    def __init__(
        self,
        initial_larp_dir: str = "",
        initial_game_dir: str = "",
        initial_repo: str = DEFAULT_GITHUB_REPO,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Larp Control Center — 初始化引导向导")
        self.setModal(True)
        self.setMinimumSize(640, 470)

        self.result_larp_dir: str = initial_larp_dir
        self.result_game_dir: str = initial_game_dir
        self.result_repo: str = initial_repo
        self._worker: FreshInstallWorker | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 16)
        root.setSpacing(14)

        # Header
        title = QLabel("欢迎使用 Larp Control Center")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #F8FAFC;")
        sub = QLabel("首次启动请先完成 LARP 启动器目录与 GTA6 游戏根目录的绑定校验（后续可在设置页随时修改）。")
        sub.setProperty("class", "Muted")
        sub.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(sub)

        # Mode Switch: Case A vs Case B
        self.mode_seg = SegmentedControl(
            [
                ("bind", "情况 A：我已有本地 LARP 启动器（常规绑定）"),
                ("install", "情况 B：我没有 LARP 启动器（GitHub 全新自动安装）"),
            ]
        )
        self.mode_seg.set_current("bind")
        self.mode_seg.selectionChanged.connect(self._on_mode_changed)
        root.addWidget(self.mode_seg)

        # Pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_bind_page(initial_larp_dir, initial_game_dir))
        self.stack.addWidget(self._build_install_page(initial_game_dir, initial_repo))
        root.addWidget(self.stack, 1)

        # Low-key muted signature footer
        footer = QHBoxLayout()
        author_btn = QPushButton(DISCLAIMER_SHORT)
        author_btn.setObjectName("AuthorFooterBtn")
        author_btn.setCursor(Qt.PointingHandCursor)
        author_btn.setToolTip("点击查看完整合规与免责声明")
        author_btn.clicked.connect(lambda: DisclaimerDialog(self).exec())
        footer.addStretch()
        footer.addWidget(author_btn)
        root.addLayout(footer)

        # Auto-validate if initial path supplied
        if initial_larp_dir:
            self._validate_bind_paths()

    # ── Case A Page ─────────────────────────────────────────────────────────
    def _build_bind_page(self, init_larp: str, init_game: str) -> QWidget:
        card = QFrame()
        card.setProperty("class", "Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        l1 = QLabel("1. 选择本地 LARP 启动器目录（包含 bin\\larp.exe）")
        l1.setStyleSheet("font-size: 13px; font-weight: 600;")
        row1 = QHBoxLayout()
        self.larp_edit = QLineEdit(init_larp)
        self.larp_edit.setPlaceholderText(r"例如：E:\GTA6\PAL\Larp-v1.1.6-NVIDIA")
        self.larp_edit.textChanged.connect(self._validate_bind_paths)
        b1 = QPushButton("浏览...")
        b1.setProperty("class", "SecondaryBtn")
        b1.clicked.connect(self._pick_larp_dir)
        row1.addWidget(self.larp_edit, 1)
        row1.addWidget(b1)

        self.larp_status = StatusBadge("等待选择目录", "gray")

        l2 = QLabel("2. GTA6 游戏根目录（自动从 game-dir.txt 关联，也可手动指定）")
        l2.setStyleSheet("font-size: 13px; font-weight: 600;")
        row2 = QHBoxLayout()
        self.game_edit = QLineEdit(init_game)
        self.game_edit.setPlaceholderText(r"包含 game_scarlett_master.exe 的文件夹")
        self.game_edit.textChanged.connect(self._validate_bind_paths)
        b2 = QPushButton("浏览...")
        b2.setProperty("class", "SecondaryBtn")
        b2.clicked.connect(self._pick_game_dir_bind)
        row2.addWidget(self.game_edit, 1)
        row2.addWidget(b2)

        self.game_status = StatusBadge("等待关联游戏目录", "gray")

        lay.addWidget(l1)
        lay.addLayout(row1)
        lay.addWidget(self.larp_status, 0, Qt.AlignLeft)
        lay.addSpacing(6)
        lay.addWidget(l2)
        lay.addLayout(row2)
        lay.addWidget(self.game_status, 0, Qt.AlignLeft)
        lay.addStretch()

        action_row = QHBoxLayout()
        action_row.addStretch()
        self.enter_btn = QPushButton("校验通过，进入主工作台 →")
        self.enter_btn.setProperty("class", "PrimaryBtn")
        self.enter_btn.setEnabled(False)
        self.enter_btn.clicked.connect(self._accept_bind)
        action_row.addWidget(self.enter_btn)
        lay.addLayout(action_row)
        return card

    # ── Case B Page ─────────────────────────────────────────────────────────
    def _build_install_page(self, init_game: str, init_repo: str) -> QWidget:
        card = QFrame()
        card.setProperty("class", "Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        l1 = QLabel("1. 选择 GTA6 游戏根目录（将校验 game_scarlett_master.exe）")
        l1.setStyleSheet("font-size: 13px; font-weight: 600;")
        r1 = QHBoxLayout()
        self.inst_game_edit = QLineEdit(init_game)
        self.inst_game_edit.setPlaceholderText(r"例如：E:\GTA6\GAME\GTA6.Xbox.v1.0.2.1")
        b1 = QPushButton("选择游戏目录")
        b1.setProperty("class", "SecondaryBtn")
        b1.clicked.connect(self._pick_game_dir_install)
        r1.addWidget(self.inst_game_edit, 1)
        r1.addWidget(b1)

        l2 = QLabel("2. 选择 LARP 安装部署位置（新文件夹将创建在此目录下）")
        l2.setStyleSheet("font-size: 13px; font-weight: 600;")
        r2 = QHBoxLayout()
        self.inst_dest_edit = QLineEdit(str(Path.home() / "LarpInstall"))
        b2 = QPushButton("选择位置")
        b2.setProperty("class", "SecondaryBtn")
        b2.clicked.connect(self._pick_install_parent)
        r2.addWidget(self.inst_dest_edit, 1)
        r2.addWidget(b2)

        l3 = QLabel("3. GitHub Releases 仓库地址（owner/repo）")
        l3.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.repo_edit = QLineEdit(init_repo)

        self.dl_status_lbl = QLabel("就绪：将直连 GitHub Releases 下载最新官方 Windows NVIDIA 完整包。")
        self.dl_status_lbl.setProperty("class", "Muted")
        self.dl_status_lbl.setWordWrap(True)

        self.dl_bar = QProgressBar()
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(0)
        self.dl_bar.setFixedHeight(10)

        lay.addWidget(l1)
        lay.addLayout(r1)
        lay.addWidget(l2)
        lay.addLayout(r2)
        lay.addWidget(l3)
        lay.addWidget(self.repo_edit)
        lay.addSpacing(4)
        lay.addWidget(self.dl_status_lbl)
        lay.addWidget(self.dl_bar)
        lay.addStretch()

        action_row = QHBoxLayout()
        action_row.addStretch()
        self.install_btn = QPushButton("开始从 GitHub 下载并部署 LARP")
        self.install_btn.setProperty("class", "PrimaryBtn")
        self.install_btn.clicked.connect(self._start_fresh_install)
        action_row.addWidget(self.install_btn)
        lay.addLayout(action_row)
        return card

    # ── Handlers ────────────────────────────────────────────────────────────
    def _on_mode_changed(self, key: str) -> None:
        self.stack.setCurrentIndex(0 if key == "bind" else 1)

    def _pick_larp_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择 LARP 启动器目录", self.larp_edit.text() or "")
        if d:
            self.larp_edit.setText(d)

    def _pick_game_dir_bind(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择 GTA6 游戏根目录", self.game_edit.text() or "")
        if d:
            self.game_edit.setText(d)

    def _pick_game_dir_install(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择 GTA6 游戏根目录", self.inst_game_edit.text() or "")
        if d:
            self.inst_game_edit.setText(d)

    def _pick_install_parent(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择 LARP 安装目录", self.inst_dest_edit.text() or "")
        if d:
            self.inst_dest_edit.setText(d)

    def _validate_bind_paths(self) -> None:
        larp_text = self.larp_edit.text().strip()
        if not larp_text:
            self.larp_status.set_status("等待选择 LARP 目录", "gray")
            self.enter_btn.setEnabled(False)
            return

        vres = validate_larp_dir(larp_text)
        if vres.valid:
            self.larp_status.set_status(vres.message, "green")
            if vres.detected_game_dir and not self.game_edit.text().strip():
                self.game_edit.blockSignals(True)
                self.game_edit.setText(vres.detected_game_dir)
                self.game_edit.blockSignals(False)
        else:
            self.larp_status.set_status(vres.message, "red")

        game_text = self.game_edit.text().strip()
        gres = validate_game_dir(game_text) if game_text else None
        if gres and gres.valid:
            self.game_status.set_status("GTA6 游戏目录校验通过", "green")
            if gres.detected_game_dir and gres.detected_game_dir != game_text:
                self.game_edit.blockSignals(True)
                self.game_edit.setText(gres.detected_game_dir)
                self.game_edit.blockSignals(False)
        else:
            self.game_status.set_status(
                gres.message if gres else "请选择包含 game_scarlett_master.exe 的目录",
                "yellow" if not game_text else "red",
            )

        self.enter_btn.setEnabled(bool(vres.valid and gres and gres.valid))

    def _accept_bind(self) -> None:
        self.result_larp_dir = self.larp_edit.text().strip()
        self.result_game_dir = self.game_edit.text().strip()
        # Ensure game-dir.txt is synchronized
        try:
            (Path(self.result_larp_dir) / "game-dir.txt").write_text(
                self.result_game_dir, encoding="utf-8"
            )
        except OSError:
            pass
        self.accept()

    def _start_fresh_install(self) -> None:
        gres = validate_game_dir(self.inst_game_edit.text().strip())
        if not gres.valid:
            QMessageBox.warning(self, "游戏目录无效", gres.message)
            return
        dest = self.inst_dest_edit.text().strip()
        if not dest:
            QMessageBox.warning(self, "安装位置为空", "请选择 LARP 安装部署目录。")
            return
        repo = self.repo_edit.text().strip() or DEFAULT_GITHUB_REPO

        self.install_btn.setEnabled(False)
        self.mode_seg.setEnabled(False)
        self.dl_bar.setRange(0, 0)

        self._worker = FreshInstallWorker(repo, dest, gres.detected_game_dir)
        self._worker.progress.connect(self._on_dl_progress)
        self._worker.finished_ok.connect(self._on_dl_success)
        self._worker.failed.connect(self._on_dl_failed)
        self._worker.start()

    def _on_dl_progress(self, downloaded: int, total: int, speed: float, msg: str) -> None:
        if total > 0:
            self.dl_bar.setRange(0, 100)
            pct = int((downloaded / total) * 100)
            self.dl_bar.setValue(pct)
            dl_mb = downloaded / (1024 * 1024)
            tot_mb = total / (1024 * 1024)
            self.dl_status_lbl.setText(f"{msg}  {dl_mb:.1f} / {tot_mb:.1f} MB ({pct}%) · {speed:.2f} MB/s")
        else:
            self.dl_bar.setRange(0, 0)
            self.dl_status_lbl.setText(msg)

    def _on_dl_success(self, larp_dir: str, tag: str) -> None:
        self.result_larp_dir = larp_dir
        self.result_game_dir = validate_game_dir(self.inst_game_edit.text().strip()).detected_game_dir
        self.result_repo = self.repo_edit.text().strip() or DEFAULT_GITHUB_REPO
        QMessageBox.information(
            self,
            "部署完成",
            f"已成功从 GitHub 部署 LarpCity {tag} 至：\n{larp_dir}\n即将进入主工作台。",
        )
        self.accept()

    def _on_dl_failed(self, err: str) -> None:
        self.install_btn.setEnabled(True)
        self.mode_seg.setEnabled(True)
        self.dl_bar.setRange(0, 100)
        self.dl_bar.setValue(0)
        self.dl_status_lbl.setText(f"部署失败：{err}")
        QMessageBox.critical(
            self,
            "GitHub 下载/部署失败",
            f"{err}\n\n请检查您的 GitHub 网络连通性或代理设置后重试。",
        )
