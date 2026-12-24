<div align="center">
  <img src="assets/app.png" width="92" alt="数据工坊 Logo" />

<h1>数据工坊</h1>

<p><b>本地化 · 零代码 · 全链路的数据分析桌面工作站</b></p>

<p>从 Excel / CSV / Word / PDF 读入数据，完成体检、清洗、整理、统计、图表、地理编码、GIS 空间分析、产业经济分析，<br/>
最后一键导出 Word 报告与三栏数据大屏 —— 全程在本地完成，数据不出电脑。</p>

<p>
  <a href="https://github.com/a2-DEL/shujugongfang/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/version-v1.1.0-1f6feb" alt="Version"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-2ea44f" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/tests-141%20matrix%20%C2%B7%2021%20UI%20%C2%B7%2023%20robust-brightgreen" alt="Tests">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License"></a>
</p>

<p>
  <a href="#-功能特性">功能特性</a> ·
  <a href="#-界面预览">界面预览</a> ·
  <a href="#-下载与安装">下载安装</a> ·
  <a href="#-从源码运行">快速开始</a> ·
  <a href="#-构建与打包">构建打包</a> ·
  <a href="#-测试与质量">测试与质量</a> ·
  <a href="docs/">文档</a>
</p>
</div>

---

## 🎯 这是什么

**数据工坊**是一套面向**区域经济研究、产业分析、政策研究与 GIS 应用**场景的桌面分析软件。日常分析往往要在 Excel、GIS 软件、统计软件、图表工具和 Word 之间来回倒数据；数据工坊把它们收敛到一个窗口、一条流程里：

> **读入 → 体检 → 清洗 → 整理 → 统计 → 图表 → 地理编码 → 空间分析 → 产业分析 → 报告 / 大屏**

- **本地优先、离线可用**：自带离线行政区划与地理编码索引，不连网、不上传、不限次数。
- **三端同一套源码**：Windows / macOS / Linux 共用一套 Python 代码，平台差异全部收敛在 `src/core/sysenv.py`。
- **过程可追溯**：清洗每一步都可撤回；统计分析、图表、空间结果可以一键加入 Word 报告。
- **零代码上手**：所有能力都在界面里点出来，适合非技术背景的研究人员、学生与咨询顾问。

## ✨ 功能特性

### 十个功能中心

| # | 功能中心 | 做什么 | 关键能力 |
|---|---|---|---|
| 01 | **数据导入** | 选择文件，读进来 | Excel（`.xlsx/.xlsm/.xls`）、CSV / TXT、Word 表格（`.docx/.doc`）、PDF 表格；多工作表切换、预览确认 |
| 02 | **数据体检** | 找出问题，不改数据 | 缺失值、重复行、异常值、全半角 / 换行等格式问题一键扫描，逐项给出可执行建议 |
| 03 | **数据清洗** | 逐条确认后处理 | 删除空行、全角转半角、替换换行符、去重、空值填充等；支持手动清洗列、**每一步可撤回** |
| 04 | **整理转换** | 筛选、排序、拆分、合并 | 字段筛选、多列排序、列拆分 / 合并、类型转换、计算列、分组汇总 |
| 05 | **统计分析** | 描述统计与相关分析 | 频数分布、描述统计、分组统计、交叉表、相关矩阵、排序 TopN；自动识别字段类型并推荐分析 |
| 06 | **图表可视化** | 十种图表 | 柱状图、条形图、饼图、环形图、折线图、帕累托图、直方图、散点图、堆叠柱状图、热力图；支持保存为 PNG 或加入报告 |
| 07 | **地理编码** | 地址转经纬度，离线 | 省 / 地市 / 区县三级离线地址库（3,713 个要素）；正向地址匹配（带置信度与别名表）、逆向地址回填、坐标系互转（WGS84 ↔ GCJ-02 ↔ BD-09 ↔ CGCS2000） |
| 08 | **GIS 空间分析** | 聚类、叠加、距离、空间统计 | 空间聚类（K-Means / DBSCAN）、空间自相关（Moran's I、LISA、Gi\*、Geary's C）、距离测算（最近邻 / 距离矩阵 / 平均最近邻）、缓冲区、空间叠加、专题制图（分级设色 / 热力 / 聚类 / 符号） |
| 09 | **产业经济分析** | 区位熵、集中度、集聚度 | 区位熵 LQ、集中度 HHI / CRn、空间基尼系数、EG 集聚指数、Shift-Share 偏离份额、投入产出关联、OLS 回归与空间诊断 |
| 10 | **报告与大屏** | 导出 Word 与数据大屏 | 八段式 Word 报告（含自动摘要、表格、图表）；三栏式交互数据大屏（ECharts 全内联，不依赖 CDN，可离线打开） |

### 技术亮点

- **全链路离线地理编码**：内置 3,713 个行政区划要素的中心坐标与别名表，采用层级下钻 + 最长匹配策略；输出坐标默认统一为 WGS84。
- **真正的空间统计内核**：基于 `geopandas`、`libpysal`、`esda`、`shapely`、`pyproj` 构建，Moran's I / LISA / Gi\* / Geary's C / DBSCAN 全部真实计算，非简化近似。
- **可交互数据大屏**：三栏联动（产业环 → 筛选、区域排名、选中联动、地图框选过滤），单文件 HTML，拷贝即用。
- **可复现的打包**：PyInstaller 一份 spec 三端通用；Windows 安装包、macOS `.app`、Linux 应用目录均由同一份源码构建。
- **Mac 安装助手**：自动识别 Apple 芯片 / Intel 芯片，匹配对应安装包并做 SHA-256 校验，图形化弹窗一步步引导安装（源码见 [`mac_installer/`](mac_installer/)）。

## 🖼 界面预览

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/ui_00_welcome.png" alt="数据导入"><br/><sub><b>主界面</b> · 数据导入与功能中心导航</sub></td>
    <td width="50%"><img src="docs/screenshots/ui_01_clean.png" alt="数据清洗"><br/><sub><b>数据清洗</b> · 推荐方案逐条确认，每一步可撤回</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/ui_02_geocode.png" alt="离线地理编码"><br/><sub><b>地理编码</b> · 离线地址匹配，带命中 / 部分命中 / 未命中统计</sub></td>
    <td><img src="docs/screenshots/ui_03_gis_map.png" alt="GIS 专题制图"><br/><sub><b>GIS 空间分析</b> · 空间聚类、空间统计与专题制图</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/ui_04_industry.png" alt="产业经济分析"><br/><sub><b>产业经济分析</b> · 区位熵、集中度、空间基尼、回归诊断</sub></td>
    <td><img src="docs/screenshots/ui_05_report.png" alt="报告与大屏"><br/><sub><b>报告与大屏</b> · 一键生成 Word 报告与数据大屏</sub></td>
  </tr>
</table>

<details>
<summary><b>Windows / Linux 运行效果与 macOS 安装助手分步截图</b></summary>
<br/>
<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/ui_06_linux.png" alt="Linux 运行效果"><br/><sub>Linux（Ubuntu 22.04）运行效果</sub></td>
    <td width="50%"><img src="docs/screenshots/installer_01_detect.png" alt="Mac 安装助手：检测芯片"><br/><sub>macOS 安装助手 · 自动识别芯片与系统版本</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/installer_02_download.png" alt="下载进度"><br/><sub>macOS 安装助手 · 下载进度实时刷新</sub></td>
    <td><img src="docs/screenshots/installer_04_done.png" alt="安装完成"><br/><sub>macOS 安装助手 · 安装完成并自动打开</sub></td>
  </tr>
</table>
<p>更多安装助手截图见 <a href="docs/screenshots/">docs/screenshots/</a>。</p>
</details>

## ⬇️ 下载与安装

> 当前版本：**v1.1.0** · 发布页：[Releases · v1.1.0](https://github.com/a2-DEL/shujugongfang/releases/tag/v1.1.0)

### Windows（10 / 11，64 位）

1. 下载 [`shujugongfang_v1.1.0_windows_x64_setup.exe`](https://github.com/a2-DEL/shujugongfang/releases/download/v1.1.0/shujugongfang_v1.1.0_windows_x64_setup.exe)（约 124 MB）；
2. 双击安装（默认装到当前用户目录，无需管理员权限），完成后从开始菜单启动「数据工坊」。

### macOS（11 Big Sur 及以上）

**方式一：安装助手（推荐，自动识别芯片）**

1. 下载 [`sjgf_mac_installer.zip`](https://github.com/a2-DEL/shujugongfang/releases/download/v1.1.0/sjgf_mac_installer.zip)（约 96 KB），解压得到「数据工坊安装器.app」；
2. 双击打开（首次被系统拦截时：右键 → 打开，或到「系统设置 → 隐私与安全性 → 仍要打开」）；
3. 弹窗会显示识别到的芯片与系统，点「开始安装」→ 按提示确认一次密码 / 触控 ID，安装器会自动下载匹配的安装包、校验、解压并安装到「应用程序」，全程只需点 3~4 下。

**方式二：直接下载对应芯片版本**

| 文件 | 适用机型 | 大小 |
|---|---|---|
| [`shujugongfang_v1.1.0_macos_arm64.zip`](https://github.com/a2-DEL/shujugongfang/releases/download/v1.1.0/shujugongfang_v1.1.0_macos_arm64.zip) | Apple 芯片（M1 / M2 / M3 / M4 全系） | 约 195 MB |
| [`shujugongfang_v1.1.0_macos_x86_64.zip`](https://github.com/a2-DEL/shujugongfang/releases/download/v1.1.0/shujugongfang_v1.1.0_macos_x86_64.zip) | Intel 芯片 | 约 161 MB |

> `.app` 未做 Apple 开发者签名：首次打开如提示「来自身份不明的开发者」，请右键 → 打开，或在终端执行 `xattr -dr com.apple.quarantine /Applications/数据工坊.app`。

### Linux（x86_64）

1. 下载 [`shujugongfang_v1.1.0_linux_x86_64.tar.gz`](https://github.com/a2-DEL/shujugongfang/releases/download/v1.1.0/shujugongfang_v1.1.0_linux_x86_64.tar.gz)（约 204 MB）；
2. 解压并本机安装（无需 sudo）：

```bash
tar -xzf shujugongfang_v1.1.0_linux_x86_64.tar.gz
cd 数据工坊
bash 安装到本机.sh
```

之后在应用菜单搜索「数据工坊」即可。需要系统已安装 `fonts-noto-cjk`（或文泉驿字体）与 `xdg-utils`。

### 校验（SHA-256）

| 文件 | SHA-256 |
|---|---|
| `shujugongfang_v1.1.0_windows_x64_setup.exe` | `a0b33669cfc8b5a66b3b7f55d4e2565add15fdf49e07b8eed7cd366d40a4951f` |
| `shujugongfang_v1.1.0_macos_arm64.zip` | `b71cb12a17b841c34cc4721f400a47ef98033faf649cb49951f81c66d4ee6a01` |
| `shujugongfang_v1.1.0_macos_x86_64.zip` | `75536128084f61e77ce357b73923a96bbfef6170d6d5f41f438585430123327a` |
| `shujugongfang_v1.1.0_linux_x86_64.tar.gz` | `307c79ee496984d0be6c19cd9fdee499506c89d4c2250801458eda3e874acded` |
| `sjgf_mac_installer.zip` | `d2a185bd2b51c07ca20c1408741f1227e4ca653d49d51ad0ce5854798fb216fa` |

```bash
# macOS / Linux
shasum -a 256 <文件名>
# Windows PowerShell
Get-FileHash <文件名> -Algorithm SHA256
```

## 🚀 从源码运行

环境要求：Python 3.10+（推荐 3.13），Windows / macOS / Linux 均可。

```bash
git clone https://github.com/a2-DEL/shujugongfang.git
cd shujugongfang

# 建议使用虚拟环境
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate

pip install -r requirements.txt
python make_assets.py        # 生成应用图标与启动画面
python src/main.py           # 启动数据工坊
```

> macOS 建议使用 Homebrew Python（`brew install python@3.13`，自带 Tk 8.6）；Linux 需安装 `python3-tk`。
> 自检：`python src/main.py --selfcheck`（打包后为 `数据工坊 --selfcheck`）。

## 📦 构建与打包

PyInstaller 不支持跨平台编译：Windows 包在 Windows 上打、macOS `.app` 在 Mac 上打、Linux 包在 Linux 上打；三端共用同一份 `build/build_v3.spec` 与同一套源码。

| 平台 | 命令 | 产物 |
|---|---|---|
| Windows | `pwsh -File build\build_win.ps1` | `build\dist\数据工坊\`、`build\release\数据工坊_安装包_v1.1.0.exe` |
| macOS | `bash build/build_unix.sh` | `build/dist/数据工坊.app`（可执行，带 Dock 图标） |
| Linux | `bash build/build_unix.sh` | `build/dist/数据工坊/` + `安装到本机.sh` |

打包脚本会在打包后自动运行 `--selfcheck`，确认全部内核模块可导入、关键算法可真实运行。完整步骤、依赖与常见问题见 [docs/跨平台构建与使用说明.md](docs/跨平台构建与使用说明.md)。

### 持续集成（GitHub Actions）

- `.github/workflows/mac_accept.yml`：在 GitHub 托管的真 Mac（Apple 芯片 + Intel）上跑完整验收 —— 源码自检 → 141 项功能矩阵 → 21 项界面全路径 → 打包 `.app` → 产物自检。
- `.github/workflows/mac_installer.yml`：编译 Mac 安装助手，并在真 Mac 上完成「在线下载」与「本地安装包替换安装」两条路径的无人值守自测，通过后发布到 Release。
- `.github/workflows/mac_installer_shots.yml`：在真 Mac 上走一遍安装助手全流程并逐步截屏。

## 🧪 测试与质量

所有测试都对真实数据真实执行并断言结果结构，不 mock、不跳过：

| 测试 | 覆盖内容 | 结果 |
|---|---|---|
| [`test_matrix.py`](test_matrix.py) | 全功能覆盖矩阵（读取 7、字段识别 5、统计基元 8、整理转换 19、清洗 23、统计分析 12、图表 12、地理编码 6、GIS 17、空间统计 11、产业经济 9、专题制图 7、Word 报告 2、数据大屏 3） | **141 / 141 PASS**（Windows / Linux / macOS） |
| [`test_ui_full.py`](test_ui_full.py) | 界面层十个功能中心全路径实测 | **21 / 21 PASS**（三端） |
| [`test_robust.py`](test_robust.py) | 健壮性 / 边界用例 | **23 / 23 PASS** |
| [`test_flow.py`](test_flow.py) · [`e2e_real.py`](e2e_real.py) | 端到端主线流程（导入 → 体检 → 清洗 → 地理编码 → GIS → 产业 → 报告 → 大屏） | PASS |
| `--selfcheck` | 打包产物内 20 个模块导入 + 7 项算法实跑 | 三端打包产物全部通过 |

```bash
python test_matrix.py          # 全功能矩阵
python test_matrix.py 地理      # 只跑分组名 / 用例名含「地理」的用例
python test_matrix.py --list   # 列出全部用例
python test_ui_full.py         # 界面十中心全路径
python test_robust.py          # 健壮性测试
```

> 测试脚本以自身所在目录定位 `src/`、`assets/`，请保持在仓库根目录运行；`test_matrix.py` 的演示数据默认读取仓库上一级目录的 `数据/`（不随仓库分发，可替换为自己的 Excel / CSV / Word / PDF）。

## 🗂 仓库结构

```text
shujugongfang/
├─ src/
│  ├─ main.py                 启动入口（三端通用，支持 --selfcheck）
│  ├─ selfcheck.py            打包产物自检（模块导入 + 算法实跑）
│  ├─ core/                   内核层：读取 / 清洗 / 统计 / 图表 / 地理编码 / GIS / 空间统计 / 产业经济 / 专题制图 / 报告 / 大屏 / 跨平台适配
│  └─ app/                    界面层：主窗口、主题、组件与十个功能中心
├─ assets/                    行政区划边界、离线地理编码索引、ECharts、应用图标
├─ build/                     三端构建脚本与 PyInstaller 配置
├─ mac_installer/             macOS 图形化安装助手（AppleScript 源码 + 构建脚本）
├─ docs/                      产品方案、跨平台构建说明与界面截图
├─ test_*.py  / e2e_real.py   功能矩阵、界面全路径、健壮性与端到端测试
├─ make_assets.py             多平台图标与启动画面生成
└─ requirements.txt           运行与打包依赖
```

## 📚 文档

- [产品方案（定位、功能架构与技术路线）](docs/产品方案.md)
- [跨平台构建与使用说明（三端运行、打包、验证记录与 FAQ）](docs/跨平台构建与使用说明.md)
- [界面与安装助手截图](docs/screenshots/)

## ❓ 常见问题

| 现象 | 平台 | 处理 |
|---|---|---|
| 首次打开提示「来自身份不明的开发者」 | macOS | 右键 → 打开；或 `xattr -dr com.apple.quarantine /Applications/数据工坊.app` |
| 点「开始安装」后没有反应 | macOS | 请使用 v1.1.0 安装助手：下载大安装包期间会显示进度窗，稍等即可 |
| 字体显示为方块 / 很小 | Linux | 安装 `fonts-noto-cjk` 或 `fonts-wqy-*` 中文字体后重新启动 |
| 报错 `No module named 'tkinter'` | Linux | `sudo apt install python3-tk`，并使用系统 `python3` |
| 导入 `.doc` 提示无法转换 | 三端 | 安装 LibreOffice（macOS：`brew install --cask libreoffice`，Ubuntu：`sudo apt install libreoffice`），或另存为 `.docx` |
| 点击「打开报告」无反应 | Linux | 需要 `xdg-utils` 以及默认办公软件（WPS / LibreOffice） |

## 📄 许可证与说明

- 本项目基于 [MIT License](LICENSE) 开源。
- 行政区划边界与地理编码索引来自公开地理数据（阿里云 DataV.GeoAtlas 等），仅用于地址匹配与制图辅助，不作为权威行政区划依据。
- 软件输出结果（统计、空间统计、计量模型等）仅作为分析参考，请结合专业判断使用。