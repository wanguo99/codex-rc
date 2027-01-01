# Codex RC 私有 Linux x64 候选

仅供获授权的维护者在隔离测试账号下验收。程序内嵌 Web 工作台。Rust 和 Web 各自的版本、提交及资源摘要见 `package-info.json`。本归档没有发布签名，不能用于托管更新或替换生产服务。

## 核验交付文件

先从可信移交记录核对归档摘要。在仅含本次候选和外层校验文件的私有目录中，以普通用户执行以下命令。使用新的空目录解包。

```bash
set -euo pipefail
umask 077
sha256sum -c codex-rc-rust-candidate.tar.gz.sha256
mkdir -m 700 unpacked
tar -xzf codex-rc-rust-candidate.tar.gz -C unpacked
cd unpacked
sha256sum -c SHA256SUMS
./codex-rc --package-info | cmp - package-info.json
```

任一步失败都应停止验收。内层摘要覆盖其余八个文件。`build-evidence.json` 记录构建来源，`component-inventory.json` 记录组件和静态文件，`notice-review.json` 保留第三方声明原文和人工复核事项。摘要只用于核对字节是否一致，仍须另行确认来源和许可。

## 独立试用

选用新的 Linux 普通测试账号。先核对回环端口 6202 未被占用。私有目录使用 0700，配置文件使用 0600。只复制公开示例，不使用已有服务的配置、数据库、备份或 SSH 凭据。在此测试账号的交互终端中首次初始化。

```bash
set -euo pipefail
umask 077
test ! -e rust-rc.toml
test ! -L rust-rc.toml
(set -C && cat rust-rc.toml.example > rust-rc.toml)
./codex-rc -c rust-rc.toml init-admin
./codex-rc -c rust-rc.toml --check
./codex-rc -c rust-rc.toml
```

示例只监听回环。先核对测试证书，再访问 `https://127.0.0.1:6202/`，首次登录后改密。测试结束时按 Ctrl+C 正常关闭。切勿把初始口令、个人目录或登录信息写入验收记录。需要回退时使用原程序和升级前成套私有备份，保留新目录待核查。

## 用户服务模板

`rust-rc.service` 供单独评审。它按下表固定程序和状态目录，显式配置必须与 `--data-dir` 一致。只有完成交互初始化并通过检查的独立测试账号才适用。归档不会安装或启动该服务。

| 用途 | 测试账号内的路径 |
| --- | --- |
| 可执行文件 | `~/.local/bin/codex-rc-rust` |
| 私有 TOML | `~/.config/codex-rc-rust/rust-rc.toml` |
| Rust 专属状态 | `~/.codex-rc-rust-test` |

用户单元在网络目标之后启动，禁止获取新权限，使用 0077 文件掩码。仅失败时等待 5 秒重启，正常退出不重启。同一私有目录只允许一个实例。切换运行方式前应先正常关闭该测试实例。
