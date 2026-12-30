# FE13.15c 前端与隔离 Python 专项对照

2026-12-30 · [逐次索引](frontend-fe13-pairs.tsv) · [前端进度](frontend.md) · [验收边界](frontend-fe13-acceptance.md) · [独立功能](frontend-fe13-coverage.md#fe13-frozen-independent)

两组均从同一提交准备独立实验目录，提交为 `0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b`。原版 A 与 Python 为 `315a1e8b986f4692015035fe19a591ed0c86f46a`，B 使用候选的 `rust-frontend`。临时用户、隔离目标、合成原生服务、文件和账号，桌面和模拟触摸。Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2。先导为每组 6 次双端接入、重放和完成同步，每组 90 项检查。随后运行下列专项，结果与历史回放、Web 套件、独立排序补测、生产包测试分开。

## 首次结果

| 专项 | A 获得预期 / 输入 | B 获得预期 / 输入 | 核对对象和限制 |
| --- | ---: | ---: | --- |
| plans | 12/24 | 24/24 | 阶段、上限、上报和超时各 6 组 |
| plan-refusal | 6/6 | 6/6 | 明确拒绝、旧清单与草稿、无新轮次 |
| goal-scope | 24/24 | 24/24 | 预览和详情、摘要变体、整台管理资格与局部授权 |
| layout、menus、preferences、peer-settings | 24/24 | 24/24 | 两组菜单顺序、布局、独立读回、设备变化和延迟 |
| prompts | 0/6 | 6/6 | A 四次直接提问断言失败，两次未过登录 |
| detached、receipt-guard | 0/12 | 12/12 | A 在 W17-086 未满足保护条件。部分答复为浏览器侧合成 |
| status-unavailable | 0/6 | 6/6 | W20-010 不再展示旧模型与额度，恢复后显示原值 |
| quota-navigation | 10/10 | 10/10 | 正文 6 组、Chromium 保持连接 2 组、Firefox 重连 2 组 |
| lifecycle | 12/12 | 12/12 | 批次往返与拒绝，仅合成数据 |
| binding-exit | 6/6 | 6/6 | 旧页手动退出与新页自动退出各自核对通道结束 |
| blank | 10/36 | 31/36 | F16-011 包括导航取消，详见下文 |
| **共同场景** | **104/166** | **161/166** | 两版均达预期 104，仅 B 达预期 57，仅 A 达预期 0，均未达预期 5 |
| paging | 未安排 | 4/6 | 首次失败停在迟到页复合断言 |
| binding、settings-focus、status | 未安排 | 23/24 | 绑定、设置焦点、模型与额度状态 |
| upload-expiry | 未安排 | 24/24 | 预检与原件传输 401 分开 |
| upload-catalog | 未安排 | 114/147 | 33 次目录错投 |
| **首轮合计** | **104/166** | **326/367** | 共 533 次，430 次获得预期，103 次未获得预期。未安排不算失败 |

双端登录和原生模拟进程各自独立。共同场景按命令、内核和视口配对，只有 `binding-exit` 按各版实际入口配对，保留 `manual` 和 `automatic`。这些统计按场景计数，不能换算成 F 或 W 通过率。记录中一次失败可能阻断多条后续断言。

### 本轮计划与回执

- [阶段及换轮](../../scripts/frontend_acceptance/fe11_plan_pair.mjs#L28)覆盖第三项唯一高亮、摘要展开和收起、保留上次确认、独立折叠与 500 项。两组阶段和[限制](../../scripts/frontend_acceptance/fe13_limits_pair.mjs)各 6/6。检查 100、101、499、500、501，单项 4096、4097，合计 200000 和超限，空项、非法状态、恢复及重复上报。
- [上报](../../scripts/frontend_acceptance/fe11_report_pair.mjs#L179)和超时各 6 组。A 的 12 次均已通过生成方案、更新方案、W19-349.report，下一次追加后在第 172 行等待提交提示超时。保留最后完成的标签，不推断之前的方案或首份清单失败。B 核对重复内容只换 `planReportId`，取消不发消息，无效回复用 `planIssue` 提示且保留进度，收到新清单才替换。超时组实等 60 秒后读回原计划。
- [未决回执](../../scripts/frontend_acceptance/fe13_receipt_guard_pair.mjs#L169)确认读取失败时暂时撤下预览，禁止重发。恢复已核实的同一操作后，独立草稿与预览恢复，旧错误退场。其中明确拒绝一项只改写浏览器收到的 H068 副本，真实服务记录仍是未决。R52 的续页超时保留可见反馈，I039 的旧预检题和 W08-121 的静默要求另列。
- [额度导航](../../scripts/frontend_acceptance/fe13_quota_navigation_pair.mjs)中 Firefox 连接重建后的读数，A 桌面 / 窄屏为 30018 / 39915 ms，B 为 30072 / 30006 ms。不得据此推断断开连接时也应满足十秒内重读。历史冲突见 [I099](frontend-fe13-acceptance.md#fe13-quota-navigation)。

## P0 · I080 / INT-055

涉及 F11-023～025、F11-030、F13-010 与 W16-162、178、179、186。观察到的 33 次失败都核实了文件实际落点和内容。全部 147 次的额外文件数、原生新轮次数均为 0。正确预检和登录过期保护不解决检查后的变更。

| 目录条件与时点 | 获得预期 | 实际结果 |
| --- | ---: | --- |
| changed / stable | 36/36 | 已发布的目录变化能阻止上传，稳定时仅上传一次 |
| silent | 15/15 | 无广播，最后一次 H086 已看到新目录，未发 H101 |
| native | 12/12 | 原生目录变而服务缓存未变，H101 重读后返回 409，两处均无文件 |
| same / batch | 24/24 | 原目录中单件或两件内容正确，逐件核验 |
| late-same / transit-same | 27/27 | 回包晚到或请求已发，但目录未变，原目录收到原件 |
| late | 0/15 | 超限转存 6、直接选择 6、窄屏列表 3。末次 H086 已取得原目录，延后交付期间服务同步，H101 全部 201，原件写入新目录 |
| late-batch | 0/6 | 首件保留在原目录，第二次 H086 后同步新目录，第二件写入新目录，两件均为 201 |
| transit | 0/12 | 超限转存及直接选择各 6。浏览器已发出唯一请求，切换目录后原样交给服务，201 且原件写入新目录 |

[页面上传逻辑](../../rust-frontend/src/features/composer/projectFileUpload.ts#L116)逐件核对当前绑定与目录。[请求构造](../../rust-frontend/src/adapters/v2/commands.ts#L98)没有用户确认目录的版本条件。[Python 写入](../../backend/codex_rc/server/project_files.py#L162)核对的是接收请求时的目录与随后读到的原生目录。若两者已同时变化，服务无法从本次输入识别原来确认的位置。`transit` 与 `transit-same` 在派发前提供给页面的输入相同。再多一次页面预读仍有这个时序。

**交主线和后端决定契约。** 建议 H086 随确认目录提供可核对的版本，逐件 H101 绑定原选择。服务在写入和最终发布前核对同一身份、工作区、目标账号、连接代次、会话和目录版本。冲突时拒绝，不落入新目录，保留已完成件，要求重新选择，不自动重传。前端收到正式契约后再传入条件和显示冲突。没有修改后端或正式清单。

[晚到和批量旧题](../../scripts/frontend_acceptance/fe13_upload_catalog_pair.mjs#L375)还要求目标件零派发。以后服务拒绝已派发请求只能证明止损，旧题不能改记为通过。另保留[派发后切换](../../scripts/frontend_acceptance/fe13_upload_catalog_pair.mjs#L331)的 409、停止提示及零错投验收，补做写入中再次变更、主动取消、权限收回和重选成功。交联调按相同输入复核两后端。

## 首次失败与复测

B 的 41 个首败包括上述 33 次错投、4 次长延迟取消导航、4 个另有复测的场景。对照 `ba54348a` 已有的相同 280 个 B 输入，两版均取得预期 263，均失败 10，末版新增首败 4，前版失败而末版取得预期 3。后 3 个是 WebKit 950 ms 在途窄屏刷新、Firefox 窄屏额度重连和 Chromium 桌面传输过期。A 的 166 项结果分布不变。

- **终端绑定。** Chromium 窄屏切换账号的首次运行在 `login@73` 抛异常，检查数 0。原样重跑通过，重开后无旧实例。无足够材料判定首次登录异常原因。
- **续页。** Chromium、Firefox 窄屏首次仅通过首页，停在 [FE13.paging.late](../../scripts/frontend_acceptance/fe13_paging_pair.mjs#L76)。两项同版重跑均完成 6 项。另在独立副本按原顺序记录时长、请求数、绑定、回复、按钮、历史行和迟到行，三核各 4 次均通过。每次首个续页只有一笔，约 12 秒后释放，未纳入迟到行。未调整 11600～16500 ms 的原判据，首败究竟哪一项不满足仍未知。
- **空会话。** WebKit 窄屏 1800 ms 未扣留额度的首次刷新已取得历史，`F16-011.read` 处记录 1 个未分类脚本异常，只有 11 项浏览器检查。原样复测 1 次、另加计数 6 次分别通过 13 项浏览器和 4 项服务检查。没有证据说明这次异常来自额度或旧页面。另在两个视口分别暂扣成功响应头或正文，取消第一次导航再重载。B 在 950、1800、4000 ms 共 12/12，5400 ms 四次均在历史回读后止于 `FE3.account.scope`，每次有 5 个取消导航阶段的异常，零受阻写入，超过现有 5 秒退避。保留 I056。
- [无 RC 页面的小实验](../../rust-frontend/scripts/probe-reload-fetch.mjs)中 WebKit 导航期间 4 次主动读取均能捕获拒绝且出现页面异常，服务收到 0 次该读取，窗口异常、未处理 Promise 均为 0。WebKit 另 8 次和 Chromium 12 次未出现该组合。此现象无法归因到上述 1800 ms 的窗口异常，亦不代替真实设备复验。

## 逐次复核

`frontend-fe13-pairs.tsv` 共 537 行数据，SHA-256 为 `34e8bbe67ba0be0058d57e42f51a8d1c783a35cb1975bd8b0c8f39a7781b1177`。`attempt=1` 为首次，`2` 为 4 次原样复测，额外诊断未写入。`outcome=observed` 需进程和用例均成功，且末尾实验目录记录与指定构建匹配。失败作业可能没有尾记录，核对运行前后的实验目录及该份回执的资源摘要，失败项不计通过。`failed` 为最后阶段和行号，有时指向共用检查函数。`checkLabels`、`serviceLabels` 保留同一运行内的顺序与重复，包含对照和中间步骤。`terminal.closed` 汇总通道退出断言。`rawSha256` 标识私有合成运行原件，不公开原始日志或账号数据。

最后九个业务列只适用于上传目录组。`directoryTrace` 按序列出 H086 见到的目录，`cached` 表示原生目录和服务缓存当时是否一致，`na` 为该变体不记录。`beforeDelivery` 是延迟交付前已派发的文件数。`uploadStatus` 按序列出 H101 状态。`original`、`replacement`、`extra`、`turns`、`complete` 为旧目录、新目录、额外文件、新轮次及内容核验通过的文件数。非适用字段用 `-`。所有 147 个合法组合均核对内核、视口、夹具参数、内容摘要、落点和调用状态。第一版汇总器误把 `cached` 要求为全部真，修正为已发布变更不记、原生未同步为假、其他为真后逐条核对。原始断言与任务退出未改。

按[实验目录说明](frontend-fe13-acceptance.md#复现入口)以完整提交准备两组。下例只读取已归档参数，重跑一组明确列出的输入。把 `--case transit` 换成表内其他参数可核对对应行，浏览器和视口均须与该行匹配。真实等待、重试与系统调度会影响时序结果。

~~~bash
set -euo pipefail
umask 077
mkdir -p .local
dst=$(mktemp -d "$PWD/.local/fe13-checks-XXXXXXXX")
p=scripts/frontend_acceptance/fe13_lab.py
.venv/bin/python -B "$p" --lab "$dst/B" prepare --frontend rust \
  --commit 0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b
result=0
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B "$p" --lab "$dst/B" \
  upload-catalog --case transit || result=$?
printf 'transit exit %s\n' "$result"
exit "$result"
~~~

本次此项预期观察到非零退出。复核统计可在仓库根部运行以下只读检查。

~~~python
import csv
from collections import Counter
from hashlib import sha256
from pathlib import Path

p = Path('docs/progress/frontend-fe13-pairs.tsv')
assert sha256(p.read_bytes()).hexdigest() == '34e8bbe67ba0be0058d57e42f51a8d1c783a35cb1975bd8b0c8f39a7781b1177'
with p.open() as source:
    rows = list(csv.DictReader(source, delimiter='\t'))
first = [r for r in rows if r['attempt'] == '1']
assert len(first) == 533 and len(rows) == 537
print(Counter((r['group'], r['outcome']) for r in first))
uploads = [r for r in first if r['arguments'].startswith('upload-catalog ')]
assert len(uploads) == 147
assert all(int(r['extra']) == int(r['turns']) == 0 for r in uploads)
assert all(int(r['complete']) == int(r['original']) + int(r['replacement']) for r in uploads)
print(Counter(r['arguments'].split()[2] for r in uploads if int(r['replacement'])))
~~~

<a id="fe13-stopped-pairs"></a>

## FE13.16 · 修订候选已结束的专项

`5cc8be9c91411479e6b0c547964b2a0d14447521` 对照原版与新版前端，原版及 Python 仍为 `315a1e8b`。按所有者要求停止重复测试。只从已有回执复算，保留原版与新版实际不同的分母，不把未到达项当作成功、失败或功能缺失。

[本次专项表](frontend-fe13-pairs-5cc8.tsv)沿用前表格式。A 有 106 个结束并有报告的输入，取得原预期 79 个。B 有 149 个，取得原预期 137 个。只计已结束的首轮。另列[协同专项](frontend-fe13-collab.md#fe13-collab-5cc8)、[历史回放](frontend-fe13-evidence/README.md)与打包检查。禁止将这些批次相加计算覆盖率。每行的标签只代表执行到的位置，部分失败没有候选与来源的末尾确认，保留底层报告摘要。

### I080 · INT-055 · 上传实际目的地

B 组本次已完成 51 次目录检查，Chromium 49 次，Firefox 2 次。其中 40 次符合预期，[第 206～212 行](frontend-fe13-pairs-5cc8.tsv#L206)和[第 237～240 行](frontend-fe13-pairs-5cc8.tsv#L237)共 11 次实际错投，均为 Chromium。另有两次 Firefox 输入中止，一次已有部分材料，一次尚无报告，两次均从结果剔除。前文 `0c923c75` 的 33/147 是另一版的独立统计，不能拿本次 11/51 与之相加或按比例判断改善。

| 失败时点 | 实测 | 直接证据 |
| --- | ---: | --- |
| 已按原目录读到 H086，回包到页面之前目标切换工作目录 | 5 | H101 为 201。原位置 0，新位置 1。含一条手机列表上方确认路径 |
| 首件成功，第二件 H086 延迟交付 | 2 | H101 分别为 201、201。第一件留在原位置，第二件落到新位置 |
| H101 已经派发，服务接收前工作目录切换 | 4 | H101 为 201。原位置 0，新位置 1 |

[合成目录检查](../../scripts/frontend_acceptance/fe13_upload_catalog_pair.py#L95)核实文件内容、完整数量与实际落点。51 次均无多余文件、无新轮次。对应 F11-023～025、F11-030、F13-010，W16-162、178、179、186、238。W16-238 的本次[第 207 行](frontend-fe13-pairs-5cc8.tsv#L207)走的是[目录迟到反例](../../scripts/frontend_acceptance/fe13_upload_catalog_pair.mjs#L385)，在 `FE13.upload.late` 停止，同目录成功分支的 W16-238 标签没有执行。关联它的依据是清单明确规定的禁止跨目录转存，以及实际文件落点。

[浏览器](../../rust-frontend/src/features/composer/projectFileUpload.ts#L121)在每件上传前重新检查待核对状态、会话、可用性与 H086。[上传适配](../../rust-frontend/src/adapters/v2/commands.ts#L102)和[当前 Python 接口](../../backend/codex_rc/server/project_files.py#L162)没有把用户看到的目录条件随 H101 传到服务。若目录已在查询响应之后改变，多一次查询仍有最后一个空窗。

**需要主线确认的接口语义**　应由 H086 给出身份、目标、代次、会话和已确认目录范围内可验证的条件，H101 携带该条件。具体字段名和拒绝回包由主线统一维护。两端服务接收上传和最终发布前都要核对。发生冲突时不能在新目录产生文件，不自动重发，不继续整批。前端应清楚列出已完成件数与未完成项，重读目录并要求用户重新确认。验收覆盖两种单件时序、第二件、列表转存、同目录延迟、切换后恢复、发布前改变和授权失效，核对服务回执、两处实际文件、内容、命令和轮次计数。不得通过浏览器代写未定义的字段或关闭上传入口解决。

### I099 · W20-052、057、059、061

B 有一条额外失败，见[第 179 行](frontend-fe13-pairs-5cc8.tsv#L179)。Firefox 桌面在实时连接中断重连的分支，出现一次关闭、两次建立、一次额度读取中止、两次服务读取、一次原生读取。首请求后 29,503 ms 的中途断言通过。随后两次 [Playwright 请求通知](../../scripts/frontend_acceptance/fe13_quota_navigation_pair.mjs#L13)间隔为 29,954 ms，未达到组合断言的 30,000 ms 下限，仍按失败记录。

[页面限流](../../rust-frontend/src/features/usage/useUsage.ts#L51)以写入 `attemptedAt` 时的页面时钟计时，控制端以收到通知的时刻计时。这两个时刻在本次未成对记录，无法断定页面提前发起或仅为通知延迟。修订候选打包时的固定时钟检查已通过。下次真实联调可在同一份记录中同时保留页面发起、服务收到及控制端获知的相对时刻，并分别验证同一次读取内部退避与重连后的新读取。仍要求新读取的发起间隔至少 30 秒。
