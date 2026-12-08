"""
Persistent local state manager for Larp Control Center.
Works seamlessly both in Python source mode and frozen PyInstaller .exe mode.
Auto-binds the user's existing local Larp setup on first launch if present,
preserving all active settings untouched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from core.presets import DEFAULT_GITHUB_REPO


def get_app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(rel_path: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        cand = Path(sys._MEIPASS) / rel_path
        if cand.exists():
            return cand
    return get_app_base_dir() / rel_path


STATE_FILE = get_app_base_dir() / "app_state.json"

# Auto-detect if exe/script is placed directly inside a Larp folder or beside a Larp subfolder
KNOWN_LOCAL_LARP_CANDIDATES = [
    get_app_base_dir(),
    get_app_base_dir() / "Larp",
]

DEFAULT_STATE: dict[str, Any] = {
    "larp_dir": "",
    "game_dir": "",
    "github_repo": DEFAULT_GITHUB_REPO,
    "optimization_mode": "preset",   # "recommended" | "preset"
    "active_preset": "medium",       # matches current 2650MB + Series X + DLSS Perf/K + 2x FG setup
    "console_mode": "series-x",      # series-x | series-s
    "rtx30_dlss_fg_enabled": True,   # matches user's active DLSS 2x FG setup
    "auto_clean_bg_on_launch": False,
    "skip_intro": True,
    "last_recommended_plan": None,
}


def _auto_detect_initial_paths() -> tuple[str, str]:
    from core.github_updater import validate_larp_dir

    for cand in KNOWN_LOCAL_LARP_CANDIDATES:
        try:
            vr = validate_larp_dir(cand)
            if vr.valid and vr.detected_game_dir:
                return str(cand), vr.detected_game_dir
        except Exception:
            continue
    return "", ""


class AppState:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or STATE_FILE
        self.data: dict[str, Any] = dict(DEFAULT_STATE)
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    merged = dict(DEFAULT_STATE)
                    merged.update(loaded)
                    self.data = merged
                    return
            except Exception:
                self.data = dict(DEFAULT_STATE)

        # First launch: auto-bind current working setup if present on disk
        larp_dir, game_dir = _auto_detect_initial_paths()
        if larp_dir and game_dir:
            self.data["larp_dir"] = larp_dir
            self.data["game_dir"] = game_dir
            self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any, auto_save: bool = True) -> None:
        self.data[key] = value
        if auto_save:
            self.save()
