# Larp Control Center

现代化暗黑风 **Larp 启动器** 桌面端硬件监控、日志诊断与画质调优控制中心（基于 Python + PySide6 构建）。

> **Author: lfeit | 仅供技术学习与研究交流，请支持正版游戏**  
> 本工具仅用于本地运行环境检测、配置文件可视化管理、日志性能瓶颈分析与图形参数调优的技术学习与研究交流，不包含也不提供任何游戏本体文件。

---

## 📦 新手直接下载（无需安装 Python / 无需配置环境）

不会用代码的用户请直接前往发行版页面下载单文件启动程序：

1. 打开 **[Releases 最新发行版页面](https://github.com/zenobiaconnor98-debug/LarpControlCenter/releases/latest)**；
2. 下载 **`LarpControlCenter.exe`**（`v1.3.0` 单文件全内置离线版，已内置全套 DLSS + RTX 20/30 补帧 DLL 与 Menyoo DX12 / WorldSmith 修改器，无需再单独下载）；
3. **直接双击 `LarpControlCenter.exe`** 即可打开图形界面（推荐放入你的 LARP 目录中，首次打开会自动识别路径；若放在其他位置，按向导选择一次目录或一键从 GitHub 自动下载部署即可）。

### 🆕 v1.3.0 离线全内置版更新说明
- **全套 DLSS + RTX 20/30 补帧组件全部内置进启动器（彻底解决别人开 DLSS 没效果）**：内置 `MFGUnlocker.dll` + 6 个 `Streamline (sl.*.dll)` + `nvngx_dlssg.dll` + `nvngx_dlss.dll` + `RTX40MFG-UI.ini`，点击【强制开启 DLSS 补帧】或【强制开启 DLSS 超分】自动离线释放到 Larp 目录，**同时保留游戏内 F10 实时可调**。
- **内置双修改器免下载一键换装**：直接内置 **Menyoo DX12 v3.3.8**（含简体中文 + 813 张载具/武器预览卡 + `F8` 防冲突热键）与 **WorldSmith**，点一下秒装/秒切，无需翻墙下载。
- **优化 8GB 显卡防爆显存参数**：将 8GB 显卡材质修复与快捷预算黄金值调至 `2300 MB`（配合 `texture_level_bias = -1` 锐化地面且高速开车不掉个位数帧）。

### 历史更新：v1.2.0
- **彻底修复「强制开启 DLSS 补帧 / 超分没效果」问题**：改为双通道同时写入 `settings.ini`（自动补全 `[picture]` 分区头）与 `bin/launch.ps1` 最高优先级环境变量，支持 **RTX 20/30（Streamline + MFGUnlocker）与 RTX 40/50（原生 DLSS 补帧）**，实测校验 DLL 与 HAGS 状态并新增 **一键导入补帧/DLSS 组件**。
- **修复「GitHub 一键热更新 Larp」不起效问题**：进入页面自动查版本、扩大分页拉取至 40 条并新增 **目标版本下拉框**（支持自由升降级稳定版或预发布版），按钮随时可点，更新时严格保留存档、Mods 与个人配置。
- **新增「🎨 地形与材质模糊一键修复」**：专治 8GB 显卡默认流式池压得太低导致的地面贴图发糊（负值 Mip 锐化 `texture_level_bias = -1` + 全精度流式 + 8GB 防爆平衡）。
- **首页新增「💾 显存流式预算 `stream_budget` 可视化滑块与作用说明」**：含 `1800 ~ 6200 MB` 滑块、5 档显存快捷按钮与通俗防爆指南。
- **工具箱新增「🎮 游戏修改器一键换装（Menyoo DX12 / WorldSmith）」**：支持一键从 GitHub 下载换装最新版 Menyoo DX12（`mods\MenyooDX12.dll` 兼容模式，预配简体中文 + `F8` 热键），自动备份旧修改器支持本地秒切。

---

## 核心功能

1. **首次启动初始化引导向导**
   - **情况 A（常规绑定）**：选择本地 LARP 启动器目录，自动校验 `bin/larp.exe` 与 `launch.ps1`，自动读取 `game-dir.txt` 关联游戏目录。
   - **情况 B（全新自动安装）**：选择游戏根目录后直连 GitHub Releases API 下载最新官方安装包（实时进度条 + 下载速率 + SHA-256 校验）并自动解压部署。
2. **硬件与底层环境自动监控（首页概览）**
   - 实时读取 CPU、NVIDIA 显卡型号/驱动/温度、物理显存占用与剩余空间、HAGS 状态、系统盘 GPT/MBR 分区格式。
   - 自动解析 `nvidia-smi` `BAR1 Memory Usage` 判定 **Resizable BAR (ReBAR)** 是否生效。
   - 自动扫描并一键清理后台虚拟显示驱动及高显存占用进程（MuMu 模拟器、向日葵 Oray、GameViewer 等）。
3. **6 档独立画质预设（分段式一键切换）**
   - `低 (Low)` / `中 (Medium)` / `Xbox Series S 预设` / `Xbox Series X 原生画质` / `高 (High)` / `超高 (Ultra)`。
4. **基于真实游玩日志的一键智能优化（门禁 + 双模式切换）**
   - **Log Gatekeeper**：校验 `logs/play.log` 是否具备 ≥3 分钟真实 3D 场景游玩记录与显存峰值采样，防止盲目调参。
   - 自动识别显存溢出、贴图流式拒绝（清晰/模糊反复横跳）与 GPU/CPU 瓶颈，生成专属推荐配置。
   - 支持 **模式 A（日志智能推荐设置）** 与 **模式 B（自定义 6 档画质预设）** 自由切换。
5. **RTX 30 系显卡专属：强制开启 DLSS 补帧 & DLSS 超分快捷控制**
   - 自动识别 RTX 30 系显卡及 Streamline / MFGUnlocker 组件完整性。
   - 强制开启 DLSS 补帧前弹出 **4 项安全风险确认弹窗**（HAGS 实时检测、500MB~1GB 额外显存风险、低基础帧率延迟/伪影、驱动与版本兼容性）。
6. **BIOS 性能解锁交互向导**
   - 内置 **精粤 (JGINYUE)、华硕、微星、技嘉、铭瑄** 主板关闭 CSM、开启 Above 4G Decoding 与 Re-Size BAR 的分步菜单路径 + C 盘 GPT 分区安全检测 + 一键复检。
7. **游戏内 F10 与键鼠参数可视化同步 + 实用工具箱**
   - 可视化读写 `options.ini`、`settings.ini`、`controls.ini`、`launch.ps1` 与 `worldsmith/settings.txt`（支持一键修复 W/S 开车、左键空手挥拳、彻底锁定关闭第一人称冲突）。
   - 所有写入操作前自动创建时间戳备份，支持一键还原最近备份或恢复出厂默认。
   - 内置 GitHub Releases 一键热更新（支持自定义 `owner/repo`）、着色器缓存清理、`nv-profile` 查询与游戏游玩满 3 分钟桌面提醒。

---

## 目录结构

```text
LarpControlCenter/
├── main.py                  # 主入口与首次引导门禁
├── run.bat                  # 源码模式快速启动脚本
├── requirements.txt         # Python 依赖
├── assets/
│   ├── app.ico              # 多尺寸应用图标
│   └── app.png              # 应用图标预览
├── core/
│   ├── presets.py           # 6 档画质预设模板、F10 字段字典与主板 BIOS 指南
│   ├── app_state.py         # 本地持久化状态管理（兼容源码与 EXE）
│   ├── hardware_monitor.py  # nvidia-smi / BAR1 / HAGS / GPT / 后台显存进程监控
│   ├── log_analyzer.py      # 游玩日志门禁校验、显存与瓶颈诊断及推荐方案生成
│   ├── config_manager.py    # 配置文件安全读写、自动备份、地形修复与 DLSS 强制控制
│   ├── github_updater.py    # GitHub Releases 版本检查、多版本选择、校验与热更新引擎
│   └── trainer_manager.py   # Menyoo DX12 / WorldSmith 修改器一键下载、备份与秒切引擎
└── ui/
    ├── theme.py             # 现代暗黑风 QSS + Qt6 Fusion 暗黑调色板 + DWM 深色标题栏
    ├── widgets.py           # StatusBadge / MetricCard / SegmentedControl / ToggleSwitch / 日志终端
    ├── wizard_dialog.py     # 首次启动路径绑定与 GitHub 自动安装向导
    ├── dialogs.py           # RTX 30系补帧风险弹窗 / BIOS ReBAR 向导 / 免责声明弹窗
    └── main_window.py       # 主工作台（5 大页面 + 可折叠终端 + 游玩计时提醒）
```

---

## 本地运行与打包独立 EXE

### 1. 源码运行
```bash
pip install -r requirements.txt
python main.py
```

### 2. 打包单文件独立启动程序（Windows）
```bash
pip install pyinstaller
pyinstaller --noconfirm LarpControlCenter.spec
```
构建完成后可在 `dist/LarpControlCenter.exe` 获取单文件绿色可执行程序，直接放入 LARP 目录即可自动识别并双击启动。
