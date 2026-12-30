# 010 · 工程上传目录变化的独立复验

[四组来源](../../../integration/batches/010.json) · [构建摘要](matrix.json) · [上游问题与对应交互](../../comparison/010/upload-delta.md) · [选择器回执](upload-destination.json) · [转存、多件与取消](upload-destination-extra.json)

**INT-055 仍阻止放行。** 页面最后一次读取控制信息时目录仍旧，服务随后换目录。新版 B 与 D 都可能把选好的文件存到新目录，返回 201。若页面在上传前已看到目录变化，B 与 D 及时拦住了单件上传，INT-054 这一输入的修复得到独立验证。原版 A 与 C 两种时序都有实际错落。

## 首轮记录

[直接选择](../../../integration/upload_destination_pair.mjs#L184-L295)对每组分别运行三内核、双视口、三种时序。桌面为 1360 × 840，模拟触摸为 390 × 844。首批 Chromium 桌面 12 项与另外 60 项合为 72 项首轮，分列在 `attempts[0]` 和 `attempts[1]`。下表每格分母为 6。

| 页面和服务 | 目录稳定，原目录两件完整 | INT-054 · I079，页面先看到变化 | INT-055 · I080，页面尚未看到变化 |
| --- | --- | --- | --- |
| A 原版、Python | 6，严格次序 6 | 6 次 201 写入新目录 | 6 次 201 写入新目录 |
| B 新版、Python | 6，严格次序 6 | 6 次提示重选，H101 为 0 | 5 次 201 写入新目录，1 次页面超时 |
| C 原版、Rust | 6，严格次序 3 | 6 次 201 写入新目录 | 6 次 201 写入新目录 |
| D 新版、Rust | 6，严格次序 3 | 6 次提示重选，H101 为 0 | 6 次 201 写入新目录 |

- 稳定时有 48 个有效 201，原目录文件名、字节与输入逐项吻合，新目录为空。严格次序要求 A/C 两次写、B/D 两次逐件读写，观察期间没有其他 H086。C/D 的 Chromium 双视口和 Firefox 模拟触摸各 1 次额外读取。这 6 项保留 `unconfirmed`，仅证实落点，不从读取次数推断触发源。
- 错落的 35 项各有一个 201，原目录空，新目录收到同名同字节单件。B/D 的 11 项不可见变化均只记录到旧 H086 和 H101，没有第二次页面控制读取。B/D 的 12 项可见变化均保留草稿，未发送 H101，两个目录均为空。
- B 的 Firefox 模拟触摸 `late` 首轮止于[等待终态提示](../../../integration/upload_destination_pair.mjs#L255)。旧 H086 已延迟并释放各 1 次，延迟 2 个事件、3 个读取，当时 H101 为 0。服务观察到目录变化，浏览器未完成收尾，记 `unobserved`，不能按正确拦截计算。

## 相同请求的时序

1. 各场建立一个新合成用户、一台自建回环 SSH 目标和一个空闲会话。两个目录都在同一用户的临时 SFTP 树下。A/B 用主线 `315a1e8b` Python 源码，C/D 用 `cae2643a` Rust 单文件，均加载本批编译页面。新版页面为 `7b73c57c`。批次、实际页面清单与压缩资源摘要按组匹配，C/D 不能切换服务。
2. 在原目录填草稿、点击“上传到工程目录”。`stable` 直接选两件。`visible` 和 `late` 只选一件。新版在选件后逐件调用 H086，试验[暂缓交付真实旧响应](../../../integration/upload_destination_pair.mjs#L95-L151)。原版没有相同的写前控制步骤，试验在选择器打开后、提交选件前切换目录。两个原版结果只代表选择器原流程。
3. 在同一目标、连接代次、会话和空闲状态下切换合成工作目录。[独立读取](../../../integration/upload_destination_probe.py#L62-L107)核对切换前后实际 H086，结果不交给页面。`visible` 等待页面标题与会话目录都更新后才继续。`late` 暂缓交付后续目录读取及通知，确认页面尚未看到变化，再交付旧读数或提交原版选件。这里控制的是回调交付时间，没有生成控制响应或替换文件。
4. 对比[选件、请求、真实回执和草稿](../../../integration/upload_destination_pair.mjs#L253-L295)及[两目录文件数和逐字节核对](../../../integration/upload_destination_probe.py#L17-L35)。完成核对的场景均恢复原会话 1 次，无新增会话、启动、追加指令、中断或答复。`pendingReads` 是独立观察者在生效前读到旧值的次数，`previousReads/currentReads` 为已确认的旧值与新值，均不计入页面控制请求序列。页面 `sequence` 按观察到的控制响应和发送文件记录，不代表服务端请求到达顺序。

## 独立复验与背景读取

[原输入回执](upload-destination.json)第 3 段为 Chromium 桌面 12 项重放。四组的双件落点、页面已看到变化与未收到变化时的结果均和首轮一致。严格次序仅 A 的稳定双件满足，B/C/D 各多一次 H086。第 4 段仅 B 的 Firefox 模拟触摸 `late`，同一等待点再次超时，暂缓了 1 个事件、4 个读取，未发 H101。两次都保留原结论。

[独立诊断](upload-destination-reads.json)仅对该 B 视口补充计数。原生 `change` 用于标记选件，在同一同步调用内随后出现操作列表读取时单独标记 H086。该组合可在[常规命令检查](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/rust-frontend/src/adapters/v2/commands.ts#L113-L122)出现。单独一次读取不能仅凭请求路径确定调用者。[计数脚本](../../../integration/upload_destination_reads.mjs)未修改计时器、请求或响应。三项分别新建隔离环境。

| 诊断 | 选择器开启并开始观察前的 H086 | 选件后的 H086 | 结果 |
| --- | --- | --- | --- |
| `first`，沿用原来暂停第一份旧响应的条件 | 2 | 1，暂缓并交付一次 | H101 201，原件写入新目录 |
| `stable`，稳定双件，未延缓 | 2 | 2 | H101 201 两次，两件都在原目录 |
| `standalone`，仅选件后无同次操作列表读取的旧响应 | 2 | 1，暂缓并交付一次 | H101 201，原件写入新目录 |

两条晚变诊断各暂缓 1 个事件、0 个读取，未见与操作列表同步发起的 H086。这补足了该视口的实际错写证据。**诊断没有重现两次超时，无法认定由后台读取导致。** 单独保留模拟测试的额外读取断言 INT-056。本次直接操作了本批页面和服务，无法代替模拟接口的调用次数判断。

[诊断首次启动失败](upload-destination-pilot.json)也保留。三个受控脚本最初未按[原夹具的文件名规则](https://github.com/wanguo99/codex-rc/blob/7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f/scripts/frontend_acceptance/registry_fixture.mjs#L27-L36)加 `_pair.mjs`，均停在夹具第 34 行，尚未打开选择器。重放时只修正诊断文件名及其调用引用。[复算工具](../../../integration/upload_destination_reads.py)校验投影脚本去除命名差异后的摘要。未修改上游夹具和原始超时。

## 超限转存、取消与多件

[补充 16 项和独立复验 1 项](upload-destination-extra.json)仅用 Chromium 桌面。每格按同一个公开入口实际操作，未开放原版不存在的写前核对流程。

| 条件 | A、C 原版 | B、D 新版 |
| --- | --- | --- |
| `offer` 添加 1,048,577 字节文本，弹窗列出原目录和原件，确认转存 | 各 1 次 201，原目录同字节原件 | 各 1 次 201，原目录同字节原件 |
| `waiting` 弹窗尚未确认，目录已在页面更新 | A 一度启用、C 禁用。均直接点取消，未转存 | 均禁用转存，可点取消，零写入 |
| `confirmed` 主动确认后，写前控制响应尚未交付时目录变化 | 无对应的逐件核对步骤 | 两组都提示重选，H101 为 0 |
| `cancel` 已在核对目录，用户点进度区取消 | 无对应的逐件核对步骤 | 两组都显示已取消，H101 为 0，草稿未丢失 |
| `between` 第一件已有真实 201 且原目录字节核对完成，此后切换目录 | 两组都继续发 H101，第二件收到 201，两个目录各有对应原件 | B 在 H086 读到变化后提示重选。D 首轮等待终态时超时，复验与 B 一致 |

多件场景[暂缓第一件的成功回调](../../../integration/upload_destination_extra.mjs#L1-L27)，随后交付原事件，允许下一次控制读取，其他目录通知暂缓。D 首轮在投影脚本第 290 行等待终态时，已观察 1 次 H101，原目录 1 件完整、新目录空，另有 1 个暂缓事件、3 个暂缓读取，未完成最终核验。D 独立重放仅发送一次 H101，读取次序为旧控制、第一件上传、新控制，提示重选，原目录保留第一件，新目录仍空。未把复验并入首轮。

### 延后新控制响应的确认按钮

[原版 A/C](upload-destination-offers.json)与[新版 B/D](upload-destination-offer-controls.json)均用同一份[确认动作](../../../integration/upload_destination_offers.mjs)。初始弹窗列出原目录，确认按钮可用。切换后先验证页面标题和会话目录已更新，弹窗仍列出原目录。只有实际可用的按钮才尝试正常点击。确认与取消按真实点击事件计数。

| 条件 | 组 | 确认是否可用 | 点击确认 / 取消 | H101 与最终落点 |
| --- | --- | --- | --- | --- |
| 自然交付 | A、C | 均禁用 | 各 0 / 1 | 0，两个目录都空 |
| 暂缓新 H086 交给页面 | A、C | 均启用 | 各 1 / 0 | 各 1 次 201，原目录空，新目录有 1 个同字节的超限原件 |
| 同样暂缓新 H086 | B、D | 均禁用 | 各 0 / 1 | 0，两个目录都空 |

延缓输入每组都暂缓 1 次、释放 1 次，页面已先收到会话目录。`sequence` 中的 `new` 在响应尚未交给前端时即可被观察到。原版 [状态选取](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/workspace/SessionWorkspace.vue#L1669)优先使用控制记录，[弹窗](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/frontend/src/workspace/SessionWorkspace.vue#L3260-L3266)按该值判定。A 首轮启用与本次自然交付禁用说明观察时点会影响按钮状态。实际点击后的错写以延后交付的两组为据。

## 涉及范围和复验门槛

- F11-023 的 W16-160、162、163 和 F11-025 的 W16-186 只核对本次选件、上传和多件续传。F11-024、F13-010 的 W16-178、179 只核对超限转存。F11-026 的 W16-191 只覆盖写前取消。未验证 W16-192 手动重选、传输中取消、跨真实设备或实际远程存储。没有据此升级整条 W 的结论。
- **INT-054 · P0** 保留原版对照。前端 `11dbc81f` 已在本批 B/D 验证页面先获知变化的单件场景。合成回调不能证明所有实际时序。
- **INT-055 · P0** 需要主线先确定选件时目录依据、失配响应和旧客户端行为。现有 [H086、H101 与两种服务实现](../../comparison/010/upload-delta.md#源码核对)以接收上传时的目录为起点。即使服务在最终提交前再次核对同一目录，仍无法从现有请求知道选件时的目录。建议由控制响应提供可校验的目录标识，客户端在选件后保持原值，两服务在接收前和最终写入前核对。复验要求目录变化时拒绝写入、两处都不出现新文件、保留草稿并提示重选。已成功的前件不删除、不重送。稳定目录须保持双件准确。

## 复算与复验

在仓库根目录运行下列命令即可复算对应的每组、每个场景及首轮与复验。`--check` 只验证证据一致性。采集驱动退出 0 表示观察完成，结果工具生成带错落、未证实或未观察项的记录时返回 1。仅观察到正确落点仍不保证控制读取次数。

```bash
python3 -EsB integration/upload_destination_results.py --check docs/acceptance/010/upload-destination.json
python3 -EsB integration/upload_destination_extra_results.py 010 --check docs/acceptance/010/upload-destination-extra.json
python3 -EsB integration/upload_destination_reads.py review --check docs/acceptance/010/upload-destination-reads.json
python3 -EsB integration/upload_destination_offers.py review --check docs/acceptance/010/upload-destination-offers.json
python3 -EsB integration/upload_destination_offer_controls.py review --check docs/acceptance/010/upload-destination-offer-controls.json
python3 -EsB -m unittest discover -s integration -p 'test_upload_destination*.py'
```

独立重新采集需按[隔离说明](../../../integration/README.md)准备已核验的 010 矩阵、离线浏览器和虚拟环境。以下 `matrix` 指该矩阵，`space` 指仓库外新建的私有目录。每条命令单独执行，按轮次保留原回执。选择第二批时排除首批 12 项。单项复验只用于本批出现的中断，重新采集若有其他中断，应据实际列出全部未观察项。

```bash
umask 077
python -EsB integration/upload_destination.py "$matrix" "$space/first"
mapfile -t rest < <(python -EsB -c 'import sys; sys.path.insert(0,"integration"); import upload_destination_results as r; print(*r.MORE, sep="\n")')
python -EsB integration/upload_destination.py "$matrix" "$space/remaining" --profiles "${rest[@]}"
python -EsB integration/upload_destination.py "$matrix" "$space/confirm"
python -EsB integration/upload_destination.py "$matrix" "$space/retry1" --profiles B-firefox-touch-late
python -EsB integration/upload_destination_results.py --matrix "$matrix" --first "$space/first" --remaining "$space/remaining" --confirm "$space/confirm" --retry "$space/retry1"
python -EsB integration/upload_destination_extra.py 010 "$matrix" "$space/extra010"
python -EsB integration/upload_destination_extra.py 010 "$matrix" "$space/extra010-retry" --profiles D-chromium-desktop-between
python -EsB integration/upload_destination_extra_results.py 010 --matrix "$matrix" --first "$space/extra010" --retry "$space/extra010-retry"
for tool in reads offers offer_controls
do
    python -EsB "integration/upload_destination_${tool}.py" run "$matrix" "$space/$tool"
    python -EsB "integration/upload_destination_${tool}.py" review --folder "$space/$tool"
done
```
