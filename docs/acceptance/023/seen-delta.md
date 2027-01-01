# 023 D · INT-049 超时诊断反例

[023 成品](matrix.json) · [八场原样结果](order-seen.md) · [本次独立回执](seen-delta.json) · [反例驱动](../../../integration/seen_delta_023.py) · [原件核验](../../../integration/seen_delta_023_results.py)

2027-01-01。Rust `2da325d38ffebfdb13003df4c1f85576db4ff28a` 的父提交为 023 D 的 `3a2f3794`。七处文件变化都在测试脚本。本次只取新增的 `scripts/rust_order_seen.mjs`，按原字节另存为 `delta-order.mjs`。回执中 `scripts` 分别列出其 SHA-256、私有测试入口 `rust_order_seen.mjs` 及两份 Python 原脚本摘要。成品、Python 夹具和另外六份脚本保持 023 输入。

## 实际结果

**一次预期失败，套件及外层均退出 1。** 11.5 秒，Chromium 158.0.8127.18，390×844 触摸模拟。独立 bwrap 回环网络、合成目标和 D 单文件。只运行 Rust 的 `failed` 排序竞争场。对照成功依据仍见八场原样记录。

1. H114 已返回 409，夹具暂扣，第一次进入目标会话后 H108 核对通过。测试进程只对成品偏好脚本改写一次 CDP 返回的非零 `markSeen` 函数名。页面代码、实际调用和 HTTP 回包不变。
2. 新脚本仍以 5 秒为轮询期限。到期才收集额外诊断，随后触发原断言。视口所在文档可见，距底部 0 像素。记录一个脚本、七个执行偏移和七项已完成资源。第二次访问、交付 409、之后的写入和刷新检查均未执行，未生成成功样本。
3. 资源按页面计时的 `responseEnd` 排列，单位为毫秒。三个 targets 分别为 1208、1694、2068，随后 control 2085、operations 2087、transcript 2149、reading 2190，状态均为 200。诊断白名单没有请求正文、URL、目标或会话标识。计时包含页面初始化，按地址去掉查询串后筛选，无法区分同地址请求的操作归属，也不能证明所有在途请求都已结束。

本次确认新增诊断可以暴露超时现场。受控遮挡只影响测试观察结果，不能据此解释 006 或 018 首败。此提交对本用例没有新增产品规则、成功场断言或拒绝分支。联调另加[反例校验](../../../integration/test_seen_delta_023.py)，拒绝未遮挡正计数、错误服务或失败位置、缺少成功正文资源、时序反转与夹带额外字段的记录。

## 更新轮询脚本静查

只读对比同一提交的 `scripts/rust_update_polling.mjs`，摘要见回执的 `pollingStaticOnly`。第 60–63 行开始累计 H027 精确地址的 `requestfailed`，包含取消，不包含收到 HTTP 401 或 5xx 的正常传输。第 690–703 行在异常分支额外记录工作台 `inert`、服务提示状态和 CSS 可见性、登录重核遮罩按钮是否存在。原版和新版的 `src/app/RcApp.vue` 均将该遮罩传送到 body。取值失败保留空值，后续失败日志及退出路径仍在。

本次没有运行更新轮询。累计失败数无法指明某一轮恢复失败，CSS 属性也无法证明提示实际可见。建议定位时按请求、恢复阶段及 HTTP 状态核对 H027，再对照认证事件与页面显隐。原时钟、投递计数和恢复断言未改。

## 复验

沿用 023 私有 Python 3.13 测试环境及矩阵。新建目录，保留原退出码。只有原断言、遮挡计数和脱敏诊断同时通过校验时才认定反例有效。

```sh
T=$(mktemp -d "$PWD/.local/seen-delta023.XXXXXXXX")
export TMPDIR="$T"
status=0
"$PY" -EsB integration/seen_delta_023.py "$M" "$T/run" || status=$?
test "$status" -eq 1 &&
  "$PY" -EsB integration/seen_delta_023_results.py "$M" "$T/run" "$T/output.json"
```

核对已归档尝试时使用其私有原件，最后一个输出参数改为 `docs/acceptance/023/seen-delta.json --check`。新旧尝试独立保存。
