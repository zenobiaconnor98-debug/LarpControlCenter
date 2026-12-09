r"""
Trainer Manager for Larp Control Center.
Supports one-click installation, backup, and switching between:
  - Menyoo DX12 (joeplenty/menyoo-dx12, installed cleanly in mods\MenyooDX12.dll mode)
  - WorldSmith (mods\worldsmith.dll)
Automatically configures non-conflicting F8 hotkey and Simplified Chinese (zh-CN) for Menyoo,
and preserves user saves/configs/outfits on every switch.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import requests

from core.presets import get_bundled_asset

MENYOO_REPO = "joeplenty/menyoo-dx12"
MENYOO_API_LATEST = f"https://api.github.com/repos/{MENYOO_REPO}/releases/latest"

ProgressFn = Callable[[int, int, float, str], None]

VK_TO_NAME = {
    "119": "F8",
    "115": "F4",
    "45": "Insert",
    "118": "F7",
    "116": "F5",
    "120": "F9",
    "F8": "F8",
    "F4": "F4",
    "INSERT": "Insert",
    "F7": "F7",
}

NAME_TO_VK = {
    "F8": "119",
    "F4": "115",
    "Insert": "45",
    "F7": "118",
}


@dataclass
class TrainerStatus:
    has_menyoo: bool = False
    has_worldsmith: bool = False
    menyoo_open_key: str = "F8"
    menyoo_lang: str = "zh-CN"
    has_menyoo_backup: bool = False
    has_worldsmith_backup: bool = False
    latest_menyoo_backup: Path | None = None
    latest_worldsmith_backup: Path | None = None

    @property
    def summary_badge(self) -> tuple[str, str]:
        if self.has_menyoo and self.has_worldsmith:
            return f"双修改器共存（Menyoo {self.menyoo_open_key} + WorldSmith）", "blue"
        if self.has_menyoo:
            lang_cn = "简体中文" if "zh" in self.menyoo_lang.lower() else self.menyoo_lang
            return f"Menyoo DX12 已装（{self.menyoo_open_key} · {lang_cn}）", "green"
        if self.has_worldsmith:
            return "WorldSmith 修改器已装（F8）", "blue"
        return "未安装修改器", "gray"


def _clear_zone_identifier(path: Path) -> None:
    """Remove Windows Mark-of-the-Web ADS so DLL injection is never silently blocked."""
    try:
        ads = str(path) + ":Zone.Identifier"
        if os.path.exists(ads):
            os.remove(ads)
    except OSError:
        pass


def _find_latest_backup(backup_root: Path, prefixes: tuple[str, ...]) -> Path | None:
    if not backup_root.exists():
        return None
    cands = [
        p
        for p in backup_root.iterdir()
        if p.is_dir() and any(p.name.lower().startswith(pf) for pf in prefixes)
    ]
    if not cands:
        return None
    return sorted(cands, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def inspect_trainer_status(larp_dir: str | Path) -> TrainerStatus:
    root = Path(larp_dir)
    mods = root / "mods"
    backups = root / "backup"
    st = TrainerStatus()

    st.has_menyoo = (mods / "MenyooDX12.dll").exists() or (root / "bin" / "dxgi.dll").exists()
    st.has_worldsmith = (mods / "worldsmith.dll").exists()

    cfg_path = mods / "menyooStuff" / "menyooConfig.ini"
    if not cfg_path.exists():
        cfg_path = root / "bin" / "menyooStuff" / "menyooConfig.ini"
    if cfg_path.exists():
        txt = cfg_path.read_text(encoding="utf-8", errors="replace")
        m_key = re.search(r"(?m)^\s*open_key\s*=\s*([^\r\n;#]+)", txt)
        if m_key:
            raw_k = m_key.group(1).strip().upper()
            st.menyoo_open_key = VK_TO_NAME.get(raw_k, raw_k)
        m_lang = re.search(r"(?m)^\s*language\s*=\s*([^\r\n;#]+)", txt)
        if m_lang:
            st.menyoo_lang = m_lang.group(1).strip()

    ws_bak = _find_latest_backup(backups, ("worldsmith-before-menyoo", "worldsmith-backup"))
    if ws_bak and (ws_bak / "worldsmith.dll").exists():
        st.has_worldsmith_backup = True
        st.latest_worldsmith_backup = ws_bak

    mn_bak = _find_latest_backup(backups, ("menyoo-backup",))
    if mn_bak and (mn_bak / "MenyooDX12.dll").exists():
        st.has_menyoo_backup = True
        st.latest_menyoo_backup = mn_bak

    return st


def configure_menyoo_ini(
    larp_dir: str | Path,
    open_key_name: str = "F8",
    language: str = "zh-CN",
) -> tuple[bool, str]:
    root = Path(larp_dir)
    cfg_path = root / "mods" / "menyooStuff" / "menyooConfig.ini"
    if not cfg_path.exists():
        cfg_path = root / "bin" / "menyooStuff" / "menyooConfig.ini"
    if not cfg_path.exists():
        return False, "未找到 menyooConfig.ini，请先安装 Menyoo DX12 修改器。"

    vk = NAME_TO_VK.get(open_key_name, open_key_name)
    txt = cfg_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"(?m)^\s*open_key\s*=", txt):
        txt = re.sub(r"(?m)^\s*open_key\s*=.*$", f"open_key = {vk}", txt)
    else:
        txt = txt.replace("[settings]", f"[settings]\nopen_key = {vk}", 1)

    if re.search(r"(?m)^\[ui\]", txt):
        if re.search(r"(?m)^\s*language\s*=", txt):
            txt = re.sub(r"(?m)^\s*language\s*=.*$", f"language = {language}", txt)
        else:
            txt = re.sub(r"(?m)^(\[ui\]\s*)$", rf"\1\nlanguage = {language}", txt)
    else:
        txt = txt.rstrip() + f"\n\n[ui]\nlanguage = {language}\n"

    cfg_path.write_text(txt, encoding="utf-8")
    return True, f"已更新 Menyoo 配置：呼出热键 = {open_key_name} (VK {vk})，语言 = {language}。"


def _backup_worldsmith(root: Path) -> Path | None:
    mods = root / "mods"
    ws_dll = mods / "worldsmith.dll"
    ws_dir = mods / "worldsmith"
    if not ws_dll.exists() and not ws_dir.exists():
        return None
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = root / "backup" / f"worldsmith-backup-{ts}"
    dest.mkdir(parents=True, exist_ok=True)
    if ws_dll.exists():
        shutil.move(str(ws_dll), str(dest / "worldsmith.dll"))
    if ws_dir.exists():
        shutil.move(str(ws_dir), str(dest / "worldsmith"))
    return dest


def _backup_menyoo(root: Path) -> Path | None:
    mods = root / "mods"
    mn_dll = mods / "MenyooDX12.dll"
    mn_dir = mods / "menyooStuff"
    if not mn_dll.exists() and not mn_dir.exists():
        return None
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = root / "backup" / f"menyoo-backup-{ts}"
    dest.mkdir(parents=True, exist_ok=True)
    if mn_dll.exists():
        shutil.move(str(mn_dll), str(dest / "MenyooDX12.dll"))
    if mn_dir.exists():
        shutil.move(str(mn_dir), str(dest / "menyooStuff"))
    return dest


def install_menyoo_from_zip(
    larp_dir: str | Path,
    zip_path: str | Path,
    open_key_name: str = "F8",
    language: str = "zh-CN",
    keep_worldsmith: bool = False,
    progress_cb: ProgressFn | None = None,
) -> tuple[bool, str]:
    root = Path(larp_dir)
    mods = root / "mods"
    mods.mkdir(parents=True, exist_ok=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix="lcc_menyoo_"))
    try:
        if progress_cb:
            progress_cb(0, 0, 0.0, "正在解压 Menyoo DX12 安装包...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tmp_dir)

        dxgi_cand = None
        for p in tmp_dir.rglob("dxgi.dll"):
            dxgi_cand = p
            break
        if dxgi_cand is None:
            for p in tmp_dir.rglob("MenyooDX12.dll"):
                dxgi_cand = p
                break
        if dxgi_cand is None:
            return False, "所选 ZIP 压缩包中未找到 dxgi.dll / MenyooDX12.dll，请确认是 Menyoo DX12 官方发行版。"

        stuff_cand = dxgi_cand.parent / "menyooStuff"
        if not stuff_cand.exists():
            for p in tmp_dir.rglob("menyooStuff"):
                if p.is_dir():
                    stuff_cand = p
                    break

        if not keep_worldsmith:
            _backup_worldsmith(root)

        if progress_cb:
            progress_cb(0, 0, 0.0, "正在部署 MenyooDX12.dll 与 menyooStuff 资源...")

        dst_dll = mods / "MenyooDX12.dll"
        shutil.copy2(dxgi_cand, dst_dll)
        _clear_zone_identifier(dst_dll)

        if stuff_cand.exists():
            dst_stuff = mods / "menyooStuff"
            # Preserve user's saved Outfits/Vehicles/Spooner if upgrading existing Menyoo
            shutil.copytree(stuff_cand, dst_stuff, dirs_exist_ok=True)
            for f in dst_stuff.rglob("*"):
                if f.is_file():
                    _clear_zone_identifier(f)

        configure_menyoo_ini(root, open_key_name=open_key_name, language=language)
        return (
            True,
            f"Menyoo DX12 已安装到 mods\\MenyooDX12.dll！\n"
            f"• 呼出热键：{open_key_name}（避开 Larp F7/F9/F10 冲突）\n"
            f"• 界面语言：{language}（简体中文）\n"
            f"• 跳过检查点位置：F8 → 其他选项 → 任务启动器 → 跳过当前任务阶段/检查点",
        )
    except PermissionError as exc:
        return False, f"文件被占用无法写入，请先关闭游戏后重试：{exc}"
    except Exception as exc:
        return False, f"安装 Menyoo 失败：{exc}"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def download_and_install_menyoo(
    larp_dir: str | Path,
    open_key_name: str = "F8",
    language: str = "zh-CN",
    keep_worldsmith: bool = False,
    progress_cb: ProgressFn | None = None,
    timeout: int = 25,
) -> tuple[bool, str]:
    headers = {"User-Agent": "LarpControlCenter/1.2", "Accept": "application/vnd.github+json"}
    if progress_cb:
        progress_cb(0, 0, 0.0, "正在查询 GitHub 最新版 Menyoo DX12...")
    try:
        resp = requests.get(MENYOO_API_LATEST, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        return False, f"连接 GitHub 获取 Menyoo DX12 失败：{exc}\n如网络受限，可手动下载 ZIP 后点【本地导入】。"

    tag = data.get("tag_name", "latest")
    asset = None
    for a in data.get("assets", []):
        name = a.get("name", "")
        if name.lower().endswith(".zip") and "windows" in name.lower():
            asset = a
            break
    if not asset:
        return False, f"Menyoo {tag} 发行版中未找到 Windows ZIP 安装包。"

    dl_url = asset["browser_download_url"]
    total = int(asset.get("size", 0))
    tmp_dir = Path(tempfile.mkdtemp(prefix="lcc_menyoo_dl_"))
    try:
        zip_path = tmp_dir / asset["name"]
        downloaded = 0
        t0 = time.monotonic()
        with requests.get(dl_url, headers=headers, stream=True, timeout=35) as r:
            r.raise_for_status()
            if not total:
                total = int(r.headers.get("Content-Length", 0))
            with open(zip_path, "wb") as fh:
                for chunk in r.iter_content(chunk_size=256 * 1024):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    downloaded += len(chunk)
                    speed = (downloaded / 1048576) / max(0.05, time.monotonic() - t0)
                    if progress_cb:
                        progress_cb(downloaded, total, speed, f"正在下载 Menyoo {tag}...")
        ok, msg = install_menyoo_from_zip(
            larp_dir,
            zip_path,
            open_key_name=open_key_name,
            language=language,
            keep_worldsmith=keep_worldsmith,
            progress_cb=progress_cb,
        )
        if ok:
            msg = f"[{tag}] " + msg
        return ok, msg
    except Exception as exc:
        return False, f"下载 Menyoo 失败：{exc}"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def switch_to_worldsmith(larp_dir: str | Path) -> tuple[bool, str]:
    root = Path(larp_dir)
    st = inspect_trainer_status(root)
    if not st.has_worldsmith_backup or not st.latest_worldsmith_backup:
        return False, "未在 backup 目录找到旧版 WorldSmith 备份文件，无法自动切回。"
    try:
        _backup_menyoo(root)
        mods = root / "mods"
        mods.mkdir(parents=True, exist_ok=True)
        src = st.latest_worldsmith_backup
        if (src / "worldsmith.dll").exists():
            shutil.copy2(src / "worldsmith.dll", mods / "worldsmith.dll")
        if (src / "worldsmith").exists():
            shutil.copytree(src / "worldsmith", mods / "worldsmith", dirs_exist_ok=True)
        return True, f"已安全备份 Menyoo，并从 {src.name} 恢复 WorldSmith 修改器（进游戏按 F8 呼出）。"
    except PermissionError as exc:
        return False, f"文件被占用，请先关闭游戏再切换修改器：{exc}"


def switch_to_menyoo_from_backup(
    larp_dir: str | Path,
    open_key_name: str = "F8",
    language: str = "zh-CN",
) -> tuple[bool, str]:
    root = Path(larp_dir)
    st = inspect_trainer_status(root)
    if not st.has_menyoo_backup or not st.latest_menyoo_backup:
        return False, "本地无 Menyoo 备份，请点击【一键下载/换装 Menyoo DX12】。"
    try:
        _backup_worldsmith(root)
        mods = root / "mods"
        mods.mkdir(parents=True, exist_ok=True)
        src = st.latest_menyoo_backup
        shutil.copy2(src / "MenyooDX12.dll", mods / "MenyooDX12.dll")
        if (src / "menyooStuff").exists():
            shutil.copytree(src / "menyooStuff", mods / "menyooStuff", dirs_exist_ok=True)
        configure_menyoo_ini(root, open_key_name=open_key_name, language=language)
        return True, f"已从本地备份 {src.name} 秒切回 Menyoo DX12（热键 {open_key_name} · {language}）。"
    except PermissionError as exc:
        return False, f"文件被占用，请先关闭游戏再切换修改器：{exc}"


def has_bundled_menyoo() -> bool:
    return get_bundled_asset("trainer_menyoo.zip") is not None


def has_bundled_worldsmith() -> bool:
    return get_bundled_asset("trainer_worldsmith.zip") is not None


def install_bundled_menyoo(
    larp_dir: str | Path,
    open_key_name: str = "F8",
    language: str = "zh-CN",
    keep_worldsmith: bool = False,
) -> tuple[bool, str]:
    """Instant 1-click offline installation of built-in Menyoo DX12 v3.3.8."""
    pack = get_bundled_asset("trainer_menyoo.zip")
    if not pack:
        return False, "当前启动器未内置 Menyoo 离线包，请使用在线下载或本地导入。"
    ok, msg = install_menyoo_from_zip(
        larp_dir,
        pack,
        open_key_name=open_key_name,
        language=language,
        keep_worldsmith=keep_worldsmith,
    )
    if ok:
        msg = "[内置离线包 v3.3.8 · 免下载] " + msg
    return ok, msg


def install_bundled_worldsmith(larp_dir: str | Path) -> tuple[bool, str]:
    """Instant 1-click offline installation/switch to built-in WorldSmith trainer."""
    root = Path(larp_dir)
    # Prefer user's own backed-up WorldSmith first if present (keeps personal settings!)
    st = inspect_trainer_status(root)
    if st.has_worldsmith_backup and st.latest_worldsmith_backup:
        return switch_to_worldsmith(root)

    pack = get_bundled_asset("trainer_worldsmith.zip")
    if not pack:
        return False, "未找到 WorldSmith 备份或内置离线包。"
    try:
        _backup_menyoo(root)
        mods = root / "mods"
        mods.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(pack, "r") as zf:
            zf.extractall(mods)
        for f in (mods / "worldsmith.dll", mods / "worldsmith" / "settings.txt"):
            if f.exists():
                _clear_zone_identifier(f)
        return True, "[内置离线包 · 免下载] 已安全备份 Menyoo，并一键换装 WorldSmith 中文修改器（进游戏按 F8 呼出）。"
    except PermissionError as exc:
        return False, f"文件被占用无法写入，请先关闭游戏后重试：{exc}"
    except Exception as exc:
        return False, f"部署内置 WorldSmith 失败：{exc}"


def disable_all_trainers(larp_dir: str | Path) -> tuple[bool, str]:
    root = Path(larp_dir)
    try:
        b1 = _backup_menyoo(root)
        b2 = _backup_worldsmith(root)
        if not b1 and not b2:
            return True, "当前 mods 目录中没有已启用的修改器。"
        return True, "已停用所有修改器并安全备份到 backup 目录（未删除您的存档与配置），随时可一键恢复。"
    except PermissionError as exc:
        return False, f"文件被占用，请先关闭游戏后再停用修改器：{exc}"
