# Mac 验收重试记录

- run #7：Intel 全流程 PASS（下载/自检/矩阵/探针/界面 21 项/打包），但 collect 脚本退出码 1、publish 未发版；arm64 未分到 runner（GitHub 容量不足）。
- run #8：修复 collect（改 Python 实现）与 publish 后，Intel 再次全流程 PASS，Release `accept-8` 已发布（verdict_x86_64.txt、logs_x86_64.zip、shujugongfang_v1.1.0_macos_x86_64.zip）；arm64 再次未分到 runner（The job was not acquired by Runner of type hosted）。
- 本次（run #9）：仅重试，等待 arm64 runner 可分配。
