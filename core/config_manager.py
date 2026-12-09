"""
Configuration Manager for Larp Control Center.
Handles safe, comment-preserving read/write of:
  - options.ini
  - data/7952987A/settings.ini
  - controls.ini
  - mods/worldsmith/settings.txt
  - bin/launch.ps1
Every write creates an automatic timestamped backup under <LarpDir>/backup/
and supports one-click restore of the latest backup or factory defaults.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from core.presets import GRAPHICS_PRESETS, TITLE_ID, get_bundled_asset

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

LCC_BLOCK_START = "# >>> LCC-OPTIMIZATION-START (Managed by Larp Control Center)"
LCC_BLOCK_END = "# <<< LCC-OPTIMIZATION-END"

LogFn = Callable[[str], None]


class ConfigManager:
    def __init__(self, larp_dir: str | Path, logger: LogFn | None = None) -> None:
        self.larp_dir = Path(larp_dir)
        self._log = logger or (lambda _msg: None)

    # ── Paths ───────────────────────────────────────────────────────────────
    @property
    def options_path(self) -> Path:
        return self.larp_dir / "options.ini"

    @property
    def settings_path(self) -> Path:
        return self.larp_dir / "data" / TITLE_ID / "settings.ini"

    @property
    def controls_path(self) -> Path:
        return self.larp_dir / "controls.ini"

    @property
    def launch_ps1_path(self) -> Path:
        return self.larp_dir / "bin" / "launch.ps1"

    @property
    def worldsmith_settings_path(self) -> Path:
        return self.larp_dir / "mods" / "worldsmith" / "settings.txt"

    @property
    def game_dir_txt_path(self) -> Path:
        return self.larp_dir / "game-dir.txt"

    @property
    def backup_root(self) -> Path:
        return self.larp_dir / "backup"

    # ── Automatic Backup & Restore ──────────────────────────────────────────
    def create_backup(self, tag: str = "auto") -> Path:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = self.backup_root / f"lcc-{tag}-{ts}"
        dest.mkdir(parents=True, exist_ok=True)
        targets = [
            (self.options_path, "options.ini"),
            (self.settings_path, "settings.ini"),
            (self.controls_path, "controls.ini"),
            (self.launch_ps1_path, "launch.ps1"),
            (self.worldsmith_settings_path, "worldsmith-settings.txt"),
        ]
        copied = 0
        for src, name in targets:
            if src.exists():
                shutil.copy2(src, dest / name)
                copied += 1
        self._log(f"[备份] 已自动备份 {copied} 个配置文件至 {dest}")
        return dest

    def list_backups(self) -> list[Path]:
        if not self.backup_root.exists():
            return []
        dirs = [p for p in self.backup_root.iterdir() if p.is_dir() and p.name.startswith("lcc-")]
        return sorted(dirs, key=lambda p: p.name, reverse=True)

    def restore_latest_backup(self) -> tuple[bool, str]:
        backups = self.list_backups()
        if not backups:
            return False, "未找到由本工具创建的备份记录。"
        latest = backups[0]
        mapping = [
            ("options.ini", self.options_path),
            ("settings.ini", self.settings_path),
            ("controls.ini", self.controls_path),
            ("launch.ps1", self.launch_ps1_path),
            ("worldsmith-settings.txt", self.worldsmith_settings_path),
        ]
        restored = 0
        for fname, dst in mapping:
            src = latest / fname
            if src.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                restored += 1
        msg = f"已从备份 {latest.name} 还原 {restored} 个配置文件。"
        self._log(f"[还原] {msg}")
        return True, msg

    def restore_factory_defaults(self) -> tuple[bool, str]:
        self.create_backup("before-reset")
        # Reset options.ini
        self._write_kv_updates(self.options_path, {"frame_rate": "60", "stream_budget": "default"})
        # Reset core picture/untested settings in settings.ini to default
        if self.settings_path.exists():
            lines = self.settings_path.read_text(encoding="utf-8", errors="replace").splitlines()
            new_lines = []
            for line in lines:
                m = re.match(r"^(\s*[a-zA-Z0-9_]+\s*=\s*)(.+)$", line)
                if m and not line.lstrip().startswith((";", "#")):
                    new_lines.append(f"{m.group(1)}default")
                else:
                    new_lines.append(line)
            self.settings_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        # Strip managed block from launch.ps1
        self._update_launch_ps1_env({}, clear_all_managed=True)
        msg = "已自动备份旧配置，并将 options.ini / settings.ini / launch.ps1 恢复为出厂默认状态。"
        self._log(f"[重置] {msg}")
        return True, msg

    # ── Generic Comment-Preserving INI/KV Helpers ───────────────────────────
    @staticmethod
    def _read_kv(path: Path) -> dict[str, str]:
        data: dict[str, str] = {}
        if not path.exists():
            return data
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            clean = re.sub(r"[;#].*$", "", raw).strip()
            if not clean or clean.startswith("[") or "=" not in clean:
                continue
            k, v = clean.split("=", 1)
            data[k.strip()] = v.strip()
        return data

    @staticmethod
    def _write_kv_updates(path: Path, updates: dict[str, str]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            prefix = "[picture]\n" if path.name.lower() == "settings.ini" else ""
            content = prefix + "\n".join(f"{k} = {v}" for k, v in updates.items()) + "\n"
            path.write_text(content, encoding="utf-8")
            return

        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        remaining = dict(updates)
        written_keys: set[str] = set()
        # Support alias texture_upgrades_a_frame <-> max_tex_upgrades_per_frame & deduplicate keys
        new_lines: list[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith((";", "#", "[")) and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key in written_keys:
                    continue
                if key in remaining:
                    new_lines.append(f"{key} = {remaining.pop(key)}")
                    written_keys.add(key)
                    continue
                if key == "max_tex_upgrades_per_frame" and "texture_upgrades_a_frame" in remaining:
                    new_lines.append(f"{key} = {remaining.pop('texture_upgrades_a_frame')}")
                    written_keys.add(key)
                    written_keys.add("texture_upgrades_a_frame")
                    continue
                if key == "texture_upgrades_a_frame" and "max_tex_upgrades_per_frame" in remaining:
                    new_lines.append(f"{key} = {remaining.pop('max_tex_upgrades_per_frame')}")
                    written_keys.add(key)
                    written_keys.add("max_tex_upgrades_per_frame")
                    continue
            new_lines.append(line)

        for k, v in remaining.items():
            new_lines.append(f"{k} = {v}")

        path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # ── launch.ps1 Managed Env Block ────────────────────────────────────────
    def read_launch_env(self) -> dict[str, str]:
        env: dict[str, str] = {}
        if not self.launch_ps1_path.exists():
            return env
        text = self.launch_ps1_path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("#"):
                continue
            m = re.match(r"^\$env:(LARP_[A-Z0-9_]+)\s*=\s*'([^']*)'", s)
            if m:
                env[m.group(1)] = m.group(2)
            else:
                m2 = re.match(r'^\$env:(LARP_[A-Z0-9_]+)\s*=\s*"([^"]*)"', s)
                if m2:
                    env[m2.group(1)] = m2.group(2)
        return env

    def _update_launch_ps1_env(
        self,
        env_updates: dict[str, str],
        priority_above_normal: bool = True,
        enable_mfg_unlocker: bool | None = None,
        clear_all_managed: bool = False,
    ) -> None:
        if not self.launch_ps1_path.exists():
            return
        text = self.launch_ps1_path.read_text(encoding="utf-8", errors="replace")

        # Remove any existing LCC managed block first
        block_re = re.compile(
            re.escape(LCC_BLOCK_START) + r".*?" + re.escape(LCC_BLOCK_END) + r"\r?\n?",
            re.DOTALL,
        )
        text = block_re.sub("", text)

        # Also clean duplicate loose lines for keys we manage so there is no conflict
        managed_keys = set(env_updates.keys())
        if enable_mfg_unlocker is not None:
            managed_keys.update(
                {
                    "LARP_MFG_UNLOCKER",
                    "LARP_MFG_UNLOCKER_DLL",
                    "LARP_STREAMLINE_DIR",
                    "LARP_FG_BACKEND",
                }
            )
        if clear_all_managed:
            managed_keys.update(
                {
                    "LARP_DLSS_PRESET",
                    "LARP_UPSCALER",
                    "LARP_UPSCALER_SCALE",
                    "LARP_REFLEX",
                    "LARP_FRAME_GENERATION",
                    "LARP_FRAME_GENERATOR",
                    "LARP_FG_BACKEND",
                    "LARP_WAIT_SPIN_US",
                    "LARP_DSTORAGE_STAGING_MB",
                    "LARP_DSTORAGE_WORKERS",
                    "LARP_CORES",
                    "LARP_KEPT_MIPS_MB",
                    "LARP_MFG_UNLOCKER",
                    "LARP_MFG_UNLOCKER_DLL",
                    "LARP_STREAMLINE_DIR",
                    "LARP_FIRST_PERSON",
                    "LARP_LMB_MELEE",
                }
            )

        cleaned_lines: list[str] = []
        for line in text.splitlines():
            s = line.strip()
            skip = False
            if not s.startswith("#"):
                m = re.match(r"^\$env:(LARP_[A-Z0-9_]+)\s*=", s)
                if m and m.group(1) in managed_keys:
                    skip = True
            if not skip:
                cleaned_lines.append(line)

        if not clear_all_managed:
            block_lines = [LCC_BLOCK_START]
            for k, v in env_updates.items():
                if v != "":
                    block_lines.append(f"$env:{k} = '{v}'")
            if enable_mfg_unlocker is True:
                block_lines.append("$env:LARP_MFG_UNLOCKER = '1'")
                block_lines.append("$env:LARP_MFG_UNLOCKER_DLL = Join-Path $bin 'mfg\\MFGUnlocker.dll'")
                block_lines.append("$env:LARP_STREAMLINE_DIR = Join-Path $bin 'streamline'")
                block_lines.append("$env:LARP_FG_BACKEND = 'streamline'")
            block_lines.append(LCC_BLOCK_END)
            block_str = "\n".join(block_lines)

            # Insert right after $env:LARP_TRAINER or $env:LARP_PROMPTS
            inserted = False
            final_lines: list[str] = []
            for line in cleaned_lines:
                final_lines.append(line)
                if not inserted and ("$env:LARP_TRAINER" in line or "$env:LARP_PROMPTS" in line):
                    if "$env:LARP_TRAINER" in line:
                        final_lines.append(block_str)
                        inserted = True
            if not inserted:
                # Fallback: insert before $logs =
                rebuilt: list[str] = []
                for line in final_lines:
                    if not inserted and line.strip().startswith("$logs ="):
                        rebuilt.append(block_str)
                        inserted = True
                    rebuilt.append(line)
                final_lines = rebuilt if inserted else (final_lines + [block_str])
            cleaned_lines = final_lines

        out_text = "\n".join(cleaned_lines) + "\n"

        # Ensure AboveNormal priority line exists cleanly once
        if priority_above_normal and "PriorityClass" not in out_text:
            out_text = out_text.replace(
                "$null = $p.Handle\n$p.WaitForExit()",
                "$null = $p.Handle\ntry { $p.PriorityClass = 'AboveNormal' } catch {}\n$p.WaitForExit()",
            )

        self.launch_ps1_path.write_text(out_text, encoding="utf-8")

    # ── High-Level Operations ───────────────────────────────────────────────
    def apply_preset(self, preset_id: str, rtx30_dlss_fg_enabled: bool = False) -> dict[str, Any]:
        preset = GRAPHICS_PRESETS[preset_id]
        self.create_backup(f"preset-{preset_id}")

        self._write_kv_updates(self.options_path, preset["options"])
        settings_updates = dict(preset["settings"])
        if rtx30_dlss_fg_enabled:
            settings_updates["frame_generator"] = "dlss"
            settings_updates["frame_generation"] = "2x"
        self._write_kv_updates(self.settings_path, settings_updates)

        env_updates = dict(preset.get("env", {}))
        env_updates.setdefault("LARP_WAIT_SPIN_US", "50")
        env_updates.setdefault("LARP_DSTORAGE_STAGING_MB", "128")
        env_updates.setdefault("LARP_DSTORAGE_WORKERS", "4")
        env_updates.setdefault("LARP_CORES", "fast")
        self._update_launch_ps1_env(
            env_updates,
            priority_above_normal=True,
            enable_mfg_unlocker=rtx30_dlss_fg_enabled,
        )
        self._log(f"[预设切换] 已应用画质档位：{preset['label']}（主机模式: {preset['console']}）")
        return preset

    def apply_recommended_plan(
        self,
        plan: dict[str, Any],
        rtx30_dlss_fg_enabled: bool = False,
    ) -> None:
        self.create_backup("smart-recommended")
        options = dict(plan.get("options", {}))
        settings = dict(plan.get("settings", {}))
        env = dict(plan.get("env", {}))

        # If RTX 30 DLSS FG is active on 8GB card, reserve ~300 MB extra VRAM headroom
        if rtx30_dlss_fg_enabled:
            settings["frame_generator"] = "dlss"
            settings["frame_generation"] = "2x"
            sb = options.get("stream_budget", "default")
            if sb.isdigit() and int(sb) > 2700:
                options["stream_budget"] = "2650"

        self._write_kv_updates(self.options_path, options)
        self._write_kv_updates(self.settings_path, settings)
        self._update_launch_ps1_env(
            env,
            priority_above_normal=True,
            enable_mfg_unlocker=rtx30_dlss_fg_enabled,
        )
        self._log(
            f"[智能优化] 已写入日志推荐配置：stream_budget={options.get('stream_budget')}, "
            f"DLSS Preset={env.get('LARP_DLSS_PRESET', 'K')}, Reflex={settings.get('reflex', 'boost')}"
        )

    def check_dlss_upscaler_dll(self) -> tuple[bool, str]:
        dlss_dll = self.larp_dir / "bin" / "dlss" / "nvngx_dlss.dll"
        if dlss_dll.exists():
            return True, str(dlss_dll)
        return False, r"bin\dlss\nvngx_dlss.dll"

    def check_mfg_components(self) -> tuple[bool, list[str]]:
        missing: list[str] = []
        mfg_dll = self.larp_dir / "bin" / "mfg" / "MFGUnlocker.dll"
        if not mfg_dll.exists():
            missing.append(r"bin\mfg\MFGUnlocker.dll")
        dlssg_dll = self.larp_dir / "bin" / "dlss" / "nvngx_dlssg.dll"
        if not dlssg_dll.exists():
            missing.append(r"bin\dlss\nvngx_dlssg.dll")
        sl_dir = self.larp_dir / "bin" / "streamline"
        for f in ("sl.interposer.dll", "sl.common.dll", "sl.dlss_g.dll", "sl.reflex.dll", "sl.pcl.dll"):
            if not (sl_dir / f).exists():
                missing.append(f"bin\\streamline\\{f}")
        return len(missing) == 0, missing

    @staticmethod
    def has_bundled_dlss_pack() -> bool:
        return get_bundled_asset("dlss_fg_pack.zip") is not None

    def deploy_bundled_dlss_pack(self, include_upscaler_if_missing: bool = True) -> tuple[bool, list[str]]:
        """Auto-extract built-in offline MFGUnlocker + Streamline + nvngx_dlssg/nvngx_dlss into <LarpDir>/bin/."""
        pack = get_bundled_asset("dlss_fg_pack.zip")
        if not pack:
            return False, []
        deployed: list[str] = []
        with zipfile.ZipFile(pack, "r") as zf:
            for member in zf.namelist():
                if member.endswith("/"):
                    continue
                low = member.lower()
                dst = self.larp_dir / Path(member)
                # Don't unnecessarily overwrite existing 56MB nvngx_dlss.dll if already present
                if low.endswith("nvngx_dlss.dll") and dst.exists() and dst.stat().st_size > 1_000_000:
                    continue
                if low.endswith("nvngx_dlss.dll") and not include_upscaler_if_missing:
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member, "r") as src_f, open(dst, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                ads = str(dst) + ":Zone.Identifier"
                if os.path.exists(ads):
                    try:
                        os.remove(ads)
                    except OSError:
                        pass
                deployed.append(member)
        if deployed:
            self._log(f"[内置组件] 已离线自动释放 {len(deployed)} 个 DLSS/补帧核心文件到 Larp 目录。")
        return True, deployed

    def import_mfg_components(self, src_path: str | Path) -> tuple[bool, str]:
        """Import MFGUnlocker.dll & Streamline sl.*.dll from a user-selected ZIP or folder."""
        src = Path(src_path)
        if not src.exists():
            return False, "所选文件或文件夹不存在。"
        tmp_dir: Path | None = None
        search_root = src
        try:
            if src.is_file() and src.suffix.lower() == ".zip":
                tmp_dir = Path(tempfile.mkdtemp(prefix="lcc_mfg_imp_"))
                with zipfile.ZipFile(src, "r") as zf:
                    zf.extractall(tmp_dir)
                search_root = tmp_dir

            copied: list[str] = []
            mfg_dir = self.larp_dir / "bin" / "mfg"
            sl_dir = self.larp_dir / "bin" / "streamline"
            dlss_dir = self.larp_dir / "bin" / "dlss"

            for f in search_root.rglob("*.dll"):
                low = f.name.lower()
                dst: Path | None = None
                if low == "mfgunlocker.dll":
                    mfg_dir.mkdir(parents=True, exist_ok=True)
                    dst = mfg_dir / "MFGUnlocker.dll"
                elif low.startswith("sl.") and low.endswith(".dll"):
                    sl_dir.mkdir(parents=True, exist_ok=True)
                    dst = sl_dir / f.name
                elif low.startswith("nvngx_dlss") and low.endswith(".dll"):
                    dlss_dir.mkdir(parents=True, exist_ok=True)
                    dst = dlss_dir / f.name
                if dst is not None:
                    shutil.copy2(f, dst)
                    ads = str(dst) + ":Zone.Identifier"
                    if os.path.exists(ads):
                        try:
                            os.remove(ads)
                        except OSError:
                            pass
                    copied.append(str(dst.relative_to(self.larp_dir)))

            if not copied:
                return False, "所选路径中未找到 MFGUnlocker.dll、sl.*.dll 或 nvngx_dlss*.dll 组件文件。"
            ok_all, still_missing = self.check_mfg_components()
            self._log(f"[补帧组件导入] 已导入 {len(copied)} 个 DLL：{', '.join(copied)}")
            if ok_all:
                return True, f"成功导入 {len(copied)} 个组件，Streamline + MFGUnlocker 组件已完整！"
            return True, f"已导入 {len(copied)} 个文件，但仍缺少：\n" + "\n".join(f"• {m}" for m in still_missing)
        except Exception as exc:
            return False, f"导入补帧组件失败：{exc}"
        finally:
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)

    def force_enable_dlss_upscaler(
        self,
        mode: str = "balanced",
        preset: str = "K",
        rtx30_dlss_fg_enabled: bool = False,
    ) -> tuple[bool, str]:
        """Auto-deploy built-in nvngx_dlss.dll if missing, and enable DLSS Super Resolution (Preset K)."""
        ok_dlss, dlss_info = self.check_dlss_upscaler_dll()
        deployed_note = ""
        if not ok_dlss and self.has_bundled_dlss_pack():
            try:
                self.deploy_bundled_dlss_pack(include_upscaler_if_missing=True)
                ok_dlss, dlss_info = self.check_dlss_upscaler_dll()
                if ok_dlss:
                    deployed_note = "\n• 已自动从启动器内置包释放 nvngx_dlss.dll（免下载）"
            except Exception as exc:
                self._log(f"[内置组件] 释放 nvngx_dlss.dll 失败：{exc}")
        if not ok_dlss:
            return (
                False,
                f"未检测到核心超分库 {dlss_info}！\n请确保使用 Windows NVIDIA 版 Larp 或点击【导入组件】补齐 nvngx_dlss.dll。",
            )

        self.create_backup("force-dlss-sr")
        cur_st = self._read_kv(self.settings_path)
        chosen_mode = cur_st.get("upscaler_mode", "default")
        if chosen_mode in ("default", "off", ""):
            chosen_mode = mode

        self._write_kv_updates(
            self.settings_path,
            {
                "upscaler": "dlss",
                "upscaler_mode": chosen_mode,
                "reflex": "boost",
            },
        )
        env = self._preserve_non_mfg_env()
        # Keep F10 live-editable: set DLSS Preset K in launch.ps1 without hard-locking F10 upscaler switches
        env.pop("LARP_UPSCALER", None)
        env.pop("LARP_UPSCALER_SCALE", None)
        env["LARP_DLSS_PRESET"] = preset
        self._update_launch_ps1_env(
            env,
            priority_above_normal=True,
            enable_mfg_unlocker=rtx30_dlss_fg_enabled,
        )
        msg = (
            f"已开启 DLSS 超分（同时保留游戏内 F10 实时可调）：{deployed_note}\n"
            f"• 超分引擎：DLSS（nvngx_dlss.dll 已就绪）\n"
            f"• 超分档位：{chosen_mode}  |  模型预设：Transformer Preset {preset}\n"
            f"• NVIDIA Reflex：Boost\n\n"
            f"请通过本启动器（或 series-x.cmd）重启游戏生效，进游戏按 F10 可确认超分已生效为 DLSS。"
        )
        self._log(f"[DLSS超分] 已写入 settings.ini (upscaler=dlss, mode={chosen_mode}) + LARP_DLSS_PRESET={preset}")
        return True, msg

    def set_rtx30_dlss_fg(
        self,
        enabled: bool,
        is_native_rtx40_plus: bool = False,
        hags_enabled: bool = True,
    ) -> tuple[bool, str]:
        self.create_backup("rtx30-dlss-fg")
        env = self._preserve_non_mfg_env()
        if enabled:
            # Automatically deploy all built-in offline DLSS + Streamline + MFGUnlocker DLLs!
            deployed_files: list[str] = []
            ok_dlss, dlss_missing = self.check_dlss_upscaler_dll()
            ok_mfg, missing = self.check_mfg_components()
            if (not ok_dlss or not ok_mfg) and self.has_bundled_dlss_pack():
                try:
                    _, deployed_files = self.deploy_bundled_dlss_pack(include_upscaler_if_missing=True)
                    ok_dlss, dlss_missing = self.check_dlss_upscaler_dll()
                    ok_mfg, missing = self.check_mfg_components()
                except PermissionError as exc:
                    return False, f"写入内置补帧组件失败（请先关闭正在运行的游戏后重试）：{exc}"
                except Exception as exc:
                    return False, f"释放内置补帧组件失败：{exc}"

            if not ok_dlss:
                return (
                    False,
                    f"开启失败：缺少 DLSS 超分运行库 {dlss_missing}。\n请点击【导入补帧/DLSS 组件】补齐后再试。",
                )

            if not is_native_rtx40_plus and not ok_mfg:
                msg = (
                    "开启未生效：检测到缺少 RTX 20/30 系补帧组件：\n"
                    + "\n".join(f"• {m}" for m in missing)
                    + "\n\n请使用含内置组件的完整版 LarpControlCenter.exe 或点击【导入补帧/DLSS 组件】补齐。"
                )
                self._log(f"[DLSS补帧] 拦截：缺少组件 {', '.join(missing)}")
                return False, msg

            # Frame generation REQUIRES upscaler = dlss (or fsr)
            cur_st = self._read_kv(self.settings_path)
            chosen_mode = cur_st.get("upscaler_mode", "default")
            if chosen_mode in ("default", "off", ""):
                chosen_mode = "performance"

            self._write_kv_updates(
                self.settings_path,
                {
                    "upscaler": "dlss",
                    "upscaler_mode": chosen_mode,
                    "frame_generator": "dlss",
                    "frame_generation": "2x",
                    "reflex": "boost",
                },
            )
            # Clear any env locks that would prevent F10 from toggling live, keep MFG/Streamline/Preset K active
            for k in ("LARP_UPSCALER", "LARP_UPSCALER_SCALE", "LARP_FRAME_GENERATOR", "LARP_FRAME_GENERATION", "LARP_REFLEX"):
                env.pop(k, None)
            env["LARP_DLSS_PRESET"] = env.get("LARP_DLSS_PRESET", "K") or "K"

            self._update_launch_ps1_env(
                env,
                priority_above_normal=True,
                enable_mfg_unlocker=(not is_native_rtx40_plus),
            )

            # Keep stream_budget safe on 8GB cards when FG is turned on
            opts = self._read_kv(self.options_path)
            sb = opts.get("stream_budget", "default")
            if sb.isdigit() and int(sb) > 2500 and not is_native_rtx40_plus:
                self._write_kv_updates(self.options_path, {"stream_budget": "2300"})

            auto_dep_line = (
                f"\n• 已离线自动释放 {len(deployed_files)} 个内置 DLL（MFGUnlocker + Streamline + nvngx_dlssg，无需手动下载）"
                if deployed_files
                else "\n• 已校验 MFGUnlocker + Streamline + nvngx_dlssg 全部组件完整"
            )
            hags_warn = ""
            if not hags_enabled:
                hags_warn = "\n\n⚠ 特别提醒：检测到您尚未开启 Windows【硬件加速 GPU 计划 (HAGS)】，请去 Windows 设置 → 系统 → 显示 → 图形设置中开启并重启电脑，否则补帧无法生效！"

            if is_native_rtx40_plus:
                msg = (
                    "已强制开启 RTX 40/50 系原生 DLSS 2x 补帧 + DLSS 超分 (Preset K) + Reflex Boost！"
                    + auto_dep_line
                    + "\n• 请务必通过本启动器（或 series-x.cmd）重启游戏生效，且进游戏按 F10 仍可实时微调。"
                    + hags_warn
                )
            else:
                msg = (
                    "已强制开启 RTX 20/30 系 DLSS 2x 补帧（Streamline + MFGUnlocker + DLSS 超分 + Reflex Boost）！"
                    + auto_dep_line
                    + "\n• 请务必通过本启动器（或 series-x.cmd）重启游戏生效，勿直接双击 bin\\larp.exe！"
                    + hags_warn
                )
            self._log(f"[DLSS补帧] {msg.splitlines()[0]}")
            return True, msg
        else:
            env.pop("LARP_FRAME_GENERATOR", None)
            env.pop("LARP_FRAME_GENERATION", None)
            env.pop("LARP_FG_BACKEND", None)
            self._update_launch_ps1_env(
                env,
                priority_above_normal=True,
                enable_mfg_unlocker=False,
            )
            self._write_kv_updates(
                self.settings_path,
                {"frame_generator": "fsr"},
            )
            msg = "已关闭强制 DLSS 补帧，已回退为原生 FSR 3.1.6 补帧（重启游戏生效）。"
            self._log(f"[DLSS补帧] {msg}")
            return True, msg

    def read_stream_budget(self) -> str:
        opts = self._read_kv(self.options_path)
        return opts.get("stream_budget", "default") or "default"

    def set_stream_budget(self, value: str) -> tuple[bool, str]:
        val = value.strip().lower()
        if val != "default" and (not val.isdigit() or not (1000 <= int(val) <= 6500)):
            return False, "stream_budget 必须为 default 或 1000 ~ 6500 之间的整数 (MB)。"
        self.create_backup("stream-budget")
        self._write_kv_updates(self.options_path, {"stream_budget": val})
        label = "default（由 Larp 自动按显存决定）" if val == "default" else f"{val} MB"
        msg = f"已自动备份旧配置，并将 options.ini 中的 stream_budget 更新为 {label}（重启游戏生效）。"
        self._log(f"[显存预算] stream_budget = {val}")
        return True, msg

    def _preserve_non_mfg_env(self) -> dict[str, str]:
        cur = self.read_launch_env()
        keep_keys = (
            "LARP_CONTROLS",
            "LARP_XMA_PRIORITY",
            "LARP_MOUSE_CAMERA",
            "LARP_FIRST_PERSON",
            "LARP_LMB_MELEE",
            "LARP_DLSS_PRESET",
            "LARP_UPSCALER",
            "LARP_UPSCALER_SCALE",
            "LARP_REFLEX",
            "LARP_FRAME_GENERATOR",
            "LARP_FRAME_GENERATION",
            "LARP_WAIT_SPIN_US",
            "LARP_DSTORAGE_STAGING_MB",
            "LARP_DSTORAGE_WORKERS",
            "LARP_CORES",
            "LARP_KEPT_MIPS_MB",
        )
        return {k: cur[k] for k in keep_keys if k in cur}

    # ── F10 Visual Sync Panel ───────────────────────────────────────────────
    def read_f10_snapshot(self) -> dict[str, str]:
        opts = self._read_kv(self.options_path)
        st = self._read_kv(self.settings_path)
        ctrl = self._read_kv(self.controls_path)
        env = self.read_launch_env()

        snap = {
            "frame_rate": opts.get("frame_rate", "60"),
            "stream_budget": opts.get("stream_budget", "default"),
            "resolution": st.get("resolution", "default"),
            "scaling_mode": st.get("scaling_mode", "default"),
            "upscaler": st.get("upscaler", "default"),
            "upscaler_mode": st.get("upscaler_mode", "default"),
            "upscaler_sharpening": st.get("upscaler_sharpening", "default"),
            "exposure": st.get("exposure", "default"),
            "frame_generation": st.get("frame_generation", "default"),
            "frame_generator": st.get("frame_generator", "default"),
            "reflex": st.get("reflex", "default"),
            "texture_detail": st.get("texture_detail", "default"),
            "nvapi_cvv": st.get("nvapi_cvv", "default"),
            "motion_blur": st.get("motion_blur", "default"),
            "first_person": st.get("first_person", "default"),
            "vrs_enabled": st.get("vrs_enabled", "default"),
            "shadow_particle_shadows": st.get("shadow_particle_shadows", "default"),
            "texture_upgrades_a_frame": st.get(
                "texture_upgrades_a_frame",
                st.get("max_tex_upgrades_per_frame", "default"),
            ),
            "dlss_preset": env.get("LARP_DLSS_PRESET", "K"),
            "kept_mips_mb": env.get("LARP_KEPT_MIPS_MB", ""),
            "keyboard_driving": ctrl.get("keyboard_driving", "1"),
            "lmb_melee": ctrl.get("lmb_melee", "1"),
            "lock_disable_fp": "1" if env.get("LARP_FIRST_PERSON") == "off" else "0",
        }
        return snap

    def save_f10_snapshot(self, values: dict[str, str], rtx30_dlss_fg_enabled: bool) -> None:
        self.create_backup("f10-sync")
        self._write_kv_updates(
            self.options_path,
            {
                "frame_rate": values.get("frame_rate", "60"),
                "stream_budget": values.get("stream_budget", "default") or "default",
            },
        )
        settings_keys = [
            "resolution",
            "scaling_mode",
            "upscaler",
            "upscaler_mode",
            "upscaler_sharpening",
            "exposure",
            "frame_generation",
            "frame_generator",
            "reflex",
            "texture_detail",
            "nvapi_cvv",
            "motion_blur",
            "first_person",
            "vrs_enabled",
            "shadow_particle_shadows",
            "texture_upgrades_a_frame",
        ]
        st_updates = {k: values[k] for k in settings_keys if k in values}
        if values.get("lock_disable_fp") == "1":
            st_updates["first_person"] = "off"
        self._write_kv_updates(self.settings_path, st_updates)

        # Update controls.ini cleanly
        self._write_kv_updates(
            self.controls_path,
            {
                "enabled": "1",
                "profile": "modern",
                "keyboard_driving": values.get("keyboard_driving", "1"),
                "lmb_melee": values.get("lmb_melee", "1"),
            },
        )

        # Update launch.ps1 env
        env = self._preserve_non_mfg_env()
        env["LARP_CONTROLS"] = "mnk"
        env["LARP_MOUSE_CAMERA"] = "direct"
        env["LARP_XMA_PRIORITY"] = "2"
        env["LARP_DLSS_PRESET"] = values.get("dlss_preset", "K")
        env["LARP_LMB_MELEE"] = values.get("lmb_melee", "1")
        if values.get("lock_disable_fp") == "1":
            env["LARP_FIRST_PERSON"] = "off"
            self._disable_worldsmith_first_person()
        else:
            env.pop("LARP_FIRST_PERSON", None)

        km = values.get("kept_mips_mb", "").strip()
        if km.isdigit() and int(km) > 0:
            env["LARP_KEPT_MIPS_MB"] = km
        else:
            env.pop("LARP_KEPT_MIPS_MB", None)

        self._update_launch_ps1_env(
            env,
            priority_above_normal=True,
            enable_mfg_unlocker=rtx30_dlss_fg_enabled,
        )
        self._log("[F10 同步] 所有图形、流式与键鼠参数已保存并写入本地配置文件。")

    def _disable_worldsmith_first_person(self) -> None:
        if not self.worldsmith_settings_path.exists():
            return
        lines = self.worldsmith_settings_path.read_text(encoding="utf-8", errors="replace").splitlines()
        new_lines: list[str] = []
        for line in lines:
            if line.startswith("toggles="):
                hex_val = line.split("=", 1)[1].strip()
                try:
                    num = int(hex_val, 16)
                    num &= ~0x8000000  # clear WorldSmith first-person bit
                    new_lines.append(f"toggles={num:x}")
                except ValueError:
                    new_lines.append(line)
            elif line.startswith("key_fp="):
                new_lines.append("key_fp=87")  # VK_F24 (non-existent on physical keyboard)
            elif line.startswith("pad_fp="):
                new_lines.append("pad_fp=0")
            else:
                new_lines.append(line)
        self.worldsmith_settings_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # ── Utility Toolbox Actions ─────────────────────────────────────────────
    def repair_terrain_textures(
        self,
        vram_total_mib: int = 8192,
        ultra_mode: bool = False,
    ) -> tuple[bool, str]:
        """Fix blurry terrain/ground textures caused by aggressive auto stream_budget clamp & mip LOD bias."""
        self.create_backup("texture-repair")

        vram_gb = vram_total_mib / 1024.0 if vram_total_mib > 0 else 8.0
        if ultra_mode or vram_gb >= 15.0:
            budget = "5800"
            tier_label = "大显存高清模式 (5800 MB)"
            rebalance = False
        elif vram_gb >= 10.0:
            budget = "4600"
            tier_label = "10~12GB 显存模式 (4600 MB)"
            rebalance = False
        elif vram_gb >= 7.0:
            budget = "2300"
            tier_label = "8GB 显存防爆清晰模式 (2300 MB)"
            rebalance = True
        else:
            budget = "2000"
            tier_label = "6GB 显存稳帧模式 (2000 MB)"
            rebalance = True

        self._write_kv_updates(self.options_path, {"stream_budget": budget})

        st_updates: dict[str, str] = {
            "texture_detail": "full",
            "texture_level_bias": "-1",
            "texture_streaming_quality": "ultra" if (ultra_mode or vram_gb >= 11.5) else "default",
            "texture_upgrades_a_frame": "20" if (ultra_mode or vram_gb >= 11.5) else "10",
            "texture_distance_all": "1.5" if (ultra_mode or vram_gb >= 11.5) else "default",
            "texture_distance_high_mat": "0.5" if (ultra_mode or vram_gb >= 11.5) else "default",
            "deepsurface_quality": "high" if (ultra_mode or vram_gb >= 11.5) else "default",
            "pom_quality": "high" if (ultra_mode or vram_gb >= 11.5) else "default",
            "upscaler_sharpening": "0.4",
            "object_detail_distance": "default",
        }
        if rebalance:
            st_updates.update(
                {
                    "shadow_particle_shadows": "off",
                    "volumetrics_quality": "medium",
                    "reflection_quality": "default",
                    "mirror_quality": "low",
                    "water_reflection_res_x": "512",
                    "water_reflection_res_y": "256",
                    "hair_gpu_memory_budget": "low",
                }
            )

        self._write_kv_updates(self.settings_path, st_updates)

        extra_note = "，并已自动压缩非关键体积雾/反射显存以防 8GB 显卡爆显存" if rebalance else ""
        msg = (
            f"地形与贴图模糊修复已应用（{tier_label}）：\n"
            f"• stream_budget 已设为 {budget} MB（解除默认自动压低流式池导致的材质拒绝加载）\n"
            f"• texture_level_bias = -1、texture_detail = full、texture_streaming_quality = {st_updates['texture_streaming_quality']}\n"
            f"• texture_upgrades_a_frame = {st_updates['texture_upgrades_a_frame']}、地面深层材质与视差 (POM) = high、锐化 = 0.4\n"
            f"• 已重置 object_detail_distance = default 防止远景杂物抢占近处地面预算{extra_note}。\n\n"
            f"如游戏当前正在运行，请重启一次游戏使新的 stream_budget 完全生效。"
        )
        self._log(f"[材质修复] 已应用地形/材质清晰度修复方案：{tier_label}，修改前已自动备份。")
        return True, msg

    def read_nv_profile(self) -> str:
        larp_exe = self.larp_dir / "bin" / "larp.exe"
        if not larp_exe.exists():
            return "未找到 larp.exe"
        try:
            proc = subprocess.run(
                [str(larp_exe), "nv-profile"],
                capture_output=True,
                text=True,
                timeout=6,
                creationflags=CREATE_NO_WINDOW,
                encoding="utf-8",
                errors="replace",
            )
            return (proc.stdout or proc.stderr or "").strip() or "未知"
        except Exception as exc:
            return f"查询失败: {exc}"

    def clear_shader_caches(self, include_larp_pipelines: bool = False) -> tuple[int, int]:
        """Clean Windows DXCache & NVIDIA DX/GL caches (and optionally Larp pipeline blobs)."""
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        targets = [
            local_app / "NVIDIA" / "DXCache",
            local_app / "NVIDIA" / "GLCache",
            local_app / "D3DSCache",
        ]
        if include_larp_pipelines:
            targets.append(self.larp_dir / "cache" / "pipelines")

        deleted_files = 0
        freed_bytes = 0
        for folder in targets:
            if not folder.exists():
                continue
            for item in folder.rglob("*"):
                if item.is_file():
                    try:
                        sz = item.stat().st_size
                        item.unlink()
                        deleted_files += 1
                        freed_bytes += sz
                    except OSError:
                        pass
        freed_mb = int(freed_bytes / (1024 * 1024))
        self._log(f"[缓存清理] 已清理 {deleted_files} 个缓存文件，释放约 {freed_mb} MB 空间。")
        return deleted_files, freed_mb

    def write_game_dir_txt(self, game_dir: str | Path) -> None:
        self.game_dir_txt_path.write_text(str(Path(game_dir)), encoding="utf-8")
        self._log(f"[路径绑定] 已更新 game-dir.txt -> {game_dir}")
