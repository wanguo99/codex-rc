# Rust 后端接续与联调 019 复核

## 中断现场

2027-01-01 从 `feature/rust-rc-backend` 的 `b00e167afdefe6ac8872d276bbf262981dcf5495` 接续，与远端相同。无暂存、独有提交、stash、未结束 Git 操作或该工作区仍在运行的测试。保留 8 个修改和 1 个未跟踪文件的原始副本及两轮回归日志与构建。三份进度文档和[未登记的 017 报告](backend-017-acceptance.md)补录历史。三份 Rust 文件、批次与导入两份脚本分别交由批次和恢复整改验证。

已复核 017 规则合入点、13 项分工、BASE-09 复查与 H029 修复。没有足够资料逐项还原 BE001～263 的工具状态，按提交、原始日志和剩余差距接续。主线 `100b6b2e` 需要同步，更新 H079 验收来源和台账，复验导入证明、批次和两项新增决定。联调 `9ec94b0e` 的 [019 追加决定](https://github.com/wanguo99/codex-rc/blob/9ec94b0e9df60a27a4336c97e028d6c5ee865cf3/docs/issues/019-decisions.md)已有用户确认。018 完整评估、019 服务专项及 020 新版 B/D 阅读专项分开。最终产品另行固定，全套结果按同一单文件记录。跨分支销号、独立签发、实机和长稳均单列。

## 主线及工具

合并前 `4bf656ee91ca9a513c20f7b87016150f908f1024`，单向同步 `100b6b2e1348b8da89b2a4f709374295dc417a88`（产品 6eb027aa）后为 `360fdc31871a7636568d6c8374f3cca6508ae89c`。四个提交，167 个文件，仅 README 冲突。合并说明保留旧库连接提示、Rust 入口和平台边界，撤下已解决的排序 405、外观 422 限制。原版 frontend、backend、tests、统一清单、OpenAPI 和事件树与主线一致。Rust、配置与工程脚本在合并点与第一父提交一致。

017 历史锁与 [019 新来源](../../scripts/rust-baseline-019.json)分别核验。新来源摘要 `928625fc3fa57680f056b36877c2ed0b2dbb47bc33681537c8dedd7be7fa09f4`。五个矩阵输入中仅 contracts/web.jsonl 变化，SHA-256 为 `ce0805bf2f6ba89e6bcda0fbbe00dcecfe3f4de3e4dba2529ac0ca0f35241876`。逐字段要求 H079.behavior 精确追加，审查修订来源和关联。F24、任务映射、两个公共契约均不变。114 个 HTTP 操作保留，完整覆盖另核 H042、H043。历史采集用原提交工具。本次分源须保留 --matrix-source、独立装配回执和实际 Web 提交，停用 019 临时替换。新工具拒绝旧锁混用、未知差异及尚未复核的六项。

```bash
python3 -IB scripts/rust_baseline.py --merge 767bfc8a187102256857da8024b1d94e0085a838 454b23adcb4c1746d7da67f17fe7fc5c3026b6c3
.venv/bin/python -B scripts/rust_inventory.py --baseline 8e1e7347 --audit-through P6 --require-reviewed
.venv/bin/python -B scripts/rust_inventory.py --delta
```

四次单向合入校验、baseline、inventory、inventory_delta、matrix、matrix_source、acceptance_coverage、order_seen_assets、soak_evidence 八组共 85 项通过。首次缺少 TMPDIR 部分夹具初始化失败，改用独立私有目录重跑。历史台账 1,164 次更新、3,375 处定位。原版 Web 使用锁定镜像的离线缓存，复核 Vite 词表和 gzip 两种压缩取较小值。干净构建 221 文件、3,336,352 / 3,400,000 字节，预算、双编码、模块一致性、8 项 Web 资源和 10 项 Rust 工具测试通过。宿主离线 npm 缓存缺项，未修改依赖。

## 两项追加决定

`9ec94b0e` 明确记录用户确认，主线 `100b6b2e` 尚未把两条错误分类补入清单。按既定决定保留 Rust 响应。原版 Python 仅作为固定差异对照，夹具打印差异，对照脚本退出 0 不能解释为 Python 已通过产品要求。后续主线修复需同步更新参照断言。

| 问题 | 本轮后端隔离复验 | 协作与复验 |
| --- | --- | --- |
| INT-069 | pending_revisions 中随机不存在的会话为 404，已有问题暂时读到错误会话时 Rust 返回 503 和 TARGET_READ_UNAVAILABLE，Python 返回 404。旧键 H092 均为 HTTP 200、业务 rejected，原生回复增量 0，重读恢复后未补发。 | 主线补 H091 语义及 Python 实现。联调 019 两版页面 503 仍保留旧卡，须撤下详情和提交入口、清晰提示并允许手动复核。另验手机、弹窗、结构化问题和迟到响应。原版 404 正文清退单列 INT-081。 |
| INT-070 | project_boundary 中首块后注销，Rust 返回 403 及重新登录提示，Python 返回 503。远端权限不足另有 403 提示。合成 SFTP 磁盘故障和 Rust 短写均 503，失权与短写均仅偏移 0，目录集合不变。未确认的上传须核查目录。 | 主线区分设备失权与文件故障并补 H101 规则。原版 Chromium input_browser 用合成 403 检查两文件停队、登录变化提示、online 后不续传及人工重新选件，后续真实合成上传成功。新版页面及两版页面到实际服务全链路交联调。 |

开发程序在断网夹具上完成以上三组及 p3_writes，分别核对 10、10、5、14 个 v2 操作。原版与 Rust 端共用原版 Web。联调旧的文本替换脚本需在新候选上核对新断言和摘要。此前 order_seen 旧程序原时限独立补跑成功，新主线预演的 Python saved 也曾失败。本轮保留每次访问独立命中 markSeen 的要求和 5 秒时限，在超时时打印访问序号、资源命中数、函数偏移和窗口状态。原版 Python 四种结果单跑均通过，尚不能认定首败原因。
