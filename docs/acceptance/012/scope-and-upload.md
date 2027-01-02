# 012 · 同号会话的目标切换与工程上传落点

**[INT-055](../../issues/INT-055.md) 仍阻塞放行。** 012 的新版 Web 配 Python 和 Rust 都能在最后一次读取取得旧目录后，将选好的原件写入刚切换的新目录。页面显示成功，实际落点与选择时不符。目录变化已经被页面看见时，两组都能要求重选。

[四方提交](../../../integration/batches/012.json) · [增量构建](increment.json) · [目标与上传原脚本结果](scope-and-upload.json) · [独立选择器回执](upload-destination.json) · [011 同输入记录](../011/upload-destination.md)

前端 `661cc2c3`，主线 `315a1e8b`，后端 `cae2643a`，联调构建 `60afe26b`。B、D 均加载 281 个文件的新版 Web，摘要前缀 `dfe823d37b16`。B 从主线 Python 源码启动，D 仅使用同批 Rust 单文件 `5b1811d2212a…`。A、C 未在此增量构建。Linux 隔离回环，每次操作独立创建临时目标、账号、状态、SSH 和 App Server，浏览器不接触外部服务。

| 专项 | 首轮通过 / 执行 | 其余首轮结果 |
| --- | ---: | --- |
| B 跨目标 | 24 / 24 | 无 |
| B 工程选择器及确认时变更 | 60 / 78 | 18 场错写 |
| B 超限及列表转存 | 54 / 69 | 15 场错写 |
| B、D 独立落点比较 | 9 / 12 | 1 场错写、1 场读取次序未证实、1 场超时 |
| 合计 | 147 / 183 | 36 场单独复验 |

**36 场复验中，35 场确认错写，1 场仍多读了一次控制。** 其中 33 场来自前端原脚本，2 场来自独立选择器。这些是两种夹具对同一个问题的观察，不代表 35 个独立缺陷。所有首轮与复验结果均分列。

## 跨目标的会话与草稿

**B 组首轮 24/24 通过。** 方案预览、直接详情各跑两种 H045 展示条件，每种都通过三内核、两视口的 6 场检查。24 场原生目标读取合计 72 次，两台目标恢复合计 48 次，没有目标或设置写入、交互答复或启动轮次。没有用这一结果替代其他版本、Rust 服务或仅取消启动资格的检查。

关联 [F04-007](../../product-inventory/features/F04.md#f04-007)、[F18-003](../../product-inventory/features/F18.md#f18-003)、[W19-022](../../product-inventory/interactions/W19.md#w19-022)。[目标脚本](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/scripts/frontend_acceptance/fe13_goal_scope_pair.mjs#L181-L303)在两台独立目标使用相同原生会话编号。先在第一台编辑方案及聊天草稿，再让浏览器看到第一台已不可管理，检查旧弹窗、会话行、页面定位和旧稿均清退。打开第二台只显示第二台的方案。恢复第一台后，分别重进方案预览或直接打开目标详情。

- `flag` 只改变用户界面读取的可管理标志。`summary` 同时显示为离线只读、未验证，核查摘要无详情入口、点击不访问该目标，另一台仍可查看详情。两种输入都只在浏览器读取 H045 时投影，实际账号权限和两台服务保持不变。不能替代真实授权变更或 H048 服务验证。
- 逐次核对 H088 的目标、会话、连接代次和读取顺序。仅在[服务后置检查](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/scripts/frontend_acceptance/fe13_goal_scope_pair.py#L22-L46)通过时，才确认每台各 1 次 `thread/resume`、第一台 2 次及第二台 1 次 `thread/goal/get`，无目标、设置、交互或轮次写入。页面允许登录、已读和阅读定位更新。

## 目录变化发生在哪一步

[页面断言](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/scripts/frontend_acceptance/fe13_upload_catalog_pair.mjs#L164-L414)对照[合成 SFTP 文件](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/scripts/frontend_acceptance/fe13_upload_catalog_pair.py#L49-L137)。固定同一有权用户、目标、连接代次、空闲会话。H086 为控制读取，H101 为工程上传。保留原件字节数及回执核验，不发布文件内容。

| 原脚本分组 | 发起动作 | 覆盖 |
| --- | --- | --- |
| `select` | 直接选择文件 11 种，超限提交后才交付目录更新 2 种 | [W16-162、163](../../product-inventory/interactions/W16-02.md#w16-162)、[W16-186](../../product-inventory/interactions/W16-02.md#w16-186)及确认期间变化 |
| `offer` | 超限弹窗转存 10 种，窄屏列表上方确认 3 种 | [W16-178、179](../../product-inventory/interactions/W16-02.md#w16-178)、[W16-237、238](../../product-inventory/interactions/W16-03.md#w16-237) |
| `directory` | [原选择器](../../../integration/upload_destination_pair.mjs)与[补充动作](../../../integration/upload_destination_extra.mjs) | B、D 各 6 项，含 [W16-191](../../product-inventory/interactions/W16-02.md#w16-191) 取消，按 011 相同输入和判定 |

前两个分组仅 B。覆盖 Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2 的桌面 1360 × 840 和模拟触摸 390 × 844。`list` 只接受窄屏，脚本从列表调宽页面选件，收窄后再确认，随后调宽查看结果。独立 `directory` 仅 Chromium 桌面，D 没有 Python 专属场景。模拟视口不能代替真机。

- `changed` 和 `stable` 在旧 H086 挂起时分别发布新目录、相同目录。`silent` 由服务扫描先识别新目录，页面没有收到目录公告。`native` 仅原生目录改变，服务缓存仍旧，期望服务重查并返回 409。
- `late` 延迟向页面交付已取得的旧 H086，再等服务同步新目录。`late-batch` 在第一件已写入、第二件最后一次检查时这样做。`transit` 等浏览器已经发出 H101 后再同步新目录，原请求随后到达服务。这三个窗口必须分别核查。
- `same`、`batch`、`late-same`、`transit-same` 保持目录不变，验证正常上传。各次文件均按用户选件核对。原脚本失败时可能已取得一次落盘计数，只有 `native=true` 才完成全部服务后置断言。缺少文件计数时不能当作目录为空。

### B 组上传原脚本

147 场首轮共收到 120 次 H101 成功回执和 12 次冲突。120 个原件均完整，87 件落在原目录，33 件落在更改后的目录。各场在检查文件时记录的原生轮次操作均为 0。失败的 33 场在浏览器断言前已完成第一次文件核对，未进入 Python 的最终复查。

| 输入 | 首轮 | H101 与文件 |
| --- | ---: | --- |
| `stable`、`same`、`batch`、`late-same`、`transit-same` | 69 通过 | 81 次 201，81 件均落原目录 |
| `native` | 12 通过 | 各一次 409，两目录均无文件 |
| `changed`、`silent` | 33 通过 | 已看到新目录或读到新控制，未发送 H101 |
| `late` | 15 失败 | 直接选件 6 场、超限转存 6 场、列表确认 3 场。每场均有一个旧目录 H086，H101 返回 201，新目录一件 |
| `transit` | 12 失败 | 直接选件、超限转存各 6 场。浏览器已发出 H101，服务同步新目录后收到原请求，返回 201，新目录一件 |
| `late-batch` | 6 失败 | 第一件已成功，第二次 H086 仍为旧目录。两次 201，原目录与新目录各一件 |

以上 33 场失败按原条件逐场独立复验，15 场 `late`、12 场 `transit`、6 场 `late-batch` 再次出现相同的请求顺序、回执与文件落点。复验另计 39 次 201，原目录 6 件、新目录 33 件。列表中的 3 场错写都已通过 W16-237 的保留弹窗检查，随后失败于 `FE13.upload.late`。目录保持不变时三内核均通过 W16-238。批次中的第二次检查拿到旧目录才有上述分散写入，下面独立的跨件用例在第二次核对前就已换目录。

### 独立选择器与落点

12 个首轮中 9 个通过，1 个错写，1 个未证实读取顺序，1 个未得到完整观察。3 个未通过项均独立原样复测。每次测试只涉及同一合成用户拥有的两个临时目录。

| 动作 | B · Python | D · Rust |
| --- | --- | --- |
| 目录稳定，两件 | 逐件先读再写，各返回 201，两件均在原目录 | 首轮和复验都在第一件写入前读两次，合计三读两写。两件均在原目录，逐件一次读取的严格顺序未证实 |
| 目录变化已显示 | 提示重选，未发送 H101 | 同 B |
| 最后一次读取仍旧 | 首轮和复验均为一次旧 H086、一次 H101 201，新目录完整原件 1，原目录 0 | 首轮放行旧响应后[等待结果提示超时](../../../integration/upload_destination_pair.mjs#L254-L255)，当时 H101 为 0，未完成回查。复验与 B 相同，确认错写 |
| 超限等待确认 | 禁用转存，取消可用，无上传 | 同 B |
| 核对时取消 | 显示已取消，无上传 | 同 B |
| 首件已存，第二次核对前换目录 | 首件原目录 201，第二件读到新目录并停止 | 同 B |

14 次完成观察的场次均保留聊天草稿，每次恢复当前会话 1 次，未新建会话、启动、追加、中断或答复。D 首轮超时场次保留观察中断时的计数，不以复验补齐。

### 判读限制

[项目上传前端](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/rust-frontend/src/features/composer/projectFileUpload.ts#L82-L139)逐件比对工作目录。[发送 H101 时](https://github.com/wanguo99/codex-rc/blob/661cc2c35f9254f238f192d783f79c7619d3e144/rust-frontend/src/adapters/v2/commands.ts#L98-L111)只附带连接代次，未传递选件时的目录依据。[Python](https://github.com/wanguo99/codex-rc/blob/315a1e8b986f4692015035fe19a591ed0c86f46a/backend/codex_rc/server/project_files.py#L186-L218)和 [Rust](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs#L148-L182)均在服务处理上传时取得当前目录。若此时服务缓存和原生目录已经一致地换到新位置，服务无法仅据这些字段判断用户选择的是原目录。协议问题见 [INT-055](../../issues/INT-055.md)。

用 [INT-054](../../issues/INT-054.md)区分已经可见的变化。多一次 H086 的计数单独保留，[INT-056](../../issues/INT-056.md)表明会话刷新和目录核对使用同一路径。仅凭这份请求序列无法认定具体调用者。原脚本 `marker` 可能是上个成功检查，`line=35` 对应通用断言。必须同时看已完成断言、请求、回执及文件，不能按标记名称推断失败原因。

## 复算

[执行器](../../../integration/scope_012.py)按固定提交复核原始脚本和配对组。012 的共享浏览器夹具相对 011 只追加了 `escapeURL` 导出，使用新摘要校验，不替换既有脚本。每场独立断网并保留断言、时限、退出码及日志摘要。[校验器](../../../integration/scope_012_results.py)逐场核对原始断言顺序与行号、服务回执、浏览器内核、视口以及压缩和未压缩资源摘要。首轮及逐项复验在各自 `first` 和 `retry` 中，观察进程退出 0 时仍需检查写入位置。

在联调仓库根目录，使用同版 Python 环境和已有的四方 Git 对象。以下只检查已发布的版本、去敏计数、顺序与判定，不启动产品。

```bash
python -EsB -W error -m unittest discover -s integration -p test_scope_012.py
python -EsB integration/scope_012_results.py upload-destination
python -EsB integration/scope_012_results.py scope-and-upload
```

原件完整复算需要对应 012 的私有矩阵及这轮私有结果根目录，分别传入 `--matrix "$matrix" --root "$space"`。新实验需另建仓库外私有目录并使用[已核验隔离环境](../../../integration/README.md)。每次先运行 `python -EsB integration/scope_012.py "$lane" "$matrix" "$space/$lane"`，其中 `directory` 对应 `upload-destination`，`scope`、`select`、`offer` 对应 `scope-and-upload`。完整执行一组后用对应校验器加私有参数和 `--retry "$lane"` 取需复验的标签。仅在列表非空时另起 `"$space/$lane-retry"` 并向执行器传 `--retry` 和原序标签。新实验保留独立结果，不替换已发布的时间和摘要。
