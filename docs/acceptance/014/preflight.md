# 014 D · 发送预检的请求选择

[首轮工程记录](engineering-D-first.json) · [重放与对照](preflight.json) · [INT-063](../../issues/INT-063.md) · [015 B、D 分别复验](../015/preflight.md)

## 首次异常和证据边界

使用 [014 固定版本](../../../integration/batches/014.json)和 D 首轮独立工程的 Web 产物，摘要 `f1866f7019f7`，281 个文件。批次矩阵、独立工程的运行标识和原日志摘要保留在 JSON。原始日志及会话数据不入库。

- D 工程的共享 Web 检查在回执 6 项中有 1 项报错，前端检查退出 1，后续工作台检查与 Rust 后端检查未执行。首轮第 9819–9833 行显示 Node 在 [旧版 sendRace 第 305 行](https://github.com/wanguo99/codex-rc/blob/c7f0c6467a8d7840a8f326a979396f692605a3a6/rust-frontend/tests/browser-receipts.mjs#L295-L321)取到 `null`。此时还没写出 `peer-started`。
- [Python 启动 Node](../../../scripts/probe-browser-receipts.py#L88-L112)时单独接管子进程标准输入和输出，标准错误继承自父进程。Node 断言写入标准错误。[父进程第 255 行](../../../scripts/probe-browser-receipts.py#L228-L291)从标准输出读首条事件，解析失败见原日志第 9840–9859 行。首轮没有直接保存读到的字节、控制请求顺序和原生次数，均按未知登记。受控复现才确认此处可以收到 EOF。
- 本项单独使用桌面 Chromium、临时 HTTPS、主线 Python 接口和内存模拟的两个目标。D 表示 Web 资源的工程来源。没有启动 Rust 服务、实际终端或真实模型。两台合成设备使用同一会话，和工程 A、B 分组无关。隔离重放未复制首轮容器负载。

## 独立重放

共享套件原件按原顺序 6/6 通过，另选 `test_peer_finishes_turn_after_preflight_before_dispatch` 单跑两次，2/2 通过。三次各自运行，不合并计数，保留首轮失败。完整发送路径的原有断言包括暂缓第一台设备的旧消息、另一台设备确认并完成一轮、旧消息送达后被拒绝、操作者手动确认重试成功。下一条草稿保留。三条操作中确认 2、拒绝 1，模拟 `turn/start` 仅对端一次和明确重发一次。

## 相同页面、两套断言

每格独立执行 1 次。仅临时复制验收夹具，在子进程和父进程标准错误增加计数，保留原先的消息、时限、放行顺序、版本断言和原生核对。修订来自 [651a2369](https://github.com/wanguo99/codex-rc/commit/651a23698ff5356ba8f9ab1f56049bfb4c1bb657)，只替换本次对照使用的脚本，014 的页面资源没有变化。

| 控制条件 | 旧脚本 `c7f0c646` | 修订脚本 `651a2369` |
| --- | --- | --- |
| 正常预检 | 第 1/1 次读取为 200，完整通过 | 第 1/1 次读取为 200，完整通过 |
| 点击前取消一条相同地址的读取 | 取第 1/2 次读取，得到空响应，退出 1 | 取第 2/2 次读取，200，完整通过 |
| 故意令测试所比的预期版本不一致 | 在版本相等断言退出 1 | 在同一断言退出 1 |

取消对照在监听器已注册、实际点击前，由夹具单独发起同地址 GET，路由只取消这一条合成读取。两边随后都观察到真实 H086 返回 200，目标、会话及输入版本和被暂缓的 H096 相符。旧版按新注册后遇到的首个 GET 选取。修订版同时检查实际点击至提交间的读取顺序及最后一条控制响应。

错版对照只改变测试比较时的预期版本，未修改 HTTP 数据或产品，也未向服务递交人为错误的版本。三次中断均已见页面发起一次 H096 并被门控阻挡，到 Python 读取首条事件时实际收到 EOF，操作记录 0、模拟 `turn/start` 0。完整通过的三次均在对端开始时记录 1 次、最终 2 次。首轮失败与可复现的夹具误选分开登记，不从此推定首次是取消、机器负载或产品异常。

## 复算和隔离重放

仓库根目录执行。仅有公开文件时，可运行下列离线测试核对固定来源、摘要、每次状态和计数。私有原始日志的内容需在原归档中另核。首报校验固定于 `a5712212`，重放必须保留该次独立工程目录和对应原始日志。`LAB` 指向带测试依赖的 Python，`BROWSERS` 为已安装的 Playwright 浏览器目录，`OUT` 为仓库外新建的 0700 目录。只使用离线 npm 缓存及 bwrap 隔离环境。

```sh
set -e
(cd integration && python3 -EsB -m unittest test_preflight_probe)
"$LAB" -EsB integration/preflight_probe.py 014 D original "$ENGINEERING_D" "$BROWSERS" "$OUT/original"
code=0
"$LAB" -EsB integration/preflight_probe.py 014 D controls "$ENGINEERING_D" "$BROWSERS" "$OUT/controls" || code=$?
test "$code" -eq 1
python3 -EsB integration/preflight_probe_report.py 014 D "$OUT/original" "$OUT/controls" "$OUT/result.json" --first "$FIRST_ENGINEERING_LOG"
```

对照程序保留各自原始退出码，因包含反例整体退出 1。收集器逐例核对阶段、异常位置、真实状态和原生次数，任何额外失败或预期断言未触发均停止出表，需保留实际记录另行分析。重跑的时刻、耗时和日志摘要会变化。
