# Linux x64 私有候选验收

本页供构建流程接线。对应 F24-077、F24-101、F24-128。仅处理当前隔离构建产生的可信输入，不接收任意上传程序。签名、正式发行、安装和服务管理均由本流程之外的环节负责。

## 在断网构建容器中运行

使用已有 Linux x64 构建镜像、普通用户和 `--network none`，挂载完整的同一份源码导出及构建结果。由调用方提供本轮专用的 HOME、TMPDIR、TEMP、TMP 和缓存，临时目录须可执行、可写并位于私有构建区内。退出时由调用方回收整轮私有目录。脚本只在临时目录运行本次验收所需的进程。归档发布需要输出文件系统支持同目录硬链接。

下面假定当前目录为容器中的源码根目录，`CODEX_RC_RUST_COMMIT` 是从本轮构建独立取得的完整小写提交号。`/work/out` 已生成程序、程序报告、构建证据、输入清单和两份组件报告。组装命令放在组件审计之后，替代旧的四文件打包步骤。不要预先创建同名归档或外层摘要。

```bash
set -euo pipefail
umask 077
python -IB scripts/test_rust_linux_candidate.py
python -IB scripts/rust_linux_candidate.py /work/out --commit "$CODEX_RC_RUST_COMMIT" --dist frontend/dist
python -IB scripts/rust_linux_candidate.py /work/out --commit "$CODEX_RC_RUST_COMMIT" --dist frontend/dist --verify
python -IB scripts/test_rust_release_probe.py /work/out/codex-rc --dist frontend/dist --commit "$CODEX_RC_RUST_COMMIT"
```

组装命令还可在候选目录后传第二个位置参数作为独立输出目录。复核时传相同参数。`--dist` 默认取源码根下的 `frontend/dist`，服务验收要求显式传入。两项验收都通过后再移交。任何失败均返回非零值。

## 文件及一致性

- 输入 `SHA256SUMS` 必须完整覆盖 `codex-rc`、`package-info.json`、`build-evidence.json`。可同时列出 `component-inventory.json` 和 `notice-review.json`。两份报告均须实际存在。输入清单保持原样。
- 组装时对照 x86_64 PIE、可执行文件自己的 `--package-info` 原始输出、构建摘要、同一源码版本、数据库版本、锁文件、Web 文件逐项摘要和组件声明。保留资源需要上一份前端的审计记录。组件声明仍需人工复核。构建前的来源核对、依赖检查及压缩文件解码检查由构建和组件审计步骤完成。
- 产物为 `codex-rc-rust-candidate.tar.gz` 和 `codex-rc-rust-candidate.tar.gz.sha256`，权限均为 0600。重名、悬空链接或并发写入冲突会失败。使用新目录进行下一轮，不在原地替换。
- 归档根目录仅含上面五个输入文件、`rust-rc.toml.example`、`rust-rc.service`、`README.md` 和重新计算的 `SHA256SUMS`。仅程序为 0755，其余为 0644。示例来自 [Rust TOML](../examples/rust-rc.toml) 和 [用户单元](../examples/rust-rc.service)。说明取自[随包指南](rust-rc-linux.md)，附完整 GPLv3 许可和按提交固定的源码地址。
- `--verify` 依赖原候选、源码和同一份 dist。它重读候选程序报告，核对外层摘要，再逐项比对归档内容和元数据，全程不解包、不改写归档。摘要本身不能证明来源可信。

## 服务与匿名边界

独立 Python 验收脚本只在断网容器内创建一次性 Rust 数据目录和临时 HTTPS 实例。它使用 Rust 示例配置及显式数据目录，选择临时回环端口并信任该实例生成的证书，分别核对 `127.0.0.1` 与 `localhost`。不连接已有服务，不调用 systemd，不登录、不创建 SSH 目标。脚本检查状态目录权限为 0700，向自己的子进程发送 SIGTERM，核对正常退出及停机后的 `--check`，再回收私有状态。

每个来源都要通过存活、就绪和部署声明检查。首页、兼容入口、Service Worker、当前及保留资源与 dist 逐字节比对。gzip 和 Brotli 响应比较原始编码，直接访问压缩文件和归档元数据应返回 404。匿名目标请求应返回 401，完整的匿名 WSS 升级握手应返回 403，旧版线程入口应返回 404。出现重定向、设置会话 Cookie 或任一来源异常均失败。

成功时输出单行 JSON。候选验收要求 `packageVerified=true` 且 `origins=2`。服务探针可传 `--commit` 独立核对构建提交号。在尚无构建清单的开发程序上可单独使用 `--development` 预验资源和匿名边界。此时 `packageVerified=false`，不能作为候选身份证据。该脚本未提供访问线上来源的入口，也未新增 Rust CLI 的 `--probe-service` 参数。
