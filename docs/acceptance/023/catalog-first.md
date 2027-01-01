# INT-032、INT-033 的 001 首败边界

两项均保留首败待定位。本次只重读历史记录，不计入 023 实测或覆盖。将 [001 触摸回执](../001/extended-touch.jsonl) 第 201、205 行的 `batch`、`run` 与[矩阵](../001/matrix.json)第 2、87 行匹配。两条均为 D Chromium 模拟触摸、退出 1。[原报告](https://github.com/wanguo99/codex-rc/blob/d23be0e67c9f0c469ebe06899d9d93df13defeb6/docs/issues/README.md#L108-L111)和[用例选择](https://github.com/wanguo99/codex-rc/blob/d23be0e67c9f0c469ebe06899d9d93df13defeb6/integration/paired.py#L62-L82)对应[固定前端](../../../integration/batches/001.json)的 `scripts/frontend_acceptance`。

复核时用 `git show 05ab68e4:scripts/frontend_acceptance/文件名 | nl -ba` 查看以下行号。[公共夹具](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/registry_fixture.mjs#L27-L76)第 32–36 行先设阶段，再断言，成功才追加标签。第 105–123 行取堆栈中首个匹配行。结合调用顺序和 JavaScript 短路求值，只能反推到达失败点所必需的条件。

## INT-032 · 归档批次

第 201 行最后成功项为 `FE4.batch.cold`。[归档脚本](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L106-L160)第 143 行超时，正在用点击前的精确名称「确认归档 2 项」查询禁用状态。

- 第 51–59、120–142 行表明至少一条 H053 POST 已到达页面路由闸门。H045、H070 成功响应的可管理、在线和代次检查已满足。第 18–34 行的设备、确认、动作、代次和两个会话检查已通过。取样时上下文放行计数为 0，关闭按钮和操作下拉框均已禁用。
- 本次未取得确认按钮实例、当时名称、禁用值和清空按钮状态。第 159–160 行在退出时解锁，不能据此前的 0 推断随后服务实收、重复提交、原生归档次数或最终结果。[017 同一实例计数变化](../../issues/recheck-catalog.md#int-032-触摸归档锁定)仅证明一种可复现机制。

## INT-033 · 创建最终复核

第 205 行为 `W10-029` 断言失败，行号 35 指向公共夹具。[创建入口](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/fe11_creation_pair.mjs#L11-L12)传入 `requireCurrent=true`，故 [创建脚本](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/creation_receipts_pair.mjs#L81-L102)第 24、93–95 行要求成功 HTTP 响应且状态为 `rejected`。

- 第 81–89 行已等待到本目标至少一条 H081 POST 响应、解析 JSON、等到对话框警告可见并读取请求体。第 17–21 行和公共夹具第 53–70 行限制了可放行的创建请求。
- 第 91–100 行串联预检、拒绝状态、警告文字、按钮、名称、目录和单次写入。任一项为假都可中止，首败未分项记录，无法确认具体失败条件、实际 HTTP 码、总提交数或原生创建次数。两项的[浏览器失败](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/runtime_pair.py#L100-L106)均会中断[后置原生核验](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/single_target.py#L27-L35)。

## 018 独立旁证

按[运行号](../018/catalog-check/runs.json)的 `attempt` 关联[第 11、30 行](../018/catalog-check/paired.jsonl)，私有 `.out`、`.trace` 的 SHA-256 与两行的 `raw`、`trace` 各自相符。第 11 行 D Chromium 在 1,885 ms 记录唯一 H053 请求 23，未记录对应响应。第 30 行 D Firefox 的预检为假，其余六项为真。[请求对照](../018/catalog-control.jsonl)第 6 行显示 H045、H070、H067 请求 22–24 均先回 200，H081 请求 25 随后回 200。这里取提交前最后三条相关读取，原脚本第 50–65 行按动作开始后各地址首条读取判定。缺少当时的动作起点、设备和响应字段，不能据此判定原预检通过，也无法补回 001 缺失的调用记录。
