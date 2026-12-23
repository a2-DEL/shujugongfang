# Mac 验收重试记录

- run #7：Intel 全流程 PASS（下载/自检/矩阵/探针/界面 21 项/打包），但 collect 脚本退出码 1、publish 未发版；arm64 未分到 runner（GitHub 容量不足）。
- run #8：修复 collect（改 Python 实现）与 publish 后，Intel 再次全流程 PASS，Release `accept-8` 已发布；arm64 再次未分到 runner。
- run #9：Intel 第三次全流程 PASS，Release `accept-9` 已发布；arm64（macos-15）第三次未分到 runner。
- run #10：尝试 `macos-14` 标签，GitHub 报不支持（macOS 14 镜像 2026-11-02 已退役）。
- run #11（push）、#12（定时）：Intel 继续全成功（accept-11 / accept-12）；arm64（macos-15）15 分钟后报 “The job was not acquired by Runner of type hosted even after multiple attempts” 被取消——macos-15 的 Apple Silicon 池一直没容量。
- run #13：arm64 改用 `macos-26`（GA 的标准 arm64 镜像，`macos-latest` 等价标签），并把 concurrency 改为 cancel-in-progress: false，避免定时任务把手动触发的 run 取消。
