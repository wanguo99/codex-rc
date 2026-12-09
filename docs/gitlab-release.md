# 局域网 GitLab 发布构建

常规代码推送到局域网 GitLab。`main` 用于常规开发，`verify/windows-desktop` 用于 Linux 和 Windows 原生发布候选。推送候选分支会触发流水线，也可从项目的「构建 → 流水线」手动选择该分支。项目使用 SSH 进行源码操作，发布包经 GitLab CI 作业和 GitLab Package Registry 交付。

当前开发和 7002 部署优先 Linux。Windows 候选构建暂缓，恢复时从 `archive/cross-platform` 的 `45701f9` 和流水线 #110 的状态目录权限失败证据接手。[当前工作交接](enterprise-refactor-work-plan.md#当前接手点) · [候选流水线 #110](http://192.168.10.246:8080/ssdc/bsp/codex-rc/-/pipelines/110)

## Runner

- **`linux-amd64`** 需要 Linux x64、普通用户、Bash、Git、Node.js 22、Python 3.13、C 编译器及标准构建工具。先构建一份共享前端，然后在 Linux 原生构建和测试单文件包。Linux 运行时的最低系统要求应以 Runner 的 glibc 版本和实际验收为准。
- **`windows-amd64`** 需要 Windows x64、PowerShell、Python 3.13 x64 和 Inno Setup 6。使用具有交互桌面的普通 Windows 用户运行 Runner，便于自动检查安装、控制台窗口和卸载。现有普通用户令牌检查也用于服务启动验收。

两个平台使用同一份前端构建。Linux 作业交付 `codex-rc-linux-amd64`。Windows 作业交付 `codex-rc-windows-amd64.exe` 和 `codex-rc-setup-x64.exe`，控制台界面使用中文，默认安装向导使用 Inno Setup 自带语言。各作业附带 SHA-256 校验文件。

## 候选归档

分支流水线的作业产物用于下载和验收。对已授权创建的候选标签（例如 `v1.0.0-rc.5`），两个平台通过后可手动运行 `release:publish`。该作业使用当前流水线的 GitLab Job Token 上传二进制和校验文件到 Generic Package Registry，再创建含下载链接的 GitLab Release。
