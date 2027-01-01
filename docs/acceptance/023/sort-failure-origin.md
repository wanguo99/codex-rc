# 排序历史缺报与已读超时复核

2027-01-01 · [脱敏记录](sort-failure-origin.json) · [缺报反例](../../../integration/sort_failure_origin.py) · [原件校验](../../../integration/sort_failure_origin_results.py) · [离线测试](../../../integration/test_sort_failure_origin.py)

## INT-064 的两个中断位置

复核 [010 B](../010/rank-confirm.md) 的 Chromium 触摸输入。IT222、IT445.064.L、IT222.164.L 与 IT222.264.L 继续保留。可以单独复现一种脚本缺报机制，尚无证据将它归到原次复测。

|010 尝试|实际证据|仍然未知|
|---|---|---|
|[首轮](../010/ranks-confirm.jsonl#L4)|父进程退出 1，报告 3354 字节。末项为索引 2、位移 0 的定位检查。投影脚本第 149 行的 11 秒计时器在第 388 行等待最终 H114 时到期|该请求是否发出、路由是否接受、服务端是否已保存。解除等待要求第 377–379 行全部完成|
|[正式复测](../010/retests/ranks-confirm.json)|父进程退出 1，标准输出 0 字节。Python 标准错误摘要 `64f01aae`，原收集器核对过第 102 行“未产生报告”|Node 退出码、标准错误、页面到达步骤和写入情况|
|两次隔离重放|每次 4697 字节，均通过，各自达到最终修订及独立读回检查|不能补写前两次的过程|
|独立计数|4948 字节，末次 H114 一次、200，丢弃回包后 H073 修订 3、2。另有套接字路径过长的搭建失败|额外观察可能改变时序|

[历史收集器](../../../integration/rank_confirm.py)的 `reason` 将父进程第 106 行与 102 行分开校验。[010 Python 入口](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/runtime_pair.py#L81-L106)在启动 Node 前先核对静态包。第 95 行只保留子进程标准输出，丢弃标准错误。第 102 行只能在 `communicate` 正常返回后到达，因此可以排除这一次触发父进程 120 秒超时。现有联调归档中未找到该次可复核的 Node 原始输出或退出码。重取 Python 标准错误也无法恢复被丢弃的内容。

### 独立拒绝输入

直接运行 010 的 Node 入口，沿用投影脚本 `9a1e99c0`、浏览器夹具及锁文件。bwrap 内只有回环网络，临时端口绑定但不监听，首次导航必定失败。未启动服务、载入产品页面、运行先导或发起排序。这个反例仅验证发生早期失败时能否留报。

|输入|Node 退出|报告|可核对的失败|
|---|---|---|---|
|原脚本|1|0 字节|第 42 行等待 targets 响应。页面关闭导致未处理的拒绝，命中 Node 未捕获异常标志|
|只给该 Promise 登记拒绝处理|1|232 字节|第 43 行导航异常，阶段 start，尚未登录，0 项检查，Chromium 158.0.8127.18|

[原脚本第 42–45 行](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/session_order_pair.mjs#L42-L45)先创建响应等待，再导航和登录，最后才等待该 Promise。[清理顺序](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/registry_fixture.mjs#L105-L124)是先关闭浏览器再打印报告。对照保留原 Promise、第 45 行的等待、失败返回码及后续所有断言。在外层补强退出判定前后各运行一对，除驱动摘要外结果相同，归档最终驱动。未来复验应在创建等待时登记拒绝处理，保留原等待的失败语义，同时采集失败阶段及子进程退出类别。

### 后续候选原件

复核 [022 B](../022/order.md) 和 [023 B/D](order.md) 的先导及正式记录。核对私有尝试、日志清单、报告和轨迹摘要，三组子进程均报告退出 0 且有输出。按请求对象检查实际顺序，各组 H114 服务保存成功后由夹具主动丢弃回包。页面两次 H073 成功后，夹具才发起两次独立核查。三组预期、提交和保存均为 `0213`。这些运行没有补回 010 的丢失证据。

|组|末次 H114 请求|页面 H073 返回顺序|独立核查返回顺序|
|---|---|---|---|
|022 B|104|105、106|107、108|
|023 B|111|112、113|114、115|
|023 D|116|118、117|119、120|

## INT-049 首次中断发生在哪个服务

IT473.01.L 与 IT473.03.L 继续保留。三个批次的 `rust_order_seen.mjs` 和 `test_rust_order_seen.py` 逐字相同。均使用 D 的新版 Web，套件按四种结果依次进入 Python、Rust。表内只列首次失败。仅 018 本次直接核验私有日志，006 和 017 引用当批公开记录。

|批次及日志摘要前缀|停止场次|H114 已取得，尚未交给页面|
|---|---|---|
|[006](../006/order.md) `4777dd5f`|第七场 Python failed|409 冲突|
|[017](../../comparison/017/README.md) `ba1c2483`|第二场 Rust saved|200 已保存|
|[018](../018/service-full-D.json) `dee6e48e`|第一场 Python saved|200 已保存|

**018 首轮只到第一场，未进入 Rust 及其余场次。** 已核对脚本、成品 Web、偏好分块和运行回执。首场 [第 163–207 行](https://github.com/wanguo99/codex-rc/blob/974c4124ac2323c34d4ed911951d79fe4f0e5a2d/scripts/rust_order_seen.mjs#L163-L207)已核对脚本响应摘要、两目标排序请求、200 回执、修订 1 及手动排名。[第 59–83 行](https://github.com/wanguo99/codex-rc/blob/974c4124ac2323c34d4ed911951d79fe4f0e5a2d/scripts/rust_order_seen.mjs#L59-L83)已完成 H108 的目标、代次、会话、回复内容版本及页面可见性检查，随后 5 秒内未从指定分块取得 `markSeen` 正计数。缺少第几次访问、同刻页面状态及逐轮 CDP 数据。未发出 `read-twice` 里程碑，不能推断后续 H074 次数。

[018 复测](../018/service-expanded.md)由 201 套、4 槽改为 2 套、1 槽，八场均达到断言，无法单独归因于并发。[023 八场](order-seen.md)也完成了原检查。成功日志摘要相同，另用各批的运行与样本摘要区分。[023 遮挡反例](seen-delta.md)只证明观测层也能触发该断言。

### 定位范围

原夹具第 153–162 行已经接收第二目标的 H073 并比对完整初值，列表已出现两条可排序未读行。成品的两目标 H114 必须先取得两份偏好快照才能发出（下述偏好模块第 234–258 行）。因此可以排除启动后始终没有取到目标偏好。首败只存断言日志，无逐次请求轨迹或设置、缓存、再次读取时的偏好就绪标记，无法判定该次是否先渲染。未注入额外等待来制造超时。

018 前端 `964504b3` 的 `rust-frontend/src` 有三处相关条件。

1. `workspace/transcriptStore.ts` 第 603–628 行允许先显示最新正文再等待设置或继续核对。第 374–387 行按准备情况决定恢复。第 715 行还要求没有分页游标、没有恢复书签、身份仍有效并在最新位置。
2. `features/catalog/useCatalogActions.ts` 第 32–42 行检查当前行、页面可见性、已载入的偏好和回复版本。三个批次该文件逐字相同。
3. `features/catalog/preferencesStore.ts` 第 222–228 行在进入内层函数后才等待在途排序。因此单凭排序回包仍被暂扣，无法解释内层函数没有正计数。下次自然重现应同时记录访问序号、上述条件是否满足、H102 阅读位置请求与 H108 的先后、内外两个函数的覆盖计数及分块身份。现有原件不足以判明具体条件。

## 复核命令

使用非 root 私有环境 `PY`、Node v22.23.5 和 Playwright 1.65.0。以下 `ROOT018` 为 018 原件根，`CONFIRM022` 和 `CONFIRM023` 分别指向各自的 `confirm` 尝试目录。离线单测无需私有原件，拒绝输入另需与 010 锁一致的已安装依赖。

```sh
"$PY" -EsB -m unittest discover -s integration -p 'test_sort_failure_origin.py'
umask 077
work=$(mktemp -d "$PWD/.local/sort-failure.XXXXXXXX")
"$PY" -EsB integration/sort_failure_origin.py "$ROOT018/expanded-D/lab/frontend" "$work/probe"
"$PY" -EsB integration/sort_failure_origin_results.py "$work/probe" "$ROOT018" "$CONFIRM022" "$CONFIRM023" "$work/check.json"
cmp "$work/check.json" docs/acceptance/023/sort-failure-origin.json
```
