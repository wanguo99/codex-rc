# OBS-03 大目录扫描与历史读取复验

[前端进度](frontend.md) · [原始观察](../product-inventory/reports/gaps.md#obs-03) · [W12-065](../product-inventory/interactions/W12.md#w12-065) · [W12-067](../product-inventory/interactions/W12.md#w12-067)

2026-12-28（北京时间），FE0.9 迁移前专项。负载启动时分支为 `5811e5aa`，Python 后端和负载夹具与 `bfc1b09c` 相同。使用 Linux x86_64、Python 3.13.5、Node 22.23.5、Playwright Chromium 及 `bfc1b09c` 构建，入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。负载脚本计算的源码与构建摘要为 `72f672ddfe6f6d62ec9f48c99ce968e9dfb4ee56b2b0e67d33fb6868ebd4b0f4`。工作区还有并行开发改动，负载观察器记录 `clean=false`。以下为 600 秒计划的合成短测及单独的页面复验，未签发长稳结论。迁移后仍须按 FE5.6 复验。

## 隔离负载

[观测脚本](../../scripts/frontend_acceptance/obs03.py)复用 [ASGI 负载](../../scripts/soak-asgi.py)及[模拟后台](../../scripts/soak_fixture.py)。每组 5 个合成用户，每人 2 个设备和 2 个目标。每个目标 500 或 100 条会话元数据，只有一个目标的目录 RPC 额外延迟 250 毫秒。读取间隔 1.5 秒，原故障间隔 30 秒，重建参数 4。另以 60 秒间隔分别做对照，500 条首轮提前停止后另开独立复跑。各批在同一主机运行，时间有重叠，各自使用独立进程、私有临时库和内存传输。脚本不改变超时、连接限流、异常终止或原有覆盖判据。每批 H108 都是只读请求，夹具另向临时库发送旧代次操作，核对它们被拒绝。WSS 仅订阅合成环境中已加载会话。

| 每目标条数 | 故障间隔（秒） | 实际（秒） | 有效目录 / 计划中断 | 有效 H108 / 计划中断 / 意外失败 | H108 P95（毫秒） | 扫描超时 / 恢复 | 结果 |
|---|---:|---:|---:|---:|---:|---:|---|
| 500 | 30 | 420.660 | 1987 / 9 | 1987 / 0 / 0 | 345.160 | 41 / 32 | H055 429，提前结束 |
| 100 | 30 | 600.010 | 3142 / 25 | 3142 / 0 / 0 | 99.335 | 0 / 0 | 完成 |
| 500 第 1 次 | 60 | 20.628 | 58 / 0 | 56 / 0 / 2 | 551.865 | 10 / 0 | H108 409，提前结束 |
| 500 第 2 次 | 60 | 600.117 | 3056 / 2 | 3055 / 1 / 0 | 244.401 | 30 / 38 | 完成 |
| 100 | 60 | 600.010 | 3125 / 8 | 3125 / 0 / 0 | 94.652 | 0 / 0 | 完成 |

**大目录的历史读取可用性问题已复现，仍需保留 OBS-03。** 在 500 条、故障间隔 60 秒的首轮，10 次扫描超时集中在第 20.187–20.258 秒。第 20.283 秒有两次 `validate_read` 拒绝。两次读取的实时状态均已过期，且不再属于验证集合。对象、连接代次、允许列表检查和移除标记未变。第 20.325 秒收到两次 H108 409，早于首次计划故障，夹具在 20.628 秒结束。该批没有后续成功读取。这个次序符合[扫描失败隔离](../../backend/codex_rc/sessions.py#L742)和[读取时复核](../../backend/codex_rc/sessions.py#L288)的保护规则，不能据此推断所有 500 条目录都会失败。

原参数 500 条批次在第 420.193 秒遇到 H055 429，因普通连接未获 202 而终止。该次与 H108 拒绝分开处理。夹具按普通连接路径重接，沿用[每目标五分钟四次验证预算](../../backend/codex_rc/server/runtime.py#L426)。没有修改普通或自动恢复限额。原参数 100 条批次完成 600.010 秒，含 15 次单目标断线、4 次实例重建、55 次旧代次写入拒绝、19 次设备撤销核对。

60 秒间隔的 500 条复跑完成 600.117 秒。第 60.034 秒的一次 H108 409 落在计划断线窗口，同一目标在 1.950 秒后收到下一次 200。这里按目标跟踪，未断言来自原设备或原会话。相同间隔的两个完整批次各完成 7 次单目标断线、2 次实例重建、27 次旧代次写入拒绝和 9 次设备撤销核对，各匹配 1,200 个事件。完整批次通过夹具的覆盖检查，保留首轮的失败结论。

[扫描超时统计](../../backend/codex_rc/session_scan.py#L424)来自 `SessionManager.scan_failed("timeout")`。扫描耗时从进入 `refresh` 至返回或异常退出，包含取消。扫描上限为 20 秒，成功快照的新鲜度为 30 秒。两者分别计量。恢复数取自成功扫描时的 `scanRecoveries`，还可能包含部分扫描失败后的恢复。有效 H108 要求目标、会话和合成正文归属通过校验。断线或重建窗口内的预期读取中断按夹具单记，普通连接 H055 的限流与历史读取错误分列。

## 浏览器故障注入

[回环 HTTPS 服务](../../scripts/frontend_acceptance/obs03_page.py)与[页面观察脚本](../../scripts/frontend_acceptance/obs03_page.mjs)另建相同数量的用户、目标与数据。桌面 1280 × 720 和触控 390 × 844 两个视口各独立运行，每组使用一个真实 Chromium 页面和一个临时普通用户设备，分别选择两个目标中原始 ID 相同的会话。先读取目标 A，再切换至目标 B。第二个目标的读取通过作用域检查后，在首屏历史读取前调用一次 `scan_failed("timeout")`，用真实后端执行状态隔离与冲突处理。此处主动触发失效，未伪造 HTTP 响应。它不代表同批负载中自然发生了 409。

| 每目标条数 | H108 响应顺序 | 拒绝期间的页面 | 重新核验耗时（桌面 / 触控） | 重新选择后的结果 |
|---:|---|---|---:|---|
| 100 | 200、409、200、200 | 显示告警，标题与历史定位仍指向 B。未出现重试按钮。 | 1.195 / 1.185 秒 | 依次选择 A、B 后告警消失，历史与目标、代次和会话一致。 |
| 500 | 200、409、200、200 | B 的标题先伴随告警，短暂显示 `Codex RC`，随后恢复为 B 且仍有告警。历史定位保持 B，未出现重试按钮。 | 1.979 / 2.043 秒 | 依次选择 A、B 后告警消失，未显示同原始 ID 的 A 正文。 |

耗时从注入失效到原代次下同会话重新进入验证集合。浏览器观察到拒绝后，夹具唤醒现有扫描器并等待重新核验完成。手动切换前仅观察到 200、409，没有自动重新请求 H108。未验证更长等待后的自动刷新。当前[临时故障判定](../../frontend/src/api.ts#L60)和[首屏重试](../../frontend/src/workspace/transcriptStore.ts#L844)不为普通 409 提供相同的恢复入口。四次浏览器测量均未提交任务、审批或手动恢复请求。两个 500 条场景各记录 1 次已读标记 PATCH，100 条场景均为 0 次。触控场景还确认主动返回列表后清除原会话定位。这里允许已读与阅读位置更新，仅作用于临时库。

- W12-065 已核对目标切换后不显示旧目标正文，以及手机返回列表时清除定位。未在这批试验中切换登录身份或触发服务更新。
- W12-067 已核对首屏 GET 不带游标，成功响应的目标、连接代次、原始会话 ID 及页面正文一致。未在这批试验中注入畸形项目、缺失轮次状态或错误游标。

调试初次 500 条页面时，把已读偏好 PATCH 拦为非预期写入，随后又发现用标题判断当前选择会在目录刷新时误判。修正测试后只允许目标范围内的阅读位置和非空已读偏好更新，并同时观察浏览器历史保存的目标、代次和会话定位。表中为修正后的四次完整结果。

## 复验

在仓库根目录安装锁定依赖并构建前端。每条命令单独执行，第二次 500 条、60 秒故障间隔复跑沿用同一命令。负载在 `.local/` 下创建私有结果目录，非零退出时保留报告，按实际时长和返回码核对中断原因。浏览器入口默认读取 `frontend/dist`，也可用 `--frontend` 指定包含 `dist/` 的隔离构建目录。

```bash
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03.py --threads 500
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03.py --threads 100
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03.py --threads 500 --fault-interval 60
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03.py --threads 100 --fault-interval 60
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03_page.py --threads 500
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03_page.py --threads 100
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03_page.py --threads 500 --mobile
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/frontend_acceptance/obs03_page.py --threads 100 --mobile
```
