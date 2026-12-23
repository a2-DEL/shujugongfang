# 数据工坊 · Mac 验收（GitHub Actions）

> **给用 Mac 的人发安装包**：下载 Release `mac-installer-v1` 里的 **`shujugongfang_Mac_installer.zip`**（约 95 KB，解压得到「数据工坊安装器.app」）发给对方即可——对方双击「数据工坊安装器.app」后按弹窗点几下，安装器会自动识别芯片（Apple 芯片 / Intel）、自动装对应版本并打开。安装器源码在 `mac_installer/`，构建与真机自测见 `.github/workflows/mac_installer.yml`。

本仓库只放验收用的 workflow（不含源码）；每次运行都会在 **两台 GitHub 托管的真 Mac** 上自动验收「数据工坊 v1.1.0」：

| Job | 机器 | 内容 |
|---|---|---|
| macOS arm64 · Apple 芯片 | `macos-15`（M1，7GB） | 源码自检 → 141 项功能矩阵 → 21 项界面全路径 → PyInstaller 打包 `.app` |
| macOS x86_64 · Intel | `macos-15-intel`（4 核，14GB） | 同上 |

**怎么触发**：推送 `main` 自动触发；或到 Actions 页面点「Run workflow」（可勾 `full` 追加 23 项健壮性测试）。

**产物在哪**：每次运行结束到 Releases 页面看 `Mac 验收 #<编号>`：

- `shujugongfang_v1.1.0_macos_arm64.zip` / `..._x86_64.zip`：测试全过才会生成，可直接外发的 Mac 包
- `mac_accept_materials_arm64.zip` / `..._x86_64.zip`：日志与验收结论（`verdict_*.txt`）
- `mac_check_console_*.log`：完整控制台输出
- `rc_*.txt`：0 = 通过，其它 = 未通过

流程：下载源码验收包（sha256 校验）→ 安装 python.org 官方 Python 3.13.17 `.pkg`（自带 Tk 8.6）→ `pip install --user -r requirements.txt` → `PYTHON=... bash build/mac_check.sh`。任何一项测试不过，脚本不会进入打包步骤。
