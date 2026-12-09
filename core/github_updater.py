"""
GitHub Releases Auto-Installer, Path Validator & Hot-Updater for Larp Control Center.
Handles:
  - Local LARP folder validation & BUILD.txt version parsing
  - GTA6 root directory validation (game_scarlett_master.exe)
  - GitHub Releases API query (supports custom owner/repo)
  - Streaming ZIP download with real-time progress & speed reporting
  - Fresh FULL deployment & safe in-place UPDATE preserving all user configs/saves/logs
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from core.presets import DEFAULT_GITHUB_REPO, GITHUB_API_TEMPLATE

ProgressFn = Callable[[int, int, float, str], None]  # downloaded, total, speed_mb_s, stage_msg


@dataclass
class ValidationResult:
    valid: bool
    message: str
    detected_version: str = ""
    detected_game_dir: str = ""


@dataclass
class ReleaseAsset:
    name: str
    download_url: str
    size_bytes: int


@dataclass
class ReleaseInfo:
    tag_name: str
    name: str
    prerelease: bool
    published_at: str
    body: str
    full_asset: ReleaseAsset | None = None
    update_asset: ReleaseAsset | None = None
    expected_sha256: dict[str, str] | None = None


def validate_game_dir(path_str: str | Path) -> ValidationResult:
    p = Path(path_str)
    if not p.exists() or not p.is_dir():
        return ValidationResult(False, "所选 GTA6 游戏目录不存在。")
    exe = p / "game_scarlett_master.exe"
    if not exe.exists():
        # Check one level nested (common extracted folder layout)
        for child in p.iterdir():
            if child.is_dir() and (child / "game_scarlett_master.exe").exists():
                return ValidationResult(
                    True,
                    f"已自动定位到内层游戏目录：{child}",
                    detected_game_dir=str(child),
                )
        return ValidationResult(
            False,
            "目录中未找到核心游戏程序 game_scarlett_master.exe，请选择正确的 GTA6 游戏根目录。",
        )
    return ValidationResult(True, "GTA6 游戏目录校验通过。", detected_game_dir=str(p))


def parse_local_larp_version(larp_dir: str | Path) -> str:
    build_txt = Path(larp_dir) / "BUILD.txt"
    if build_txt.exists():
        first_line = build_txt.read_text(encoding="utf-8", errors="replace").splitlines()[0]
        m = re.search(r"v\d+\.\d+\.\d+(?:-[\w.]+)?", first_line, re.IGNORECASE)
        if m:
            return m.group(0)
        return first_line.strip()
    readme_txt = Path(larp_dir) / "README.txt"
    if readme_txt.exists():
        first_line = readme_txt.read_text(encoding="utf-8", errors="replace").splitlines()[0]
        m = re.search(r"v\d+\.\d+\.\d+", first_line, re.IGNORECASE)
        if m:
            return m.group(0)
    return "未知版本"


def validate_larp_dir(path_str: str | Path) -> ValidationResult:
    p = Path(path_str)
    if not p.exists() or not p.is_dir():
        return ValidationResult(False, "所选 LARP 目录不存在。")

    required = [
        p / "bin" / "larp.exe",
        p / "bin" / "launch.ps1",
    ]
    missing = [str(r.relative_to(p)) for r in required if not r.exists()]
    if missing:
        return ValidationResult(
            False,
            f"目录不完整，缺少核心文件：{', '.join(missing)}",
        )

    ver = parse_local_larp_version(p)
    detected_game = ""
    gd_file = p / "game-dir.txt"
    if gd_file.exists():
        raw = gd_file.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        if raw:
            cand = raw[0].strip()
            if validate_game_dir(cand).valid:
                detected_game = cand

    return ValidationResult(
        True,
        f"LARP 启动器校验通过（当前版本：{ver}）",
        detected_version=ver,
        detected_game_dir=detected_game,
    )


def _extract_sha256_map(body: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for m in re.finditer(r"`([^`]+\.(?:zip|exe))`\s*\|\s*`([A-Fa-f0-9]{64})`", body or ""):
        mapping[m.group(1).strip()] = m.group(2).upper()
    return mapping


def _parse_release_item(item: dict) -> ReleaseInfo | None:
    tag = item.get("tag_name", "")
    is_pre = bool(item.get("prerelease", False))
    if item.get("draft", False):
        return None
    # Filter Windows NVIDIA releases (exclude linux / amd specific tags)
    if "-linux" in tag.lower() or "-amd" in tag.lower():
        return None

    full_a: ReleaseAsset | None = None
    upd_a: ReleaseAsset | None = None
    for asset in item.get("assets", []):
        aname = asset.get("name", "")
        low = aname.lower()
        if not low.endswith(".zip") or "linux" in low or "amd" in low:
            continue
        ra = ReleaseAsset(
            name=aname,
            download_url=asset.get("browser_download_url", ""),
            size_bytes=int(asset.get("size", 0)),
        )
        if "update" in low:
            upd_a = ra
        elif "full" in low or full_a is None:
            full_a = ra

    if not (full_a or upd_a):
        return None
    return ReleaseInfo(
        tag_name=tag,
        name=item.get("name", tag),
        prerelease=is_pre,
        published_at=item.get("published_at", ""),
        body=item.get("body", ""),
        full_asset=full_a,
        update_asset=upd_a,
        expected_sha256=_extract_sha256_map(item.get("body", "")),
    )


def fetch_latest_releases(
    repo: str = DEFAULT_GITHUB_REPO,
    include_prerelease: bool = False,
    timeout: int = 18,
) -> list[ReleaseInfo]:
    repo_clean = repo.strip().strip("/")
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_clean):
        raise ValueError("GitHub 仓库格式错误，应为 owner/repo（例如 larpcity/larp）。")

    url = GITHUB_API_TEMPLATE.format(repo=repo_clean) + "?per_page=40"
    headers = {
        "User-Agent": "LarpControlCenter/1.1",
        "Accept": "application/vnd.github+json",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
    except requests.Timeout as exc:
        raise RuntimeError(
            "连接 GitHub Releases API 超时，请检查网络连接或代理/加速设置后重试。"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"请求 GitHub Releases 失败：{exc}") from exc

    all_parsed: list[ReleaseInfo] = []
    for item in resp.json():
        ri = _parse_release_item(item)
        if ri is not None:
            all_parsed.append(ri)

    if include_prerelease:
        return all_parsed

    stable = [r for r in all_parsed if not r.prerelease]
    if not stable:
        # Fallback to /releases/latest in case >40 prereleases pushed stable off page 1
        try:
            latest_url = GITHUB_API_TEMPLATE.format(repo=repo_clean) + "/latest"
            r2 = requests.get(latest_url, headers=headers, timeout=timeout)
            if r2.status_code == 200:
                ri2 = _parse_release_item(r2.json())
                if ri2 is not None:
                    stable.append(ri2)
        except requests.RequestException:
            pass
    return stable


def download_asset(
    asset: ReleaseAsset,
    dest_path: Path,
    progress_cb: ProgressFn | None = None,
    expected_sha256: str | None = None,
    timeout: int = 30,
) -> Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    downloaded = 0
    total = asset.size_bytes
    t0 = time.monotonic()

    try:
        with requests.get(
            asset.download_url,
            headers={"User-Agent": "LarpControlCenter/1.0"},
            stream=True,
            timeout=timeout,
        ) as resp:
            resp.raise_for_status()
            if not total:
                total = int(resp.headers.get("Content-Length", 0))
            with open(dest_path, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=256 * 1024):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    elapsed = max(0.05, time.monotonic() - t0)
                    speed = (downloaded / (1024 * 1024)) / elapsed
                    if progress_cb:
                        progress_cb(downloaded, total, speed, f"正在下载 {asset.name}...")
    except requests.Timeout as exc:
        raise RuntimeError("下载安装包超时，请检查 GitHub 网络连通性或代理状态。") from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"下载失败：{exc}") from exc

    digest = hasher.hexdigest().upper()
    if expected_sha256 and digest != expected_sha256.upper():
        raise RuntimeError(
            f"安装包 SHA-256 校验失败！\n预期：{expected_sha256}\n实际：{digest}"
        )
    return dest_path


def deploy_fresh_install(
    release: ReleaseInfo,
    install_parent_dir: str | Path,
    game_dir: str | Path,
    progress_cb: ProgressFn | None = None,
) -> Path:
    """Download FULL zip from GitHub Releases, extract cleanly, and bind game-dir.txt."""
    asset = release.full_asset
    if not asset:
        raise RuntimeError(f"版本 {release.tag_name} 中未找到 FULL 完整安装包。")

    parent = Path(install_parent_dir)
    parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="lcc_install_"))
    try:
        zip_path = tmp_dir / asset.name
        expected = (release.expected_sha256 or {}).get(asset.name)
        download_asset(asset, zip_path, progress_cb=progress_cb, expected_sha256=expected)

        if progress_cb:
            progress_cb(asset.size_bytes, asset.size_bytes, 0.0, "正在解压 LARP 完整安装包...")

        extract_tmp = tmp_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_tmp)

        # Locate inner folder containing bin/larp.exe
        src_root = extract_tmp
        if (extract_tmp / "Larp" / "bin" / "larp.exe").exists():
            src_root = extract_tmp / "Larp"
        else:
            for cand in extract_tmp.rglob("larp.exe"):
                if cand.parent.name.lower() == "bin":
                    src_root = cand.parent.parent
                    break

        target_dir = parent / f"Larp-{release.tag_name}-NVIDIA"
        shutil.copytree(src_root, target_dir, dirs_exist_ok=True)
        (target_dir / "game-dir.txt").write_text(str(Path(game_dir)), encoding="utf-8")
        return target_dir
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def apply_hot_update(
    release: ReleaseInfo,
    larp_dir: str | Path,
    progress_cb: ProgressFn | None = None,
) -> tuple[bool, str]:
    """Download UPDATE zip (or FULL zip fallback) and hot-update in place while preserving user data."""
    asset = release.update_asset or release.full_asset
    if not asset:
        return False, f"版本 {release.tag_name} 未找到可用的 Windows NVIDIA 更新包。"

    root = Path(larp_dir)
    tmp_dir = Path(tempfile.mkdtemp(prefix="lcc_update_"))
    try:
        zip_path = tmp_dir / asset.name
        expected = (release.expected_sha256 or {}).get(asset.name)
        download_asset(asset, zip_path, progress_cb=progress_cb, expected_sha256=expected)

        if progress_cb:
            progress_cb(asset.size_bytes, asset.size_bytes, 0.0, "正在解压并覆盖更新程序文件...")

        extract_tmp = tmp_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_tmp)

        src_root = extract_tmp
        if (extract_tmp / "Larp" / "bin" / "larp.exe").exists():
            src_root = extract_tmp / "Larp"
        else:
            for cand in extract_tmp.rglob("larp.exe"):
                if cand.parent.name.lower() == "bin":
                    src_root = cand.parent.parent
                    break

        # Never overwrite personal user files or our own control center during update
        protected_rel = {
            "options.ini",
            "controls.ini",
            "game-dir.txt",
            "app_state.json",
            "larpcontrolcenter.exe",
        }
        protected_dirs = {"data", "cache", "logs", "mods", "backup"}

        updated_files = 0
        for item in src_root.rglob("*"):
            rel = item.relative_to(src_root)
            if rel.parts[0].lower() in protected_dirs:
                continue
            if str(rel).lower() in protected_rel:
                continue
            dst = root / rel
            if item.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                if dst.exists():
                    try:
                        os.chmod(dst, stat.S_IWRITE | stat.S_IREAD)
                    except OSError:
                        pass
                try:
                    shutil.copy2(item, dst)
                    updated_files += 1
                except PermissionError as exc:
                    return (
                        False,
                        f"文件被占用无法覆盖：{dst}\n请先彻底关闭 larp.exe 或杀毒软件拦截后重试（{exc}）。",
                    )

        new_ver = parse_local_larp_version(root)
        return (
            True,
            f"已成功热更新至 {release.tag_name}（本地识别版本：{new_ver}，共更新 {updated_files} 个程序文件），并完整保留了存档、Mods、日志与个人配置。",
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
