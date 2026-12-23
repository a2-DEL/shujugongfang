# Mac 验收重试记录

- run #7：Intel 全流程 PASS（下载/自检/矩阵/探针/界面 21 项/打包），但 collect 脚本退出码 1、publish 未发版；arm64 未分到 runner（GitHub 容量不足）。
- run #8：修复 collect（改 Python 实现）与 publish 后，Intel 再次全流程 PASS，Release `accept-8` 已发布；arm64 再次未分到 runner。
- run #9：Intel 第三次全流程 PASS，Release `accept-9` 已发布；arm64（macos-15）第三次未分到 runner。
- run #10：尝试 `macos-14` 标签，GitHub 报不支持（macOS 14 镜像 2026-11-02 已退役）。
- run #11（push）、#12（定时）：Intel 继续全成功（accept-11 / accept-12）；arm64（macos-15）15 分钟后报 “The job was not acquired by Runner of type hosted even after multiple attempts” 被取消——macos-15 的 Apple Silicon 池一直没容量。
- run #13（提交 `7f2de4a`）：arm64 改用 `macos-26`，两台机器 **立即分到 runner**；arm64（macos-26 / Apple M1 Virtual / macOS 26.7.3）5 分 14 秒全绿：自检 PASS、141/141、探针 OK、界面 21/21（63.7s）、打包 `.app` PASS（3974 文件，194.6MB）；Intel（macos-15-intel / i7-8700B / macOS 15.8.3）自检 PASS、141/141、界面 21/21（89.5s）、打包 PASS（3810 文件，160.9MB）。Release **accept-13** 已发布，含两份 `.app` zip、两份日志、两份 verdict。
- accept-13 之后：关闭每 3 小时定时重试（已达标），保留 push 与手动触发。
- run #14：用户反馈「失败有邮件、成功没邮件」，再跑一轮验证成功通知。GitHub 文档：Notifications → System → Actions 设为 Email 才通知所有已完成运行（含成功），选 “Only notify for failed workflows” 则只通知失败；通知只发给触发者（push 为推送账号，schedule 为最后改 cron 的账号）。结果：Intel 正常跑完并发布 accept-14（仅 x86_64）；arm64（macos-26）这次排队 15 分钟仍未分到机器，被 GitHub 取消（not acquired ... capacity）→ 整轮结论 failure（属容量，不是代码）。
- 新增 `.github/workflows/mac_installer.yml` + `mac_installer/`：构建「数据工坊安装器.app」（AppleScript，osacompile 编译、ditto 打 zip），在真 Mac 上自动自测安装器（在线下载 → SHA-256 校验 → 解压 → 安装 → 真实启动并确认进程；同目录 zip 自动识别；覆盖安装），通过后发布到 Release `mac-installer-v1`。`mac_accept.yml` 增加 paths-ignore：只改 mac_installer/文档/工作流本身不再触发 50 分钟验收。
- mac-installer 收官（2026-12-23）：① 修掉 AppleScript 5 处 `& return "..."` 漏写 `&`（应 `& return & "..."`，编译报错行号会飘到上面，靠截断变体 V1..V6 + sed 段定位）与 2 处中文引号笔误；② GitHub Release 资产名会把中文洗成 `_Mac.zip`、artifact 传中文名也会乱码 → 改用 ASCII 资产名 `sjgf_mac_installer.zip`（95,574 B，sha256 c2b6d76983be80e1fd91a329ac05fd58f28601b0db63d80c1cab5521c3f1b738），zip 内 .app 原名（UTF-8 无 flag，macOS 归档工具正常）；③ applet 为 x86_64+arm64 通用二进制（lipo 确认）；④ 双架构真机全过：run 51272765724（macos-15-intel + macos-26）；⑤ 正式发布 run 51278363056（矩阵只保留 x86_64 门控，arm64 池排队被取消会让 needs.result=cancelled 拖死 publish）。已发资产：https://github.com/a2-DEL/shujugongfang/releases/download/mac-installer-v1/sjgf_mac_installer.zip 。`mac_installer/diag/` 是调试期失败日志，可删。
