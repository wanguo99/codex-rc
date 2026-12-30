# 联调 08 缺陷整改交接

主线以 `315a1e8b` 为起点。问题范围取自 [08 评审](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.md) 和 [逐项分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv)。新版页面按 [FE13 交付](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-delivery.md) 的 `85902868` 核对，Rust 按 [后端基线](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs) `cae2643a` 核对。本文交接主线增量，各分支保留自己的实现、进度和验收记录。下列主线验证不代表联调关闭或上线。

## INT-055 工程上传目录绑定

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-055.md) · 主线 `909da767` · [公共契约与旧客户端策略](../architecture-overview.md#project-upload) · [实际验证](../product-inventory/reports/verification.md#int-055)

- Python 与原版页面已按同一 H086 快照绑定选件目录。H101 每件必带 `X-RC-Project-Directory-Version`。缺头、重复或格式错误返回 `422 PROJECT_DIRECTORY_VERSION_REQUIRED`，失配返回 `409 PROJECT_DIRECTORY_CHANGED`。只有文件名、字节数、原版本均匹配的 201 才能计为成功。旧页面需升级后重选。服务缺少版本时禁用工程上传。
- Rust 后端在 `rust/src/catalog/control.rs`、`rust/src/operations/project.rs` 和路由层对齐 [OpenAPI](../api-v2.json)。保留已有授权及路径保护，检查选择时绑定的条件，建临时文件前和发布前再核对原生目录。仅在接收 H101 时采集目录仍有错写窗口。补测 Linux、Windows 路径与撤权、同名、断流。
- 新版前端从主线契约再生类型，在 `rust-frontend/src/adapters/v2/commands.ts` 与上传客户端保留原版本、带头、验回执。保留逐件核对，禁止用新版本自动重试。直传、粘贴、超限转存和手机返回列表后的确认共用同一规则。
- 联调在隔离目录复用 [015 复验方法](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/upload-replay.md)。分别延迟最后一份 H086 和已发送的 H101，在同一授权目标、会话和连接内切换目录。旧请求必须被明确拒绝。逐件记录状态、错误码和两处目录的文件名、字节及临时文件。成功首件留在原处，失败件两处均无成品，后续件不发。稳定目录和明确重选要能成功。取消、同名、跨目标同号会话、可观察的切回均不得错写。
- Python 30 项和原版 Chromium 6 项专项通过，含回环真 SSH/SFTP 与模拟原生会话。页面测试为模拟 API。跨分支适配、端到端在途时序及真实 Windows 仍待复验，超时按未判定保留。
