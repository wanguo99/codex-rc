# 023 B · INT-060 同一实时连接内的额度正文中断

2027-01-01 · [两次运行回执](quota-body.json) · [固定输入](../../../integration/batches/023.json) · [部分矩阵](matrix.json)

[后续判定](quota-rule.md)按一次业务读取计时。下文保留决定前的比较方法和结果。

**Firefox 两个视口均在一秒内再次发起 H064。** 两次原脚本都通过。它要求正文中断后保持同一实时连接，在 12 秒内重读成功。主线 W20-057 写明从发起时起至少间隔 30 秒才再次尝试。按实际 HTTP 派发计，两次都短于 30 秒。两个脚本通过不能证明这条规则已经满足。

| 尝试 | 视口和输入 | 页面 fetch 间隔 | 网络起始间隔 | Playwright 请求事件间隔 | 服务 H064 | 原生额度读取 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `8d4ee107` | 1360 × 840 鼠标 | 530 ms | 530 ms | 529 ms | 2 | 1 |
| `4152d409` | 390 × 844 触摸模拟 | 517 ms | 518 ms | 519 ms | 2 | 1 |

两轮均为 Firefox 159.0。三个间隔分别来自页面 `performance.now()`、网络请求起始时刻和 Playwright 事件送达时刻，取整至毫秒。均记录一个收到首帧的事件连接、零关闭、零导航、一次正文截断、两次页面派发和两次服务请求。原生 `account/rateLimits/read` 仅一次，服务缓存和前端请求频率分别看待。

## 恢复过程

原 [Python 夹具](https://github.com/wanguo99/codex-rc/blob/f37e089507e249f5744df10a104b04c001972ad5/scripts/frontend_acceptance/fe13_quota_navigation_pair.py) 先放行真实 200 响应头，扣住最后一个正文字节，等待页面确认额度入口尚未出现，再按 `cut` 信号结束未完成的响应。两轮均捕获预期的 ASGI 响应未完成提示，未将其过滤成空日志。

[页面断言](https://github.com/wanguo99/codex-rc/blob/f37e089507e249f5744df10a104b04c001972ad5/scripts/frontend_acceptance/fe13_quota_navigation_pair.mjs#L82-L114)核对第一次读取失败、第二次读取有效、使用同一文档和设备。目标与连接代次经待办索引复核，页面显示剩余额度 88%。同时检查写请求边界和未捕获异常。该输入没有取消导航或断开 WSS，不替代原导航时限及重连反例。

## 规则差异

在前端 `f37e0895` 中，[useUsage.ts](https://github.com/wanguo99/codex-rc/blob/f37e089507e249f5744df10a104b04c001972ad5/rust-frontend/src/features/usage/useUsage.ts#L47-L69) 将 30 秒限制施加在一次额度读取入口 `pull`，并为在途读取设置 12 秒时限。[HTTP 客户端](https://github.com/wanguo99/codex-rc/blob/f37e089507e249f5744df10a104b04c001972ad5/rust-frontend/src/adapters/http/client.ts#L274-L365)在成功响应头之后识别正文中断，允许在当前读取内重试 GET，初始退避为 350 ms。[前端模拟测试](https://github.com/wanguo99/codex-rc/blob/f37e089507e249f5744df10a104b04c001972ad5/rust-frontend/tests/fe13/quota-navigation.test.mjs#L76-L103)也单独区分了正文中断和断线。这里的 350 ms 是源码中的退避初值，实测两次派发还包括截断和处理耗时。

按 [W20-057](https://github.com/wanguo99/codex-rc/blob/100b6b2e1348b8da89b2a4f709374295dc417a88/docs/product-inventory/interactions/W20.jsonl) 初评时，尚未确认内部重试口径。以下退出码沿用决定前的比较方式。归档器保留每次原始 `exit=0`，并以 `dispatchBelow30s=true` 标记实测间隔，单独返回 1。

## 复跑

[驱动](../../../integration/quota_body_023.py)调用 `order_023.launch` 和 `paired.prepare`，每次使用独立 bwrap 网络、合成 SSH 目标、私有浏览器上下文及临时数据库。B 组构建号 `20261231T233709Z-ba27142b520e453f843c97244c093ec5`。加载 B 成品静态资源，使用同批 `100b6b2e` 的 Python 参考服务源码。逐一核对 116 个公开文件及各 85 个 Brotli、gzip 响应。只执行原 `--case body` 的两种视口，没有运行其他引擎、真实手机或 Python 单文件服务。

在私有 Python 3.13 环境中以 `M23` 指向 023 矩阵。分别记录原脚本和[间隔比较](../../../integration/quota_body_023_results.py)的退出码。

```sh
P=$(mktemp -d "$PWD/.local/quota-body.XXXXXXXX")
export TMPDIR="$P"
python -EsB integration/quota_body_023.py "$M23" "$P/cases"
python -EsB integration/quota_body_023_results.py "$M23" "$P/cases" "$P/summary.json"
python -EsB -m unittest discover -s integration -p 'test_quota_body_023.py'
```
