# INT-032 · 006 D 触摸批量归档的确认控件

**保留初测失败，六次独立诊断未复现超时。** [F10-029](../../product-inventory/features/F10.md#f10-029) · [W10-153](../../product-inventory/interactions/W10-02.md#w10-153) · [H045](../../product-inventory/reports/protocols.md#h045)、[H070](../../product-inventory/reports/protocols.md#h070)、[H053](../../product-inventory/reports/protocols.md#h053)。

[001 初测的 Chromium](../001/extended-touch.jsonl)、[Firefox](../001/extended-other.jsonl) 和 [006 初测的 Chromium](core.jsonl) 均在 D 的模拟触摸场景进入批量归档。最后通过 `FE4.batch.cold`，随后在 [第 143 行](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L135-L146)等待“确认归档 2 项”处超时。该行使用完整可访问名称，先前的退出与操作选择框禁用条件已经满足。原报告没有留下当时的控件快照与末尾原生次数。

[001 三内核复验](../001/touch-reread-D.jsonl)、[Firefox 单项复验](../001/extended-firefox-recheck.jsonl) 和 [006 原样复验](catalog-retry.jsonl) 均通过。以下计数仅来自独立诊断，未替换原记录。

## 分开核对请求和界面

[006 D 固定产物](increment.json)，单浏览器串行，模拟触摸 390 × 844。每次独立创建服务、临时用户、回环 SSH 和合成 App Server。只操作两个未加载的合成会话。

| [诊断序号](catalog-touch.json) | 浏览器 | 原断言 | 归档两行均显示“提交中”时，确认按钮显示的项数 | 原生归档 / 恢复 |
| --- | --- | ---: | --- | ---: |
| 1 | Chromium 158 | 12/12 | 2 → 0 | 2 / 2 |
| 2 | Chromium 158 | 12/12 | 2 → 0 | 2 / 2 |
| 3 | Firefox 159 | 12/12 | 2 → 1 → 0 | 2 / 2 |
| 4 | Chromium 158 | 12/12 | 2 → 0 | 2 / 2 |
| 5 | Firefox 159 | 12/12 | 2 | 2 / 2 |
| 6 | Chromium 158 | 12/12 | 2 | 2 / 2 |

- **放行前**　原脚本[暂缓 H053](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L50-L59)，先确认最新 H045、H070、代次和请求资格。六轮归档加六轮恢复中，当前 H053 都尚未放行，当前批次回执均为 0。原定位器均找到禁用的退出、下拉、确认和清空控件。前一批的累计写入数在归档时为 0，恢复时为 1。
- **页面变化**　从点击到处理状态结束，用 `MutationObserver` 记录控件与列表状态。采到的每个状态中，确认按钮都与点击时同一节点且仍在文档中。忙碌时四个控件均禁用。四轮归档观察到同一个禁用按钮在结果行仍显示“提交中”时名称改变，项数与勾选行数一致。六轮恢复在对应状态下均显示 2 项。
- **完成后**　每次仅放行两次 H053，分别归档与恢复。原脚本核对[回执、操作号和行顺序](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L147-L219)及[回到原目录](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/catalog_batch_round_pair.mjs#L233-L250)。[合成目标](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/catalog_batch_round_pair.py#L42-L67)和[原生终检](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/fe11_catalog_pair.py#L39-L64)核对两次归档、两次恢复及操作顺序。末态为两个待测会话都在普通目录，归档中为 0。

## 仍需定位的条件

[按钮名称](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/rust-frontend/src/features/lifecycle/SessionBatchPanel.vue#L28-L59)使用 `batchRows.length`。这个数取自[当前目录与选择集合的交集](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/rust-frontend/src/features/lifecycle/useSessionBatch.ts#L119-L129)，随[目录行](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/rust-frontend/src/features/catalog/sessionCatalogStore.ts#L68-L87)变化。[提交时](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/rust-frontend/src/features/lifecycle/useSessionBatch.ts#L181-L223)另行保存当次行集，等待回执时按忙碌状态锁定。按完整名称查找时，显示数量变化足以让旧名称不再匹配。

**本轮没有证明更名引发首报超时。** 界面观察跨越请求放行，结果行仍显示“提交中”不代表服务尚未收到请求。成功轮次都在放行前找到了“2 项”控件，无法用后续页面变化倒推首报。也不能据此认定首报控件被移除、提前收到回执或发生重复归档。

建议保留原名称断言。若再次发生超时，[诊断入口](../../../integration/catalog_touch.py)会在原等待报错后、原 `finally` 放行前读取当前节点、数量、可见性、隐藏及名称覆盖标记。将这一刻的 `ui.final`、`stages` 与释放请求后的 `native` 终态分开判读。`waitingMs` 仅在错误路径记录等待时长，成功时的 0 为默认值。

## 重放

按[隔离说明](../../../integration/README.md)使用普通用户、Linux、Bubblewrap 和已就绪的虚拟环境。`matrix` 指向 006，`web` 提供匹配 006 锁文件的离线依赖。本次只读挂载 001 B 历史目录的 `node_modules`，锁文件摘要相同，Playwright 1.65.0。测试脚本、页面源和 D 的静态资源、服务均按 006 核验。输出在仓库与矩阵外的新私有目录。

```bash
umask 077
web="$history/history-B-82df2e9cf94b42e9a5402b0995879a91/frontend"
python -EsB integration/catalog_touch.py "$matrix" "$web" "$browsers" "$space/catalog-touch-006"
python -EsB -m unittest discover -s integration -p test_catalog_touch.py
```

临时脚本副本保留原 [10 秒定位时限](https://github.com/wanguo99/codex-rc/blob/b302558d2a668e7209625077e6f33e460dc6140b/scripts/frontend_acceptance/registry_fixture.mjs#L39-L51)、第 143 行、原断言和调用次数。每次在独立网络和进程命名空间运行，最多六次，取得失败和完整通过两类记录后提前停止。本次六次均通过，命令退出 0。[离线自检](../../../integration/test_catalog_touch.py)核对首报与原样复验、输入摘要、请求计数、控件轨迹和原生终态。
