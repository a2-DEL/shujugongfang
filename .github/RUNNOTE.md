# Mac 验收重试记录

- run #7：Intel 全流程 PASS（下载/自检/矩阵/探针/界面 21 项/打包），但 collect 脚本退出码 1、publish 未发版；arm64 未分到 runner（GitHub 容量不足）。
- run #8：修复 collect（改 Python 实现）与 publish 后，Intel 再次全流程 PASS，Release `accept-8` 已发布；arm64 再次未分到 runner。
- run #9：Intel 第三次全流程 PASS，Release `accept-9` 已发布；arm64（macos-15）第三次未分到 runner。
- run #10：尝试 `macos-14` 标签，GitHub 报不支持（macOS 14 镜像 2026-11-02 已退役）。
- run #11（push）、#12（定时）：Intel 继续全成功（accept-11 / accept-12）；arm64（macos-15）15 分钟后报 “The job was not acquired by Runner of type hosted even after multiple attempts” 被取消——macos-15 的 Apple Silicon 池一直没容量。
- run #13（提交 `7f2de4a`）：arm64 改用 `macos-26`，两台机器 **立即分到 runner**；arm64（macos-26 / Apple M1 Virtual / macOS 26.7.3）5 分 14 秒全绿：自检 PASS、141/141、探针 OK、界面 21/21（63.7s）、打包 `.app` PASS（3974 文件，194.6MB）；Intel（macos-15-intel / i7-8700B / macOS 15.8.3）自检 PASS、141/141、界面 21/21（89.5s）、打包 PASS（3810 文件，160.9MB）。Release **accept-13** 已发布，含两份 `.app` zip、两份日志、两份 verdict。
- accept-13 之后：关闭每 3 小时定时重试（已达标），保留 push 与手动触发。
- run #14：用户反馈「失败有邮件、成功没邮件」，再跑一轮验证成功通知。GitHub 文档：Notifications → System → Actions 设为 Email 才通知所有已完成运行（含成功），选 “Only notify for failed workflows” 则只通知失败；通知只发给触发者（push 为推送账号，schedule 为最后改 cron 的账号）。
