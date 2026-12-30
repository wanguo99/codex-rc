# 010 · W16-214 工程上传过期

**D 的 6 个历史输入首轮、复验都未完成，C 的 6 个输入首轮吻合。** D 的原始报告无法区分目录核对先过期与实际上传返回 401。追加的页面模拟分别触发了这两种顺序。前一种不会发出 H101，后一种只发首件。两种都回到了登录页。保留 [INT-067](../../issues/INT-067.md)，D 的真实服务分支仍缺同条件证明。

[逐次记录](expired-upload.json) · [固定矩阵](matrix.json) · [C 归档](archive-C/jobs.jsonl) · [D 归档](archive-D/jobs.jsonl) · [异常表](../../comparison/010/triage/rust/failures.tsv) · [主线要求](../../product-inventory/interactions/W16-03.md#w16-214)

## 历史输入

按联调提交 `39be40f2` 复核。下表数字均指相应组的 `jobs.jsonl` 文件行。`archives` 下每条尝试依次记录公开行号、运行序号、原始流行号、结果、停止位置和断言行号。批次间取同一任务名分别比较。三个版本的 `upload_receipt_pair.mjs`、`upload_receipt_pair.py`、`registry_fixture.mjs` 内容相同。

| 内核和视图 | FE10 历史行 | 007 D 首轮及复验 | 010 C 首轮 | 010 D 首轮、复验 |
| --- | ---: | --- | ---: | --- |
| Chromium 桌面 | 1470 | 2242 | 2241 | 2241、3872 |
| Chromium 模拟触摸 | 1468 | 2239 | 2237 | 2238、3869 |
| Firefox 桌面 | 1470 | 2243、3873 | 2245 | 2245、3875 |
| Firefox 模拟触摸 | 1468 | 2240 | 2242 | 2242、3873 |
| WebKit 桌面 | 1470 | 2244 | 2243 | 2243、3874 |
| WebKit 模拟触摸 | 1468 | 2241 | 2240 | 2240、3871 |

- [001 的独立诊断](../../comparison/001/triage/D-only.md)已观察到后台读取先过期，C、D 都曾在首件尚未发出时回到登录页。001 这 6 个任务的首轮与末轮吻合数分别为 C 5、6，D 3、5。007 分别为 C 3、4，D 5、6。007 D 的 Firefox 桌面首败不能被末轮替换。
- 本次按 [010 固定前端](../../../integration/batches/010.json)的 `docs/progress/frontend-fe10-2.jsonl` 第 1468、1470 行核对任务名、内核和断言。`frontend-fe11-results.jsonl` 第 3043 行另有三核页面模拟，服务证据为空。`frontend-fe13-features.jsonl` 第 4482 行保留部分验证。
- 010 核对 C 的 48 份、D 的 54 份原件，含两组过期共 18 份和相邻场景 84 份。用运行摘要、快照、页面资源、任务位置、原件及日志摘要核实来源。原始文件留在隔离区。重复的摘要仍按各自运行号记录。

## 为什么需要两种输入

[旧配对脚本](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/upload_receipt_pair.mjs#L129-L139)在选择器返回文件前使合成登录失效。第 195–207 行先等登录按钮，再要求首件已发出、H101 实得 401、H027 返回匿名、仅有一次上传、过期事件一次、工作台撤下。D 的 12 份报告都到了 `W16-214`，但只留下 `registry_fixture.mjs:35` 的复合断言失败，已完成断言为空。无法确定哪一项先失败，也不能据登录按钮推断 H027 内容。

`11dbc81f` 引入[逐件目录核对](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/features/composer/projectFileUpload.ts#L112-L137)。`useAttachments.ts:27–35` 传入目录读取器，`adapters/v2/commands.ts:98–110` 先用 H086 读取目录，再由上传函数发 H101。`adapters/http/client.ts:218–219,302` 中两条 401 路径都能派发通用过期事件。其他后台读取也可能先遇到 401。历史断言把过期时点放在这次新增读取之前，无法保证触及上传响应。

### 相邻场景与原生次数

| 010 C、D 各自结果 | 实测边界 |
| --- | --- |
| `limits` 各 6/6 吻合 | 核对部署限制和页面拒绝，要求超限文件不发 H101。不能补证 401。 |
| `button`、`enter` 各 6 例，各组共 12 例首败及复验仍失败 | `upload_receipt_pair.mjs:152` 同时检查请求、旧 Rust 占位响应和上传进度。归档阶段名为 `login`，实际断言位于开始发送文字前，不能直接认定登录失败。 |
| `malformed` 各 6 例首败及复验仍失败 | `FE6.Rust.upload.blocked` 要求旧 422 占位响应。当前另有 [201 实际落点](upload-destination.md)证据，不能代替这些中断场次的 HTTP 记录。 |

C 的过期场已完成 H101 一次且返回 401、H027 匿名、一次事件、未派发第二件、工作台撤下和 `FE3.account.scope`。`single_target.py:27–35` 之后的 `ProjectReceipt.verify` 要求无新文件，`delivery_pair.py:75–95` 限定可用原生读取并核对 `turn/*` 写入为 0。没有单列每种读取的次数。D 断言中止，`runtime_pair.py:105–106` 后未到主机回查。D 的原生计数、文件落点及第二件均不能从原报告补记为零。

## 仅使用 010 D 页面的分支对照

[隔离驱动](../../../integration/expired_upload_probe.py)从 D 装配取页面摘要 `8e5be44789a1`，使用仓库现有的模拟工作台、合成响应和两个小文件。全程无产品服务、SSH 或原生进程。三内核各用 1360 × 840 桌面和 390 × 844 模拟触摸视口。文件由模拟选择器提供，操作使用浏览器点击，未验证真机触摸。

| 单独注入的条件 | 首轮场数 | 选件后实见的指定请求及响应 | H101 |
| --- | ---: | --- | --- |
| 工作台夹具在目录读取时过期 | 6 | H086 401 → H027 200，读回匿名 | 0 |
| 目录读取成功，上传响应 401 | 6 | H086 200 → H101 401 → H027 200，读回模拟匿名 | 1，仅首件 |

每场过期事件 1 次，登录可见、工作台 0 个，未观察到其他 401。`writes` 三项是模拟器的消息命令、交互和生命周期写入，全部为 0。观察到登录页出现且完成两次绘制为止。实际匿名状态由测试夹具提供，不能推断真实服务状态或长期重试行为。`nativeCounts` 留空。

首轮 Firefox、WebKit 各 4 项符合。Chromium 的 4 项界面与响应顺序符合，但附加同步调用栈未定位来源，`readSites=[[]]`、`matched=false`，程序退出 1。保留首轮。仅在 Chromium 追加异步父栈观察，4 场均定位到已核定的 `readProjectDirectory` 列偏移 33856，程序退出 0。诊断可能改变时序，未套用到其他内核，也未把原归档判为相同原因。

## 离线复核与隔离重放

在含 `39be40f2` 和三批固定 Git 对象的联调仓库根目录验证公开材料。无参命令不执行浏览器。私有原始流只能在保留原件的环境重新核对。

```bash
python3 -EsB -W error integration/expired_upload.py
python3 -EsB -W error -m unittest discover -s integration -p test_expired_upload.py
```

可选重放使用非特权离线虚拟环境 `LAB`、010 只读装配 `MATRIX`、只读历史前端归档根 `FE010` 和仓库外新建的 0700 目录 `OUT`。首轮保留非零状态。初版驱动 `c060cb0f` 后新增异步选项，默认页面脚本仍为 `34564dff`，新运行会记录实际驱动摘要。最后一条只接受与本次观察相同的结果，不吻合时保留新目录另行核对。

```bash
umask 077
"$LAB" -EsB -W error integration/expired_upload_probe.py "$MATRIX" "$OUT/first" || echo "保留首轮退出"
"$LAB" -EsB -W error integration/expired_upload_probe.py "$MATRIX" "$OUT/async" --async-callers
python3 -EsB -W error integration/expired_upload.py --archive "$FE010" \
    --first "$OUT/first" --async-callers "$OUT/async" --out "$OUT/review.json"
```
