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

## 私有候选的构建与独立签名

本流程用于受信任的隔离构建和交接。普通服务不会调用构建脚本，也不会收到签名私钥。调用方先用 [源码授权](../scripts/rust_publish_source.py) 核验受托者、明确绑定的干净主线副本、祖先关系和发布锁。测试只用没有远端的临时仓库。受管入口调用 [dispatch](../scripts/rust_publish_build.py) 时还须提供已核验的进程探针。纯说明变更跳过构建和换包，程序、工作台、运行契约或构建输入发生变化时重新打包。

以下是已有授权的独立构建作业。提供固定本地镜像 ID、完整提交、上一程序及独立取得的程序摘要和原始 `package-info.json` 摘要。输出与私有临时目录均须位于源码之外。使用普通账号，构建工具在独立命名空间中断网解析两份锁，运行全新安装、旧程序升级和回退检查，最后再核对来源。命令输出不含密钥的 JSON 回执。

```bash
umask 077
python -IB scripts/rust_publish_build.py build \
  --repository "$CHECKOUT" --commit "$COMMIT" --image "$IMAGE_ID" \
  --previous "$OLD" --previous-binary "$OLD_SHA" --previous-info "$OLD_INFO_SHA" \
  --output "$CANDIDATE"
```

将回执中的 `testedSha256` 通过受信渠道传给另一断网、非 root 签名作业。只读挂载旧程序及同目录的核验文件、候选、受信工具和独立签名材料。只为暂存与新输出目录提供写权限。签名作业复核同一回执和归档字节，不执行待签名程序。

```bash
umask 077
python -IB scripts/rust_publish_build.py sign \
  --candidate "$CANDIDATE" --commit "$COMMIT" --image "$IMAGE_ID" \
  --previous "$OLD" --tested-sha256 "$TESTED_SHA" \
  --key "$PRIVATE_KEY" --public-key "$PUBLIC_KEY" --output "$SIGNED"
```

两次输出须逐字段相同。验收进程另验签名清单、签名、归档和外部校验文件。交接前再核对进程、配置、源码和已测候选，任一项变化即停止。上述命令只构建或签署私有候选，不安装、重启或发布。演练使用一次性密钥，在隔离作业结束后销毁。

独立验签一次读入归档、外部校验文件、清单及签名。交接写出这四份已验字节，避免暂存文件在校验与交付之间被替换。后续安装仍须在目标端独立验签并检查当前授权、服务身份和备份。

### 版本与通道的离线验证

`bash scripts/verify-rust-container.sh cargo build release-chain` 使用一次性签名材料、合成版本和本地归档验证交接。手动和分支演练只生成私有候选。标签演练要求完整版本、对应源码版本、发布说明与公钥匹配，正式版允许标记为最新版，预览版仅标记为预发布。版本或归档发生变化即废弃前次测试结果，即使更换后的归档拥有有效签名也须重新测试。演练不创建标签或远端发布，不修改 Rust 0.0.4 和原版 Web 0.0.5。

## 服务与匿名边界

独立 Python 验收脚本只在断网容器内创建一次性 Rust 数据目录和临时 HTTPS 实例。它使用 Rust 示例配置及显式数据目录，选择临时回环端口并信任该实例生成的证书，分别核对 `127.0.0.1` 与 `localhost`。不连接已有服务，不调用 systemd，不登录、不创建 SSH 目标。脚本检查状态目录权限为 0700，向自己的子进程发送 SIGTERM，核对正常退出及停机后的 `--check`，再回收私有状态。

每个来源都要通过存活、就绪和部署声明检查。首页、兼容入口、Service Worker、当前及保留资源与 dist 逐字节比对。gzip 和 Brotli 响应比较原始编码，直接访问压缩文件和归档元数据应返回 404。匿名目标请求应返回 401，完整的匿名 WSS 升级握手应返回 403，旧版线程入口应返回 404。出现重定向、设置会话 Cookie 或任一来源异常均失败。

成功时输出单行 JSON。候选验收要求 `packageVerified=true` 且 `origins=2`。服务探针可传 `--commit` 独立核对构建提交号。在尚无构建清单的开发程序上可单独使用 `--development` 预验资源和匿名边界。此时 `packageVerified=false`，不能作为候选身份证据。该脚本未提供访问线上来源的入口，也未新增 Rust CLI 的 `--probe-service` 参数。
