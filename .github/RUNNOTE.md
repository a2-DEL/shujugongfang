# Mac 验收重试记录

- run #7：Intel 全流程 PASS（下载/自检/矩阵/探针/界面 21 项/打包），但 collect 脚本退出码 1、publish 未发版；arm64 未分到 runner（GitHub 容量不足）。
- run #8：修复 collect（改 Python 实现）与 publish 后，Intel 再次全流程 PASS，Release `accept-8` 已发布；arm64 再次未分到 runner。
- run #9：Intel 第三次全流程 PASS，Release `accept-9` 已发布；arm64（macos-15）第三次未分到 runner。
- run #10：尝试 `macos-14` 标签，GitHub 报 `The configuration 'macos-14-arm64-us-default' is not supported`，不可用。
- run #11：arm64 改回 `macos-15`，并给 workflow 加上每 3 小时定时重试（cron `0 */3 * * *`），等 Apple Silicon 池有容量时自动补跑；Intel 已有三次全流程 PASS 记录，每次重跑只是陪跑。
