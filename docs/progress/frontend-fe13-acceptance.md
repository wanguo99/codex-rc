# FE13.14 前端独立验收

2026-12-29 开始。本文区分代码冻结、实测记录和最终结论。阶段执行中，尚无整体通过结论。沿用[前端计划](frontend-fe13.md)与[独立联调约定](frontend-fe13-integration.md)。实际后端接入使用主线 Python、独立状态、临时用户和合成目标。未对个人会话、正式部署或共享后台执行操作。未做长稳、真机或真实业务验收。

## 候选与资源

- 主线和 Python 为 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，后端 Git 树 `9d6cf600fe3771035e6b68b950d2ee3e986f7b24`。`frontend/`、`backend/`、统一清单、OpenAPI 和事件契约与主线相同。
- 首轮 `43f2790e` 的反例引出两处产品修复。第二轮冻结 `c2a0663ed9b0a75517e4cadc01eaa92529438158`，目录 A、B 每份只包含一个前端。`3cfe44a2` 追加两份浏览器测试，`b6506492` 追加汇总工具，均未改产品源码。
- 以下摘要来自各自的 `fe13-source.json`。验证压缩内容按实际构建的公开资源检查。与[构建预算和性能测试](frontend-fe13-performance.md)的历史候选分列。

| 组合 | Web 目录 | 公开文件 | Brotli / gzip 各 | 文件清单 SHA-256 | 压缩资源 SHA-256 |
| --- | --- | ---: | ---: | --- | --- |
| A | `frontend` | 105 | 58 | `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2` | `aab0223265b174bab01565b0f6a4a8ec8abec70d67dd9875e4204fe99904f6b1` |
| B | `rust-frontend` | 113 | 81 | `01ccc9552e00071425c5f1a1be8aa2ebb27f563eca86b811125cf7c3d0f95193` | `587737af378ae70ba0ab581bf5b0720c21484bec1c69f7328a14e3937052bb01` |

两版生产构建、`typecheck`、`quality:types`、`format:check`、`test:auth-inventory`、`quality:budget` 通过。A 身份调用及引用 19 处，分布在 17 个位置。B 为 18 处，分布在 16 个位置。B `quality:architecture` 11/11，检查 417 个源码文件，适配器外直接导入请求为 0，`test:build-dependencies` 6/6。工作台传输 180,225 / 190,000 字节，含控制器 191,951 / 200,000，干净目录 3,307,193 / 3,400,000，非终端且不含任务原始字节 1,445,771 / 1,449,521，最后一项余量 3,750 字节。

## 首轮问题与复验

按 [问题记录](frontend-fe13-issues.jsonl) 与 [逐号验证](frontend-fe13-results.jsonl) 留存。以下数字均指具体入口的执行次数，不能直接加总为通过的功能或交互数。

| 问题 | 条件与观察 | 处理、证据和边界 |
| --- | --- | --- |
| FE13-I032 · P0 · W15-095、096、101，W16-002、009 | 同代次恢复时控制先就绪，偏好读取仍在途。文字禁用期间的附件变更能覆盖保留的旧稿。首轮浏览器用例还出现准备时点不稳定，改用工作台版本事件再次在旧实现观察到附件按钮错误放行。 | `c4ed0b24` 使内联附件和正文受相同恢复条件保护。原文字、文件和新增文件共存，工程上传入口可用。见[恢复用例](../../rust-frontend/tests/fe13/reliability-attachments.test.mjs)和[状态测试](../../rust-frontend/tests/session-list-store.mjs)。 |
| FE13-I033 · P1 · W22-115，W24-141、144 | 设置 GET、PUT 或保存失败读回途中重连，旧回复可能提前放行另一端已静音的会话。 | `c4ed0b24` 补一次新读取，核对前维持通知抑制，同号另一目标可通知。对应三例与 I032 状态用例在旧实现共 4 例失败，238 例通过。修复后会话列表 242/242、运行时 54/54，三核合成专项每核 10/10。没有实际系统通知投递结论。 |
| FE13-I034 · P2 · W09-109、110 | 历史独立挂载缺少新版父组件提供的拖动信号。 | `c2a0663e` 仅在需要时补充挂载参数。[原触摸用例](../web-feature-inventory/tests/auto-row-drag.test.mjs)三核均通过。350 毫秒、长按前移动 6/7 像素和防误点断言不变。 |
| FE13-I035 · P2 · W08-121 | 旧清单及[历史用例](../web-feature-inventory/tests/early-catalog.test.mjs)要求超时无提示。新版按 [FE12 R52](frontend-fe12.md)显示提示。 | 保留原失败，交主线核订。[新用例](../../rust-frontend/tests/fe13/reliability-catalog.test.mjs)保留 12 秒定时器，延后已成功的页响应，核对原目录、相同游标、显式重试、唯一新行、清除提示和零业务写入。 |
| FE13-I036 · P2 · W18-715 | [历史用例](../web-feature-inventory/tests/decisions-cards.test.mjs)第 655 行要求内嵌确认触发手动关闭事件。新版主动区分手动收起和自动退场。旧断言中止的后续两种等待态不能计入该次执行。 | [独立结果断言](../../rust-frontend/tests/fe13/interaction-revision.test.mjs)分别给出直接确认、等待确认、提交中回执。未决时输入与关闭禁用，按操作号确认后整组退出。同键新修订重新可用，旧答案未沿用，仅一次提交。保留旧断言失败。 |
| FE13-I023 · 截图门禁 | 冻结 B 的 `test:baseline-ui` 三核均在 `workspace-baseline.mjs:86` 超时，未产出完整报告。 | 已有编辑器时对应 W18-584、590，查不到编辑器时 W18-587 另有回落规则。见[视口实测](frontend-fe13-coverage.md)。无修改截图预期。 |

`3cfe44a2` 两个测试文件配冻结产品资源，Chromium、Firefox、WebKit 每核各 9/9。初写内嵌夹具时错将输入框定位成多行文本，另两例过早改变待查询的操作状态。核对实际元素并等到客户端发起指定操作号读取后才释放结果，再运行全组。保留原历史事件和静默断言。

## Python 对照与证据边界

- 先运行双客户端。A、B 每组在三核的桌面和模拟窄屏各 6/6，分别 90 个观察点，7 个不同的直接 W 号。验证同一运行中的会话、两设备订阅、待交互重现和处理后同步。对应 W18-272、631、647、660、764、765、768。服务为隔离 Python，目标与请求来自合成夹具。
- 第一批历史回放每组 106 个场景。`43f2790e` 下 A 96、B 102 符合原归档。B 的三个 `catalog_denied_pair` 早期超时停在第 133 行的三次 HTTP 响应计数，尚未验证界面，另有一例成员管理未完成。`c2a0663e` 同批 A 95、B 106 符合原归档。A 的差异在账号链接、管理目录、外观及附件。首次结果不被替换。
- 冻结候选[撤权回放](../../scripts/frontend_acceptance/catalog_denied_pair.mjs)三核双视口 A、B 均 6/6。H052、H080、H070 分别先后拒绝，前三台撤下行、输入、定位及待办，第四台同号会话仍保留原稿。未写消息。早期超时缺逐请求日志，无法断定实际原因。
- Python 并发测试 `test_lock_600ms_allows_heartbeat_and_second_target_read` 在容器 A、B 分别观测 1.72 秒和 1.20 秒，超过当轮阈值 0.45 秒。A 的 `test_known_account_offline_unknown_cannot_be_reviewed` 一次缺少 `state` 字段。相同 Python 工作副本单列复测，A 两例各 5/5、B 并发用例 5/5。原因尚未确认。安装离线包后依赖审计仍需外部服务，A 的两次审计未拿到 JSON。保留原记录和原检查要求。

## 复现入口

只在前端分支进行。命令使用仓库根目录的开发环境，两个 `--lab` 路径必须是全新私有目录。准备脚本从 Git 导出安装、构建和预算检查的独立副本，原版使用冻结主线。历史矩阵按原快照核验。

```bash
candidate=c2a0663ed9b0a75517e4cadc01eaa92529438158
probe=scripts/frontend_acceptance/fe13_lab.py
mkdir -p .local
for group in A B
do
  variant=origin
  if [ "$group" = B ]; then variant=rust; fi
  lab=".local/check-$group"
  .venv/bin/python -B "$probe" --lab "$lab" prepare --commit "$candidate" --frontend "$variant"
  .venv/bin/python -B "$probe" --lab "$lab" services --suite clients --jobs 1
  .venv/bin/python -B "$probe" --lab "$lab" verify
done
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B "$probe" --lab .local/check-B plans --case timeout --narrow
.venv/bin/python -B scripts/frontend_acceptance/fe13_replay.py --lab .local/check-B --commit "$candidate" --jobs 1 --shard 1/24
.venv/bin/python -B scripts/frontend_acceptance/fe13_mapping.py --check --candidate "$candidate" --results docs/progress/frontend-fe13-results.jsonl
```

- 每个内核分别指定 `PLAYWRIGHT_BROWSER=chromium`、`firefox`、`webkit`。工作计划场景为 `stages`、`limits`、`report`、`timeout`，另有 `menus`、`layout`，均分别运行桌面和 `--narrow`。浏览器历史使用 `browser --suite history --conditions --cases --jobs 1`，本轮按完整文件名使用 `--match` 分批。复验子集单列，首批次仍参与失败统计。
- [浏览器核验](../../scripts/frontend_acceptance/fe13_coverage.py)、[历史归档核验](../../scripts/frontend_acceptance/fe13_replay_audit.py)和[服务核验](../../scripts/frontend_acceptance/fe13_services_audit.py)按提交、来源、运行环境、断言与输出比对。[汇总脚本](../../scripts/frontend_acceptance/fe13_evidence.py)只生成观察索引，服务端反例、触发、派生证据和成功观察不互换。原始运行目录含临时环境细节，保留在私有目录。
- C、D 由独立联调会话按[联调方案](frontend-fe13-integration.md)执行。Rust 自报完成的条目不能计入本轮实测。

<a id="prompt-followup"></a>

## 双端编辑与控制重核

冻结 `8e7cf0ae7e8955437d7072395cfc7e6ebbdd407f`。A 仍取 `9b68fa97` 的前端，Python 和 A 的两项资源摘要同首轮。B 的 `rust-frontend` 树为 `ddf8741dd25e3e806093c7b2a0cf07e760fdcc8b`。113 个公开资源，Brotli 和 gzip 各 81 个，文件清单 SHA-256 为 `ade142d1c4fe3e9665cc5107662e2e682ecbf3ffd4f2921432535515ad784f2b`，压缩资源为 `aeb5840bc3b8247bfa0ea3e87e795b20d4ece990618da88c5219addefc692dc3`。`c834c2ca` 只增失配测试和入口，独立导出后两组树、资源清单、压缩摘要和矩阵均与本次冻结相同。

| 编号 | 原因和影响 | 修复与证据 |
| --- | --- | --- |
| FE13-I037 · P0 · W15-128、131、158、160、164、165 | 保存第一条提示词后，用户可在等待回执时输入第二条。成功回执或冲突读回确认第一条时，会把第二条一并清掉。 | `1f1b7e2a` 以当前表单和编辑代次判断可否清空与移焦。保留后续编辑、同文重输、输入法合成和取消后的焦点。[表单回归](../../rust-frontend/tests/fe13/prompt-save.test.mjs)在修复前 Chromium 仅 1/7，通过修复和关联回归后三核每核 17/17，其中 7 条直接针对本问题。 |
| FE13-I038 · P2 · W15-128～132 | 写入回执的顺序和修订未核对，自动读回时就绪监听器能启动另一写入。错误 200 和同步监听器均为模拟条件。 | `1f1b7e2a` 校验预期修订和有序全文，异常时只重读一次，核对结束才解锁，不静默重发。[状态测试](../../rust-frontend/tests/workspace-queries.mjs)连同原运行时套件由 55/60 到 60/60。未看到正常服务返回该类错误 200。 |
| FE13-I039 · P2 · W17-072、086 | [历史预检](../../scripts/frontend_acceptance/delivery_preflight_pair.mjs)在控制显示未接入时立即要求三条失败气泡。W17-086 要求核验前隐藏本地内容。 | 保留原失败和新版产品行为。`c834c2ca` [独立专项](../../scripts/frontend_acceptance/fe13_detached_pair.mjs)把暂停、恢复、用户查看及取消重试分开验证。A 在 W17-086 六次失败，B 六次通过，每次 8 个观察。 |

均先运行同会话双端接入，`8e7cf0ae` 的 A、B 各 6/6，分别 90 个检查，含 7 个不同直接 W 号。下列联机验证使用隔离 Python、合成目标、三核桌面与模拟窄屏。旧版出现的差异交主线维护。

- [提示词双设备](../../scripts/frontend_acceptance/fe13_prompt_pair.mjs)使用两个独立设备和原始 Python 响应。两端按修订 0 提交，首端 200，另端 409 后 GET。两端在消费响应前继续输入。A 六次均在首端 W15-158.direct 中止，未据此推断另一端后续结果。B 六次均保留各自新稿和焦点，两次手动追加后修订为 3，顺序和请求数符合预期，消息草稿未改，无消息写入。测试初稿在放行前等待正文造成超时，调整为放行后解析原正文，保留服务状态、响应顺序和断言。
- [分页故障](../../scripts/frontend_acceptance/fe13_paging_pair.mjs)在 B 六次均通过。首个成功响应延迟到 12 秒超时后交付，原行未丢，迟到行未显示。第二次 503，第三次明确重试，相同游标和作用域，清除提示且只多一行。W08-119、120 有结果断言，W08-121 仍保留 I035 冲突。
- 失配专项仅在浏览器中改变本次控制响应的一个字段。前两次发送资格和待办检查各留下一个失败气泡。第三次未接入，B 显示变化提示，暂时隐藏三条，在收到原始、有效、同代次的控制后恢复三条。重发确认取消后独立草稿保留，无消息提交或回执查询。A 暂停期间仍展示。未实际修改用户连接或权限。

该候选两组类型、格式、身份预算、干净构建、构建预算及 Chromium 的 `quality:performance`、`test:interaction-performance`、`test:interaction-latency` 通过。B 架构 11/11、构建依赖 6/6、性能阈值测试 8/8。工作台 180,175 字节，含控制器 191,901，干净目录 3,307,531，非终端不含任务原始 1,446,012，后者仅余 3,509 字节。`test:baseline-ui` 原时限三核仍失败，沿用 I023。容器依赖审计初始 A 两次、B 三次因 PyPI 超时中断，不能用过往版本的 CI 成绩替代。

`4b953433` 汇总时要求 A/B 有效浏览器批次使用同一 Node 版本，两套 Python 夹具的三核版本逐一一致。普通浏览器批次记录的是 Node 版本，不能将 Python 夹具的浏览器版本填作其自身实测。生成索引成功只说明材料可核对，仍须检查每批的真实退出码、失败和跳过。

### 补充复验

在脚本已包含相应专项的前端分支，按上文准备全新 A、B 目录。将 `candidate` 分别设为 `8e7cf0ae7e8955437d7072395cfc7e6ebbdd407f`（`prompts` 两组、`paging` 仅 B）和 `c834c2ca3e2bf639c7566fd4500ed2686ffc2339`（`detached` 两组）。每次只给目标组指定一个 `suite`，用新建目录替换 `lab`。逐项记录非零结果。

```bash
probe=scripts/frontend_acceptance/fe13_lab.py
for engine in chromium firefox webkit
do
  PLAYWRIGHT_BROWSER="$engine" .venv/bin/python -B "$probe" --lab "$lab" "$suite"
  PLAYWRIGHT_BROWSER="$engine" .venv/bin/python -B "$probe" --lab "$lab" "$suite" --narrow
done
.venv/bin/python -B "$probe" --lab "$lab" verify
```

<a id="nav-dispatch"></a>

## 首轮定位修复及构建对照

首轮封存的是已取得的证据。较长的历史分批回放继续按各自原提交执行。`9b68fa97` 的矩阵没有作为 `5bfac26d` 的通过记录。

### 首次偏好与历史复查交错

- FE13-I040、I041 皆为 P1。离开首页的会话按 ID 定位期间，首次偏好从未知变为已保存账号，旧的相等性检查把它判为换号，于是忽略定位结果。跨代次还有另一处，活跃页先发起偏好读取，历史页的重复拉取立即返回，未等已在途请求。两者都可能要等下轮刷新。
- [受控工作台](../../rust-frontend/tests/fe13/navigation-workspace.test.mjs)在 Chromium 用相同模拟输入对照。`8e7cf0ae` 的 A 同代次 200、403、404 通过，跨代次等待定位超时，3/4。B 四种都失败。独立运行 B [导航状态测试](../../rust-frontend/tests/navigation.mjs)为 55/63，失败还包括空行、临时错误、账户和配置变化。
- `11687289` 在[定位器](../../rust-frontend/src/workspace/useSessionSelection.ts)核对初次加载、原账号、配置版本和当前选择。跨代次在同一刷新信号内等待已发出的核验请求。保持临时账号变更、切换、用户返回、取消及撤权的隔离。`3f8ef8d6` 复核五个 W 的源码位置，21,890 处引用无待定位项。
- 修复后导航状态 63/63，含在会话列表 261/261 内。运行时 60/60，导航工作台三核各 14/14。含初次恢复的四种时序和 W07-069～071 重新核验期的暂态。修订变化时账号短暂为空，重新核验后恢复，不为不相关的定位改写窗口状态。属于浏览器与模拟端口，未访问真实用户。类型、格式、身份预算、架构 11/11、生产构建及预算通过。非终端不含任务为 1,446,139 / 1,449,521 字节。

### 更新前的单文件证据

`8e7cf0ae` 在镜像 `sha256:08da7a7dbc1d23dc71e03e50d3e77ac94c5eeca4c2b924dd5af8ec3178c95466`，按当时的两个显式选择构建。受跟踪源码未改，嵌入摘要与输入相同。独立 HTTPS 逐个核对表内响应，同时检查临时目录首次设置、WSS、改密及进程重启。

| 组合 | 字节 | 可执行文件 SHA-256 | 响应条数 | 嵌入清单 SHA-256 |
| --- | ---: | --- | ---: | --- |
| A | 48880624 | `f3c036425ef1be70c60b668d5b533ed8fd21763cbc0601f82d047ec0e571d9b6` | 221 | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` |
| B | 48936032 | `3c7f91df649e0342cd59e29be4be99c0f2985b667988467e472a91a1cbca8e95` | 275 | `c7f17ccc1e4098aa30ef3c84a949121a31097f357e70a3b58a6ffdc963d320bd` |

同镜像另建离线副本逐项检查，未执行联网依赖审计，不能据此判整套 CI 通过。两组 OpenAPI、事件和前端类型生成后无差异。各 1,015 项 Python 测试均为 1,004 通过、1 失败、10 跳过。`test_lock_600ms_allows_heartbeat_and_second_target_read` 在 A 为 1.419 秒，B 为 1.297 秒，原阈值 0.45 秒。B 对应同镜像单例五次和整模块两轮各 6 条均通过，保留整套失败。B `test:workspace-boundaries` 在 `swipe-boundaries.mjs:308` 的 8 秒内未出现用户名框。后续随构建框架同步复查，不改时限。两组结果均无发布、部署或长稳结论。

### 新主线处理计划

`9b68fa97..5bfac26d` 有 43 个非合并提交，128 个路径。`backend/`、OpenAPI 和事件契约未变，`frontend/` 改两处审批焦点测试，另有 40 个清单文件变更。Git 合并预演标出 7 处冲突。FE13.14b 合入主线、适配原生 Devtool 及 A/B 两路检查。FE13.14c 复核清单、焦点测试、发布探测和夹具。FE13.14d 独立冻结同步后候选。C/D 和合入主线仍由原约定约束。

<a id="build16-recheck"></a>

## FE13.14c · BUILD-16 后的逐项复查

### 主线版本与清单

`173f72c2` 合入 `5bfac26d`。两套配置的来源、预演和资源核验见[当前构建](frontend-fe13-build16.md)。按 Git 树、文件内容和文件模式复核了两版各 355 个清单文件。生效交互、后继、归属和操作编号集合均未改变。1,442 项功能中 500 项没有直接生效 W，另有 7,152 条生效 W、8,388 对双向归属和 6 个历史 W，不能用交互数替代独立功能验收。

| 清单变更 | 核验结果 |
| --- | --- |
| 新增 25 条定义修订 | F15-015，F24-074、076、094、097～104、107、133、153～157、159～161 和 W18-565。F24-102、103 各改两次。 |
| 来源 | 新增 41 条主线记录、180 个源对象和 4 个删除项。新定义 301 个引用与登记修订逐一比对。另有 188 条旧定位变化，其中 184 条仅移动区间、4 条改写。与定义变更合计去重 226 个编号。 |
| 验收描述 | F24-094、102、154、155、156 由仅静态核对更新为部分验证。独立职责 9 处更新。历史 FE13.4 导出沿用原版本，不改写历史证据。 |
| 对照脚本 | 旧 60 表恢复摘要 `5a54649896c5795269d2f8dff9dd2eee9953b10e4bbba80ea78e98b96bd557f3`。FE13.4 的 8,600 条仍能逐字节复验。`348162d6` 的新版实现与测试引用共 21,890 次，其中原位 17,258、文本对齐 4,518、人工审查的替代位置 114、未定位 0。此项只证明可定位。 |

从仓库根复验。第一条重建历史映射并按候选对齐，第二条显示当前清单的具体修订与观察。最后一条需本地保有指定 Rust 提交对象，只读取该批后端台账，不覆盖 FE13.4 的固定索引。

```bash
candidate=$(git rev-parse 348162d6)
tool=scripts/frontend_acceptance/fe13_mapping.py
.venv/bin/python -B "$tool" --check --candidate "$candidate"
.venv/bin/python -B "$tool" --id W18-565 --id F24-102 --candidate "$candidate" \
  --results docs/progress/frontend-fe13-results.jsonl
.venv/bin/python -B "$tool" --candidate "$candidate" \
  --rust-commit dc3b2d55a05ae1e7d5e245beead5f465daf20618
```

按 Rust 队列与 F21-140、141 共 942 项取末次更新，`dc3b2d55` 标记已实现 937、部分实现 5。F01-010、049、050、051 和 F05-033 涉及跨平台运行、恢复、文件权限、进程或监听及 Windows 环境授权。它们没有直接生效 W，平台原生执行仍须核证。历史“不适用”项也须按产品实际范围复核。以上仅为后端分支自述状态，未由本轮执行 C/D。

### 启动、权限、焦点和导航

| 编号与来源 | 反例、变更及证据 |
| --- | --- |
| FE13-I042 · W01-020～022 | 在 HTTP 已返回 200 且 JSON 未结束时分别断流或等 12 秒超时。预演的 A、B 原资源通过同一隔离测试夹具各 0/6，均未等到临时不可达提示。修前 B 单测 4/6，收到不兼容错误。`553df365` 保留本轮取消原因，将读流失败与畸形 JSON 分开。三核各 2/2，核对重连、未提前读身份、登录只读一次。领域 67/67，运行时 60/60。见[启动回归](../../rust-frontend/tests/fe13/startup-body.test.mjs)。 |
| FE13-I043、I044 · W16-160、162、179 和 W07-039、045、428 | 旧响应先到可让上传测试在目录变更生效前发出请求。401 后旧身份复核可能提前得到新账户，使测试找不到登录页。两种时序都在隔离夹具复现。`3a660574` 精确匹配控制响应和二次登录边界。每核上传 17/17、菜单侧滑 7 路、计划侧滑 6 路通过。Chromium 用浏览器触摸管线，Firefox 和 WebKit 用受控 DOM 事件。没有真机操作。 |
| F15-015、W18-565 | 新版已有摘要键盘回退和慢核验保护。保留西区按钮一旦可用就立即断言焦点，同时执行主线的 3 秒焦点检查，点击前重核零写入。三核各通过 5 段工作台及 9 项无障碍检查。隔离 Chromium 注入短暂失焦及持续禁用均在点击前失败，未自动答复。 |
| W08-015、064 和 W18-288、356、370 | 保留旧 FE11 失败。旧回环用例要求发布错误页，旧分包和加载用例仍等待已经同步加载的问题编辑器。`3a660574` 按当前产品另验[失败页与搜索命中隔离](../../rust-frontend/tests/fe13/catalog-cycle.test.mjs)、[首触及内嵌载入](../../rust-frontend/tests/fe13/interaction-editor-loading.test.mjs)。每核 6/6，包含撤回、加载失败、仅选择后提交及精确操作回执。 |
| FE13-I045 · W07-004、005，W09-061、068、071 | 从已打开的行操作或账户菜单移到另一行，在“更多”上按住 300 毫秒。修前预览到期使按钮从横坐标 527 移至 395。`348162d6` 保留正常 150 毫秒展开、220 毫秒收起。仅在按压跨过收起时间点时等原生点击结束，取消、失焦及卸载清理。每核导航 19/19、键盘焦点 25 项，覆盖区内 Esc、选中不变和零业务写入。会话列表 264/264。见[导航工作台](../../rust-frontend/tests/fe13/navigation-workspace.test.mjs)。原 WebKit 超时缺少指针轨迹，不能唯一归因。 |

修后类型、格式、架构 11/11、身份 18 处调用或引用与 16 个位置、分包依赖 6/6、生产构建和体积预算通过。`348162d6` 的工作台 180,435 / 190,000 字节，含控制器 192,161 / 200,000。总目录 3,308,784 / 3,400,000，排除终端和任务模块后的原始字节 1,446,734 / 1,449,521。偏好模块 2,277 / 2,300，余量 23 字节。此次未提高限额。

**保留失败边界。** 最早用人工错误流代替网络断流，Firefox 将该流包装成 AbortError。改用临时回环 HTTP 返回不完整实体后再由服务断开，三核均实际接收到了 200。只在这个夹具中观察到的错误类型不能代表全部代理。旧候选 `8e7cf0ae` 的分项离线容器最终完成，A 工作台 406/406，B 693/693，浏览器整组均通过。两组的同一后端锁时限失败、A 的旧无障碍夹具和 B 的旧侧滑夹具失败保留。主线同步窗口一度阻断旧版脚本加载清单，旧批次从未执行的分片续跑，缺少运行回执的启动失败不计作已执行场景。

<a id="matrix16-recheck"></a>
### 增量同步和 FE13.14d 首个候选

2026-12-29。目标错误修复在 `81e6cdff`。主线另有 `a7006493` 和 `e31dde22`，以 `2f3c0d3a` 合入前端分支，无文本冲突。原版前端、Python、契约、全部 W、验收表和映射表与 `5bfac26d` 相同。主线补充了[构建演练及来源](build-matrix.md#fe1314a-p610)。F24-094 的定位随构建夹具修订，原有验收结论仍是部分验证。演练只适用于对应固定提交。

[分版核验](../../scripts/frontend_acceptance/fe13_inventory.py)接受经过审查的三种完整来源。最新清单树为 `d50dab5d1868baece4c38c791106b32256c03dd8`。先用 `a7006493` 的定义前值、三个变更表的旧长度恢复 `5bfac26d`，校验完整表摘要，再逐轮复原 `9b68fa97` 和历史基线。隔离导出分别跑 84 项 FE13 测试，三版均通过。替换 F24、定义、提交、验证或重定位表的 15 个跨版反例均被拒绝。合入后构建框架单元测试 79/79，含矩阵 10 项。上节映射命令改用 `0a2e3791`，累计 23 个定义、305 个新增位置、185 个移动位置、4 个改写位置。21,890 次前端引用中 17,258 次原位、4,510 次文本对齐、122 次人工核对，未定位 0。

| 项目 | 反例与复验 |
| --- | --- |
| FE13-I046 · F18-096，W19-700 | 暂停目标的预检返回 403，随后静默读取再遇 403。`4fbd1be5` 上先加 13 项检查，Chromium 7 通过、6 失败。2 项涉及用量恢复后原操作错误消失，4 项为同实例换目标、代次、会话和身份的防护检查。工作台会按会话键重建组件，未据此判定真实账号互串。`81e6cdff` 让读取错误优先显示，仅在同一有效目标版本且身份、会话仍匹配时恢复原操作提示。版本比对不存目标正文。另加时间戳缺失、状态与附件改变，[回归](../../rust-frontend/tests/fe13/goal-alerts.test.mjs)三核各 16/16。FE13-I007 的单次读取错误提示定义仍待主线核订。 |
| FE13-I047 · W19-022、274，W17-122、156 | 同代控制仍为已接入，点击创建并开始后的首次预检由目录返回失权。将[原样测试文件](../../rust-frontend/tests/fe13/access-boundaries.test.mjs)加入 `5bfac26d` 前端隔离构建，三核均在等待旧会话行退出五秒后失败，后续断言未执行。按界面撤权风险登记原版 P0，未证实真实服务越权或误写。B 的 7 项检查每核都通过。撤权移除私有内容，重授权无残留。仅启动条件不满足时保持可编辑，两个创建按钮及直接提交表单均无写入。重发时只见首次被拒的消息写入。 |
| W09-102、239 | [排序冲突](../../rust-frontend/tests/fe13/order-account.test.mjs)分别让第一个或第二个目标切换账号。拦住新读取时验证旧账号的行已退场、另一侧仍可见和提示归属。放行后核对新标题、原排序规则及单次提交。三个内核各 2 项。 |
| FE13-I048 · F16-024，W12-278 | 历史手机检查揭示 `1c34001d` 使用排除归档会话的判定来恢复本地搜索焦点。修前[单独比较普通和归档](../../rust-frontend/tests/fe13/workspace-search-focus.test.mjs)，每核均只有归档路径失败。`0a2e3791` 在关闭后核验仍为原身份、有效选中对象及同一视图，只归还已丢失的焦点。保留普通会话写操作原有约束。三核各 33/33，含对话框、面板、查找和用户已移动焦点，未触发详情、历史检索或业务写入。 |

本轮专项按下列方式复验。`81e6cdff` 的前两条每核分别 66/66、2/2。`0a2e3791` 运行第三条。两版均通过类型、格式、架构、身份调用预算、生产构建、体积预算和分包依赖检查。均为合成夹具。使用当前任务对应的独立检出，不要切换共享工作树。

```bash
cd rust-frontend
for engine in chromium firefox webkit
do
  export PLAYWRIGHT_BROWSER="$engine"
  node --test --test-concurrency=1 tests/fe13/{goal-alerts,access-boundaries,order-account}.test.mjs tests/tasks/{goals,goal-reentry,stages,review/goals}.test.mjs
  node --test --test-concurrency=1 --test-name-pattern=W19-700 tests/interaction-review.mjs
  node --test --test-concurrency=1 tests/fe13/workspace-{search-focus,dialogs,panels}.test.mjs
done
```

本轮全量复验以 `0a2e379196df58ea29440fa6e5d02c4a42011f5a` 为首次冻结点，两组后端均固定 `e31dde2249a107a20e47bc8c76e585458bb7c596`。A 的 105 个公开文件、B 的 113 个公开文件清单摘要分别为 `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2`、`c73d8c953d5f918ef0f513d970150d7f4c407e554d3171a6099d30863ad8bee7`。压缩资源摘要分别为 `aab0223265b174bab01565b0f6a4a8ec8abec70d67dd9875e4204fe99904f6b1`、`55fcb12ad2494d374a78fa312af6f94685c80228e9522184ef83b1509ab7038e`。B 净目录 3,309,267 / 3,400,000 字节，`transcriptStore` 和 `sessionPreferences` 距传输预算仅余 16 和 23 字节。

<a id="matrix16-clients"></a>

## FE13.14d · 冻结候选与双客户端

2026-12-29。A 使用 `frontend/`，B 使用 `rust-frontend/`，取自 `0a2e379196df58ea29440fa6e5d02c4a42011f5a`，A 的前端、两组的 Python 和清单均对应主线 `e31dde22`。优先运行[双客户端场景](../../scripts/frontend_acceptance/interaction_pair.mjs)。每组运行 Chromium、Firefox、WebKit 的 1360×840 鼠标和 390×844 模拟触摸两档，各 6/6 次完成，共各 90 个浏览器检查点，其中 42 个带 W 标记。两端分别登录，服务路由与权限校验经过隔离 Python，SSH 与原生 App Server 为合成夹具。

- W18-660、272 核验同一代次的待办、红点和浮窗播报属性。W18-764、631 核验第二端拒绝且只派发一次，首端提示消失且没有代答。
- W18-765、647 核验首端提交第二选项，另一端撤下提示且没有重复答复。W18-768 在同一请求键替换题干后确认旧答复收到 HTTP 409，未派发。
- [专项记录](frontend-fe13-results.jsonl)按 A、B 和编号分别追加。只把 B 的 7 条结果追加到[新版进度](frontend.jsonl)。测试未使用真实手机、真实 SSH 账号、业务会话或 Rust 服务。其他交互和完整授权边界仍需各自的证据。

### 旧版报告的归属复算

[问题明细](frontend-fe13-issues.jsonl)增加两项 P2，修复提交 `d1044a17`。以下数字均针对 `c2a0663e` 及 `9b68fa97` 的指定样本，用来复核统计程序。保留原始失败和跳过，后续候选另算。

| 问题 | 复算方法和结果 |
| --- | --- |
| FE13-I049 | B 的 12 份历史报告中有 6 份完整、6 份失败。按[实际回调](../../scripts/frontend_acceptance/fe13_coverage.py)拆分 Node 和浏览器的断言与注入。三核各自直接观察由 603 调整为 532，64 条归 Node。W22-092、093、095、098、125、126、127 同时需要两层，各层均只算间接。至少有一个有效观察的 W 仍为 968。 |
| FE13-I050 | [检查来源](../../scripts/frontend_acceptance/fe13_attempts.py)按实际脚本分列。W05-051、103、104、105 注册回放把目录、绑定、在线、SSH 各项核对写在同一列，B 有 96 项由 Python 执行。取每组率先完成的 745 个任务和一次单任务复跑，A 末次观察 688、失败 57、浏览器检查 6,746，B 末次观察 726、失败 19、浏览器检查 7,339。两边都观察到的任务 669。 |

上述窄屏 WebKit 的 `goal_reentry_pair` 在 A、B 首次均未输出完整报告，隔离重试各完成 8 个浏览器检查。另一次诊断在路由继续时遇到异常，无法追认首次失败原因。未产生结果目录的启动记录、未通过任务已经打印的检查、失败批次的独占命中均不授予通过。没有独立生效 W 的 500 个 F 仍单列，其中 166 项有前端职责。主线定义里的原验证记录为部分验证 457、仅静态 34、环境受限 9，不能据此推算新版本的运行通过率。

### 逐号查询与校验

`23c2a918` 提供[逐号查询](../../scripts/frontend_acceptance/fe13_mapping.py)，[观察文件校验](../../scripts/frontend_acceptance/fe13_observations.py)要求候选、资源、批次、编号和汇总一致。用同版 [fe13_evidence.py](../../scripts/frontend_acceptance/fe13_evidence.py) 生成含 `observations.jsonl` 和 `summary.json` 的完整目录后，令 `EVIDENCE_DIR` 指向该目录，再执行以下命令。

~~~sh
.venv/bin/python -B scripts/frontend_acceptance/fe13_mapping.py \
  --check --candidate "$(git rev-parse 0a2e3791)" \
  --results docs/progress/frontend-fe13-results.jsonl \
  --evidence-dir "${EVIDENCE_DIR:?}" --id W18-768 --id F02-032
~~~

生效 W 和旧编号后继按顺序列出，F 展开对应的生效交互。`summary.exit` 仍保留执行失败或跳过。该检查验证索引内部一致性，业务结论还需复查原始断言。此次 98 项 FE13 离线测试通过，静态引用未定位数为 0。完整批次汇总另记。

<a id="matrix16-addendum"></a>

## FE13.14d · 独立功能和发送预检

2026-12-29。产品资源仍取 `0a2e3791`。以下两次提交只改新版测试。受控时钟与真实服务对照分开记录。

| 问题 | 修前与修后 |
| --- | --- |
| FE13-I051 · P2 · W09-096、097、100 | Node 22.23.5 单跑偏好二次超时，用例结束后报 Vite 已关闭。筛选 7 项，预期三次读取实际两次，同时有 Vite 的 60 秒计时器超时。原有 22 项分组通过。`a3739df1` 将[三个顶层加载](../../rust-frontend/tests/session-list-store.mjs)移到注册测试之前，保留所有非空代码行。修后单项、7 项、22 项和 `test:session-list` 264 项全部通过。 |
| FE13-I052 · P2 · W17-046、052、157 | B 容器首跑 [sendRace](../../rust-frontend/tests/browser-receipts.mjs) 在读取控制响应体时失败，Python 随后读到空行。相同冻结脚本独立运行 Chromium 三次未复现。另做受控对照，在发送前挂起一个相同地址的 GET，观测开始后才放行旧版本，原探针误取旧响应。`9ba4aed5` 绑定新发起的 GET，核实完成、状态、目标与会话。原场景和迟到对照各三核完成。单独把送检输入版本改错，Chromium 仍拒绝。原容器未保留请求先后，不能确定其首次失败原因。 |

第二项的[隔离 Python 检查](../../scripts/probe-browser-receipts.py)还核对了两端操作号、原生开始次数、失败重发和另存草稿。旧消息被拒后只有明确重发才开始新任务。使用 `9ba4aed5` 测试代码与 `0a2e3791` 静态资源的组合单列。原失败未撤销。B 容器另跑 `test-backend`，1,015 项中跳过 10，其他通过。

以下命令在 `9ba4aed5` 上运行。回执检查需要新版构建产物，按当前脚本默认使用隔离回环 HTTPS。

~~~sh
(
  cd rust-frontend
  node --test --test-concurrency=1 --test-name-pattern='^preference timeout keeps pins and allows one scoped background retry: timeout$' tests/session-list-store.mjs
  node --test --test-concurrency=1 --test-name-pattern='^(preference timeout keeps pins|W09-096/097|W09-097/100)' tests/session-list-store.mjs
  npm run test:session-list
  npm run build
)
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" RC_TEST_FRONTEND=rust-frontend PYTHONPATH=backend:tests \
    .venv/bin/python -B -W error scripts/probe-browser-receipts.py \
    BrowserProbe.test_peer_finishes_turn_after_preflight_before_dispatch
done
~~~

### 合成接口下的身份与当前行

分别在 `0a2e3791` 的 origin、rust 前端隔离目录运行，每组 3 核 × 7 项。原版 18 项成功，3 项失败。新版 21 项成功。无跳过，运行前后核验实验目录和资源摘要。

- [身份专项](../../scripts/frontend_acceptance/fe11_identity_features.mjs)分别验证 F02-002 并发登录版本、F02-003 三组匿名入口、F02-032 历史设备绑定和 F03-007 初始密码策略。两版均完成。F02-032 在连续两次刷新后保持旧设备锁页，撤下工作台并清理主题。用户选择进入后才绑定新设备。未测真实手机后退缓存。
- FE13-I053 · P1 · F02-003、F03-037、W02-019。复查 [FE11 R43](frontend-fe11-repairs.md) 的[八种组合](../../scripts/frontend_acceptance/fe11_registration_matrix.mjs)。原版 `frontend/src/app/RcApp.vue` 第 571 行仍用票据开关控制所有自助表单。票据关闭且注册或找回开启时，每核有 6 次标题和表单不匹配，其中 4 次手动提交沿用原登录字段。所有写入被拦截并返回 422。新版 `e6015c02` 的分流程检查在三核均有效。全开、全关或仅票据的三项抽查无法发现这组差异。F03-037 与 W03-001、012 至 020 的开关前置描述仍交主线核订。
- [强制配色](../../scripts/frontend_acceptance/fe11_forced_colors.mjs)核验 F09-079 对应 W08-130 至 133。桌面和模拟 390×820 触摸均在两个同号目标间往返，当前行唯一、边框可辨，恢复默认配色后重现内阴影。置顶未改且无业务写入。未使用真实辅助设备。

在各自已准备的实验目录根部执行，每个文件独立运行并保留退出码。

~~~sh
for engine in chromium firefox webkit; do
  for suite in identity_features registration_matrix forced_colors; do
    code=0
    PLAYWRIGHT_BROWSER="$engine" node --test --test-reporter=tap --test-concurrency=1 \
      "scripts/frontend_acceptance/fe11_${suite}.mjs" || code=$?
    printf '%s %s exit %s\n' "$engine" "$suite" "$code"
  done
done
~~~

执行环境为模拟接口。登记到账本的原版和新版组别分别为 `origin-mock`、`rust-mock`。这些检查没有创建账号或验证后端签发策略。

<a id="matrix16-python"></a>

## FE13.14d · 计划、同步与恢复专项

2026-12-29。`0a2e3791` 的两个前端与 Python `e31dde22`。每个用例分 Chromium、Firefox、WebKit 和 1360×840、390×844 两档。使用隔离账号、合成 SSH 与原生协议，部分错态由浏览器拦截或暂缓响应构造。每次独立执行。A/B 共用八组，另有 B 专用分页。下表统计完成所有预定断言的次数。

| 入口 | A | B | 实际核对结果 |
| --- | ---: | ---: | --- |
| `plans --case stages` | 6/6 | 6/6 | 五项、完成两项、第三项为当前、单行折叠、历史组与换轮。部分变化手动刷新。 |
| `plans --case limits` | 6/6 | 6/6 | 15 种信号，含 499、500、501 项，单项 4,096 和总计 200,000 字的上下边界、无效保留、恢复、重复上报和上报号。 |
| `plans --case report` | 0/6 | 6/6 | 核对讨论、普通模式写入文本、操作号、旧清单、重复上报、空表、撤销和重新生成。 |
| `plans --case timeout` | 0/6 | 6/6 | B 第七笔发送前开始计时，至少 60 秒后观察到同址读取，确认草稿、编号、同轮清单、解锁和写入数。 |
| `menus` | 6/6 | 6/6 | 对端保存后核对两个菜单数组、修订、普通设置、刷新与第三设备。未确认设备事件与回读的严格先后。 |
| `layout` | 6/6 | 6/6 | 个人配置接口 13 次写入，含 6 个 422 和 1 个 409。页面再保存 5 次，从另一端核对修订 11。 |
| `prompts` | 0/6 | 6/6 | 暂缓保存及冲突核对期间继续输入，核验文本、焦点、列表顺序和修订。 |
| `detached` | 0/6 | 6/6 | 控制副本禁止发送、待核对、暂失接入，确认无消息写入。B 在核验前隐藏本地失败内容，核验后恢复。 |
| `paging` | 未安排 | 6/6 | 隐藏页面，第二页超时后不采纳迟到内容。再遇 503 保留行与按钮。原游标重试仅增加一条。 |

对照的 48 个成对场景中，24 个两边均完成，另 24 个仅 B 完成。全部成功任务的浏览器检查数为 A 378、B 600，显式服务检查各 42 个，含 W 标记的不同编号分别 15、30 个。B 的[上报场景](../../scripts/frontend_acceptance/fe11_report_pair.mjs)与超时场景在合成原生端共核对 36 次 `turn/start`、42 次 `turn/steer`。这些动作只发生在测试夹具中。

**原版失败定位**

- [上报和超时](../../scripts/frontend_acceptance/fe11_report_pair.mjs#L172)的 12 项在第四笔后等待下一结果超时。W19-349.report 是最后成功的检查点。原版未进入第七笔，不能据此判断 60 秒路径。与 FE13-I004 既有记录并列。
- [提示词](../../scripts/frontend_acceptance/fe13_prompt_pair.mjs)有 4 项在 W15-158.direct 的组合条件失败。WebKit 两项在第 37 行读取初始响应时发生异常，桌面独立复测也在此处失败。阶段标签仍是 `login`，不能归因于登录或提示词编辑。额外复测单列，不增加分母。
- [暂失接入](../../scripts/frontend_acceptance/fe13_detached_pair.mjs#L100)的 6 项原版在 W17-086 的组合条件失败。仅凭该断言不能断定哪一项内容显示错误。原有历史预检冲突继续见 FE13-I039。

**逐号限制**

W19-357 在消息已确认后收到空表，没有制造发送失败。W15-131 只有已有新输入时的冲突读回。W24-788 仅比较省略字段后的三个布局值，作为间接观察单列。W24-789、790、792 核验重开设置的选项，未执行实际左滑或核验聊天区按钮。W08-121 保留主线定义争议。FE13.paging 中的旧编号没有作为原行为通过的依据。

在本节冻结提交制备的两个实验目录，逐一执行上表入口。以 [fe13_lab.py](../../scripts/frontend_acceptance/fe13_lab.py) 的 `--lab` 选目录，设置 `PLAYWRIGHT_BROWSER` 选择内核，模拟触摸再加 `--narrow`。对照核验名称、候选、资源、视口、浏览器版本、脚本位置及成败记录，首次与复测分列。全部 103 份正常或失败的报告均可复算。

## 2026-12-30 · 无生效交互编号的前端功能

[可筛选的 166 项复核表](frontend-fe13-independent.tsv)对应产品 `0a2e3791`、清单 `e31dde22`，补充探针截至 `d4113f43`。表中每行按功能列出现行验收、实现、历史断言、本轮来源及边界。验收字段逐字核对主线 `features/F*.jsonl`，包含相对 FE13.4 静态索引已更新的 F24-097、098、099、103。原索引作为历史记录保留。

- 500 项没有生效 W，其中 166 项含前端责任。按历史审查分工，服务 108、协同 43、浏览器 2、工程 13。只有 F02-032 仅含前端责任。这些项目与 7,152 个生效 W 分开统计。
- 初查新版实现位置 233 处，前端断言引用 414 次，去重 358 处。通用 Python 运行中 206 个不同方法关联 144 项。另有 `fe11_independent_services.py` 6 个合成方法关联 7 项，其中 F11-002 与 F11-006 共用方法，断言不同。合计 151 项有服务记录，不能推定浏览器或实际目标达标。
- 初查 49 项有前端命名用例、脚本标志、跨端对照或构建子项，116 项只有服务记录，F24-134 尚待查。补充下表后，**这个截面**有前端或工程来源的 52 项中 37 项也有服务记录，另有 114 项仅查到服务记录。表内 `backend-build` 表示 Python 任务中的对应方法，`B-build` 表示独立构建五项。仅记录有成功子项的来源，完整命令失败及历史差异另列。不得据此将某项整体标为通过。

| 功能与测试提交 | 冻结产品实测 | 观察与边界 |
| --- | --- | --- |
| F04-007 · `d4113f43` | A、B 各 6/6 | 未配置、停用和只读目标只有离线摘要。管理项仅发一次重连，409 提示含本次操作号。转只读后旧核验时间、警告和按钮同时撤下。初稿两次超时源于预期漏了操作号，现核对整条提示和请求编号。 |
| F10-007 · `93b44f38` | A、B 各 12/12 | W10-042/044/045/046/048 部分条件。预览不恢复，已派发结果未知时用原编号核对，不再写入。拒绝后他端未决记录、权限撤回分别阻断操作。重新核验 H045、H070、H067 后新操作号 H105 才恢复原 ID，可编辑且未发消息。初稿 B WebKit 触摸误把后台目录刷新当成点击核验，修订后按点击绑定下一次请求并核对设备头，保持 6 秒。U0819 及临时登记清理由服务另验。 |
| F11-008 · `93b44f38` | A、B 各 18/18 | W11-016/019/021/094 部分条件。受限、缺 SFTP 和目录创建失败后父级重读失败均可返回常用目录。旧选择未复用，两版合计 24 次显式会话创建、12 次目录创建冲突、零重放、零消息。未给 W11-104 另选子目录后是否保留警告记直接命中。 |
| F19-016 · `37fa4547` | A、B 各 6/6 | 私有 Python、HTTPS/WSS，两页分别打开不同目标下同一原始 threadId，桌面和触摸对调。独立客户端两次 PATCH 后投递合成原生变化、无关会话及不完整事件。仅目标摘要随有效回复变化，每轮四次对应控制重读，另一目标和两份草稿保持，无新轮次。 |
| F24-134 | A、B 各 3/3 | 流式 Markdown 两次核对显式链接和自动链接的目标、打开方式与关系属性。裸网址和邮箱保留为文本，图片未渲染，未写消息。 |
| F24-098/135/137/138/155 | B 构建专项 5/5 | 正常预算，隔离副本中超限文件和错配 gzip 被拒绝。另核对语法共享与漂移、生产作用域碰撞、终端与首屏的依赖隔离及精确工具版本。 |

前四组均覆盖 Chromium、Firefox、WebKit，桌面 1360×840（目录 1280×800）及模拟触摸 390×844。前三组使用模拟接口，合计 72 例。B 再从分支运行这三份脚本共 36 例通过，重复运行不重复计数。F19-016 的 12 例使用真实 Python 进程内服务及合成目标。均未接入真实 SSH 或 Codex。逐项边界见[结果记录](frontend-fe13-results.jsonl)第 740～772 行，包括 9 个 W 的双版观测。

在私有副本使用相应前端的锁文件、测试夹具、生产构建和本地浏览器。A 仅在临时 `frontend/tests/fe13/` 放入 B 的三份新增用例，保留 A 原始依赖及运行代码。在仓库根目录用 Bash 执行以下检查。用例追加后重新组装时，保留上表的测试提交和候选的生产资源摘要。

```bash
for web in frontend rust-frontend; do
  for engine in chromium firefox webkit; do
    export PLAYWRIGHT_BROWSER="$engine"
    (cd "$web" && node --test --test-concurrency=1 --test-reporter=tap \
      tests/fe13/{target-summaries,history-resume,directory-fallback}.test.mjs)
    (cd "$web" && node --test --test-concurrency=1 --test-reporter=tap \
      --test-name-pattern='^chat: streaming Markdown' tests/workspace/chat-refresh.mjs)
    for direction in '' '--narrow'; do
      RC_TEST_FRONTEND="$web" PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance \
        .venv/bin/python -B -W error scripts/frontend_acceptance/fe13_peer_settings.py $direction
    done
  done
done
# 最后一条在 fe13_lab.py 准备的 B 目录运行。B_LAB 指向含 frontend 的私有副本。
(cd "$B_LAB" && node --experimental-strip-types --test --test-reporter=tap scripts/frontend_acceptance/fe11_build_features.mjs)
```

## 2026-12-30 · FE13.14d 冷启动弹窗与异步恢复

### FE13-I054 · P2 · 一次打开触发两次脚本请求

1. 原候选 `0a2e3791` 的产品资源未变。验收脚本修订至 `9ba4aed5`，原脚本 `test:workspace:domains` 为 692/693，唯一失败是 [会话菜单首次加载](../../rust-frontend/tests/workspace/session-menu-loading.mjs#L87)实际请求两次。前面已完成的任务和本次 Devtool 总退出码 1 分开记录。
2. [同一组测试](../../rust-frontend/tests/fe13/menu-assets.test.mjs)在 CSS 未返回时让首笔同名脚本失败，只允许后续请求成功。键盘依次覆盖会话菜单、批量管理、计划、新建、重命名、编辑常用操作、核对上次操作、系统设置、连接管理、教程，每题用新页面。三核共 30 次均有 JS 预加载，样式到达后又请求同名脚本。单独观测会话菜单时第二次成功直接打开了菜单。没有证据显示因此重放了业务操作。
3. [`dc633a97`](../../rust-frontend/vite.config.ts#L35)保留共享依赖和样式的预加载，十个入口脚本仅交给动态导入，沿用计划子模块已有的单次加载方式。更新动态导入宿主的哈希标记，防止旧静态文件名指向新内容。成功路径中对应 JS 可能在 CSS 之后才开始请求，慢链路影响需单测。
4. 修订产物各核 10 个同题反例、17 个菜单、批量、管理面板及子代理既有用例全部通过，合计 **81/81**。每题第一次仅请求一次并显示错误，零命令、生命周期、交互、连接和偏好写入。会话菜单另核对草稿、焦点及人工刷新后的成功打开。类型、严格类型、格式、架构 11/11、构建契约 6/6、领域 67/67、身份预算、构建及预算通过。独立构建反例在新版单前端副本 5/5。曾在双前端根目录运行旧 `fe11_build_features.mjs`，因原版无新版 `build-contracts.mjs` 退出，已将上节命令修正为在 B 副本运行并复核两份产物。

```bash
cd rust-frontend
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test --test-concurrency=1 --test-reporter=tap \
    tests/fe13/menu-assets.test.mjs tests/workspace/session-menu-loading.mjs \
    tests/tasks/agent-assets.test.mjs tests/workspace/batch-loading.mjs tests/workspace/management-loading.mjs
  PLAYWRIGHT_BROWSER="$engine" node --test --test-concurrency=1 --test-reporter=tap \
    tests/fe13/{creation-ready,attention-delivery,history-limit}.test.mjs
done
```

### 旧断言对照与补充功能

- FE13-I055 · P2 · W10-003。历史题在[点击新建后立即取选项](../web-feature-inventory/tests/proof-early-lifecycle.test.mjs#L59)，候选 B 的 Chromium 一次取到空数组。普通单题复测 3/3。单独让 `WorkspaceDialog` 脚本延迟 450 毫秒，三核均在第 61 行取得空数组。仅在私有对照等待真实下拉框，维持 5 秒和第 61、67 行原断言，均各执行一次并通过。未改历史题。新增[受控加载](../../rust-frontend/tests/fe13/creation-ready.test.mjs)核对实际脚本、两次目录拒绝、取消按钮、加载中不可创建及加载后仅有 east 可选。`0a2e3791` 和 `026708b9` 各 6/6。不能据此推断原轮的精确时序。
- FE13-I039 · W17-072、086。B 原预检六个组合都曾在最后一步立即要求第三条失败气泡。Chromium 窄屏原样复现，并只读记录后一次 H086 尚未返回时的气泡数为 0。受控暂停核对期间气泡和重试入口都隐藏，放行同作用域控制回复后三条消息及重试入口恢复，原五条与独立边界合计 8/8，零消息及回执查询。保留 [旧失败](../../scripts/frontend_acceptance/delivery_preflight_pair.mjs#L235)和[分阶段验证](../../scripts/frontend_acceptance/fe13_detached_pair.mjs)。
- `026708b9` 补充 [F15-002、F15-063](../../rust-frontend/tests/fe13/attention-delivery.test.mjs) 和 [F16-032](../../rust-frontend/tests/fe13/history-limit.test.mjs)。原候选 A/B 三核双视口 36/36，修复后 B 再跑 18/18。等待标志本身不产生审批，子代理仅有提醒时关闭面板仍保留红点，他端处理后异步问题与明确发送的普通消息独立。历史搜索改词禁止续查，重复游标未并入，人工重试遇扫描上限时保留两页命中、提示不完整且停查，重查清空旧项。仅覆盖模拟接口，未做真实百页扫描或原生重接计数。F15 初稿在不完整索引上期待详情、第二稿漏算夹具另一会话的既有回执，正式断言明确区分两类索引并核对所有前后回执。
- [结果账本](frontend-fe13-results.jsonl)第 773～803 行分别保留修复前后的独立记录，前端交互进度仅追加 B。旧题、受控对照、同题复测使用不同分母。

### FE13.14e 第二份独立候选

重新从 `026708b9234f3d7eca061e12c78e9348358e2b7d` 组装两套隔离目录，原版和 Python 均来自 `e31dde22`。A 的 105 个公共文件和压缩摘要与上轮一致。B 的 113 个公共文件清单摘要为 `f8eafca1bb98fbe19c0f1a1e9ab27b997cc2e17b891721abe2731441f15e27bd`，各 81 个 Brotli、gzip 文件合并摘要为 `6eebe8c95dd5267a14274654bca205aa33d0b890ba253e3887404646522aa02c`。两套独立重建与对应本地静态文件逐文件相同。首批双客户端 `services --suite clients` 两组分别为 6/6、90 条浏览器观察。全量记录另计。

## 2026-12-30 · FE13.14e 空会话、同步与历史回放

### 分组与核验边界

`f9fc042b` 的 A、B 分别加载原版与重构版。Python 为 `315a1e8b`，后端树 `9d6cf600`。这组与 `026708b9` 的同组公开资源和压缩资产分别一致。以下是新执行，未合并计数。隔离 HTTPS 和 WSS，临时 SSH 与合成 App Server，Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2，桌面 1360×840、模拟触摸 390×844。两组均先过双端接入 6/6，每组 90 条观察。未接真实设备、账号和业务会话。

| 场景 | A | B | 核对结果 |
| --- | --- | --- | --- |
| 空会话，收到回执即刷新 | 4/6 | 5/6 | A 两个 WebKit 和 B 窄屏 WebKit 止于 FE3.account.scope，各先记录 12 项，未跑完原生端收尾 |
| 空会话，等正文回显和输入清空后刷新 | 6/6 | 6/6 | 各次 14 项页面核对与 4 项原生夹具核对，保留上行失败 |
| 其他客户端改变设置，交换桌面与触摸 | 6/6 | 6/6 | 每次四步各新增一次目标控制读取，两次显式写入来自对端，观察页无写入 |

- [F11-002、F11-006、F11-018 与 F16-011](../../scripts/frontend_acceptance/fe13_blank_pair.mjs) 实际覆盖目录首屏与续页、未落盘的两条空会话、常用目录补查与合成删除后的旧入口。两条创建路径都需重新取得原生元数据，链接与文件各拒一次。相同错误号的普通读取失败须手工重试，首条消息只启动一次。刷新后逐项匹配轮次、消息和客户端编号。[服务核对](../../scripts/frontend_acceptance/fe13_blank_pair.py) 同时检查调用内容和顺序。未把账号更换的服务端测试写成浏览器结果。
- [F19-016 两个目标](../../scripts/frontend_acceptance/fe13_peer_settings.mjs) 在相同原始会话号下，核对模型、推理、权限配置、原生更新与部分状态。目标行和两个草稿保留，另一台的设置未被覆盖。写入来源及次数另由[服务夹具](../../scripts/frontend_acceptance/fe13_peer_settings.py)核实。
- FE13-I056。三次未通过均记录刷新期间的 `pageerror`，未见未捕获 Promise、资源或脚本错误。另版 `026708b9` 的 B 窄屏 WebKit 原题为 1/4，试验性 `pagehide` 取消为 2/4，未引入该改动。三份跟踪中旧页在 `pagehide` 前 21、30、53 毫秒尝试 GET，服务端未收到该请求，消息只有一次回显。这是故障定位线索，不能单独认定本应用无问题。
- [去除 RC 的复现脚本](../../rust-frontend/scripts/probe-reload-fetch.mjs) 仅运行回环 HTTPS、页面刷新与 BroadcastChannel。两种视口、启用及停用浏览器路由、三种发起时机，每核 12 次。WebKit 的四次导航期间发起均出现一次 `pageerror`，即便应用捕获 fetch 拒绝且服务端 GET 为零。其余八次与 Chromium 十二次未见该现象。WebKit 诊断退出 1，保留原失败，未用延迟刷新替代立即刷新。

### 复验命令

在带提交对象的独立副本执行。`prepare` 使用不存在的新目录，各模式、各内核和宽窄视口分别留档。以下展示 B 的 WebKit 窄屏，A 改用 `--frontend origin`、独立目录，桌面移除 `--narrow`。带预期异常的命令应分别保留退出码。

```bash
tool=scripts/frontend_acceptance/fe13_lab.py
candidate=$(git rev-parse f9fc042b)
lab=.local/fe13-blank-example-B
.venv/bin/python -B "$tool" --lab "$lab" prepare --frontend rust --commit "$candidate"
PLAYWRIGHT_BROWSER=webkit .venv/bin/python -B "$tool" --lab "$lab" blank --case immediate --narrow
PLAYWRIGHT_BROWSER=webkit .venv/bin/python -B "$tool" --lab "$lab" blank --case rendered --narrow
PLAYWRIGHT_BROWSER=webkit .venv/bin/python -B "$tool" --lab "$lab" peer-settings --narrow
node rust-frontend/scripts/probe-reload-fetch.mjs --narrow
node rust-frontend/scripts/probe-reload-fetch.mjs --narrow --chromium
```

### FE13-I057、I058 · 原版测试生成与历史结论

- 对 `026708b9` 每组 215 份生成模块执行 Node 语法核对。A 的 `proof-late-sync.test.mjs` 原回调同步，附加 W22-124 后引入了未包在异步函数内的 `await`，旧报告第 2 个文件、第 7 个结果为模块加载失败。文件里的 5 项都没有执行。B 原回调为异步。`35913aa3` 按[原文锚点](../../scripts/frontend_acceptance/case_assertions.py)适配回调，并在[历史复算](../../scripts/frontend_acceptance/fe13_coverage_runs.py)核对模块、行号和源摘要。`c2a0663e` 与 `8e7cf0ae` 第 17 批共 12 份原始记录可复算，A 整模块仍不计为有效观察。
- 生成恢复后 A 的附加场景还引用了不存在的 `holdRead`。`4477d2dd` 将可取消读取绑定到原夹具的 `refreshScope`，取消仍由原工作台决定。关掉附加条件与检查，A/B 各 5/5。启用两项附加检查后，B 为 5/5，原断言 39、附加 44。A 为 3/5，W22-099 的额度失联与待办断线顺序不同，W22-128 原版 4 个监听器，附加要求 5 个且包含 `online`。两处差异一并保留，未改原断言。归档脚本按对应历史版本重新生成。
- 复验使用 `4477d2dd` 的独立 A/B 副本，`browser --suite history --jobs 1 --match proof-late-sync.test.mjs` 分别带与不带 `--conditions --cases`。三种浏览器配置各得相同结果，**实际执行体是 Node 22.23.5 的虚拟机与模拟时钟**。这项验证不代表三个真实浏览器已跑过断网、重连或后台计时。

<a id="fe13-races"></a>

## 2026-12-30 · FE13.14f 授权、待办与启动回归

本组使用主线 `315a1e8b` 的 Python，临时 HTTPS、设备绑定 WSS、合成 SSH 与原生协议夹具。B 使用新版，A 使用原版。下文的六组均指 Chromium、Firefox、WebKit 各一组桌面和一组窄屏模拟触摸。浏览器状态测试、Node 时序测试、实际 Python 进程三类结果分别计数。详细输入、结果、责任人和证据见[问题 I059 至 I068](frontend-fe13-issues.jsonl)和[观察 828 至 933](frontend-fe13-results.jsonl)。挂起、拒绝、变异、局部通过和不同候选不能互相冲销。

### 数据与权限

| 编号 | 复现与影响 | 处理与复验 |
| --- | --- | --- |
| I059 · P0 · W08-033～035、W18-712 | H091 返回会话 404 会取消并行目标核验。暂扣下一轮目标读取，另一历史行在目标拒绝后仍然可见。控制两响应先后差 105 毫秒，先交目标拒绝则无此现象。 | `d468c437` 分离行和目标的取消，旧成功页不再能写回，独立目标拒绝仍须处理。[撤权测试](../../rust-frontend/tests/fe13/catalog-revocation.test.mjs) 的六种次序在旧 B 三核均失败，修复后各 6/6。四组 Firefox 窄屏 Python 控制实验包含反序和延后活跃页 2.9 秒，各六项及服务端收尾均通过。该次用 `026708b9` 夹具与修订版静态文件，资产摘要 `d932536db447`。 |
| I060 · P1 · W09-097、226～238 | 一次 H114 成功回执在本页被改成无效排名，恢复重读将偏好修订错误标为零。同修订目录到达又读一次，两目标总共取四次，提示曾在 82 毫秒消失。 | `191ba73e` 取强制读取派发时的标记，保留在途新版本再次核验和独立账户写入修订。六种时序及受控浏览器复验通过。该提交也把目录两处身份核验保留在原职责内，身份检查恢复至 18 处引用、16 个入口。 |
| I061 · P2 · W09-093 | WebKit 一次性拦截器在下一次读取前后拆除，产生未处理拒绝。无产品的最小页亦可复现。 | `05ab68e4` 只拦截一次 H015，其余请求继续原路。[勿扰同步](../../scripts/frontend_acceptance/catalog_mutes_pair.mjs) A/B 各 6/6，核对三个版本和两行标记。 |
| I063 · P2 · W08-033～035 | 跨轮遗留请求或另一目标先进入观察可使脚本在真正撤权前超时。 | `cdc82e28` 从已选目标开始等待同轮事件，保留断言和原期限。[四目标拒绝](../../scripts/frontend_acceptance/catalog_denied_pair.mjs) 由 `05ab68e4` 的 A 6/6、B 4/6 变为各 6/6。不据可控反例推断原始两次失败必然同因。 |
| I068 · P2 · W08-033、034、W18-712 | 对照目标主动换代后，旧行立即撤下，新行可能晚于被测目标拒绝。一次 Chromium 在该窗口把独立行数读为零。 | `ae513184` 先核对新代、目标、原始会话号再触发拒绝。延后对照目标 H052 640 毫秒，旧测试的两个 200 路径均失败，修订后均通过。原断言和拒绝顺序保留。 |

[排序回执](../../scripts/frontend_acceptance/catalog_receipts_pair.mjs) 在 `05ab68e4` 的 A/B 各 6/6，视口执行内容不同。桌面每核 28 项，逐一注入 W09-226～238，均核对原成功内容和变异副本、界面提示、一次 H114 和每个参与目标一次 H073。窄屏每核 5 项，仅核对 W09-014、240 的目标筛选和在途撤权，放行后只取存续目标。不能据此把 13 个异常全算作触摸通过。

### 交互时序

- **I062 · P1**　W18-625、629、643、646 和 619。拒绝请求后，H092 等确认，H070 数量为一但没有键，H091 已提交且无签名。旧 B 的[两端待办](../../scripts/frontend_acceptance/interaction_pending_pair.mjs) 六组均未完成，出现空标题或原卡。`d3fcc4a1` 和 `73e633b2` 逐版六组各 17 项。已确认的单项不能重现或遮住新问题，只有当前核对过的键可以作答。签名变化、手动关闭、取消加载和旧详情另走[模拟结果](../../rust-frontend/tests/fe13/interaction-count.test.mjs)，两版三核每核分别为 36、38 项。
- **I064 · P1**　F09-023、F15-005，W18-660、811、820、821。每 125 毫秒推进两个目标修订，持续 32 次，将 H070 交付延后 180 毫秒。旧 A、旧 B 及 `73e633b2` 在 2.5 秒和更新流结束时均未呈现审批。`ec9055de` 只用满足派发修订、目标、代次和当前授权的完整迟到页寻找可能的新键，只读 H091。预览不能作答、清锁、剪裁草稿或替代正式红点。三核各 67 项，行内与浮窗六次在 241～339 毫秒出现禁用预览，原输入焦点保持。H070 追上且详情完整才可答。[连续更新](../../rust-frontend/tests/fe13/interaction-stream.test.mjs)和[同组新增与撤回](../../rust-frontend/tests/fe13/interaction-stream-sibling.test.mjs)分别验证请求数和最终状态。该时间仅属合成输入，不能当作线上分位数。
- **I065 · P1**　W18-777、779、781～784、786、816～819。取消信号已发出时，如果下层仍不返回，共享读取的等待者会拖住下一代目录。`e6ee4a10` 保留调用者自身退出原因，单个取消不牵连同组，末个退出或整个范围失效才结束共享读取。同一份[状态测试](../../rust-frontend/tests/interaction-state.mjs)在旧版 48/55，修订版 55/55。旧 H070 成功后暂扣，切换连接，再将旧结果改成 401、403、404，使用[隔离 Python](../../scripts/frontend_acceptance/interaction_obsolete_pair.mjs)各六组均通过。新题和另一端保留，当前代真实拒绝处理另有状态测试。没有推断不遵循取消的底层传输会立即退出，W18-785 的期限独立核对。
- **I066 · P3**　旧 A 预览已出现，再切至新键 B。B 详情在途时浮窗撤卡，行内仍保留只读 A，未发现提交。`e6ee4a10` 对独立预览先清卡，保留已有正式问题和草稿的处理路径。行内、浮窗、同键新上下文和撤回通过三核各 27 项的关联回归。这里未把预览当作 W18-644 的已确认卡。
- **I067 · P1**　F09-001、F15-001，W08-010、W18-792～794。`ec9055de` 的真实启动六组中三次只完成 W18-792，双端待办与详情已到而首次活跃页为空，历史页闸门内一直无行。`ae513184` 对全新目标最多再取一次同代 H052，待办只能提示复查。首轮都空时沿用原历史页，同时观察匹配的完整待办。历史页先返回或被拒即结束补查，未核验的数据不能造行。[四种时序](../../rust-frontend/tests/fe13/catalog-startup.test.mjs)原 Chromium 0/4，修复后三核各 4/4。[目录状态](../../rust-frontend/tests/session-list-store.mjs)另有 13 个对照，含忽略取消、撤权、代次变化、恢复校验拒绝、历史先到及重复监听检查。

### 分版证据

| 最终提交 | 预验快照 | B 未压缩清单摘要前缀 | 隔离 Python 结果 |
| --- | --- | --- | --- |
| `05ab68e4` | `588349f0` | `6a3e43e521b6` | 勿扰 6/6，排序 6/6，撤权 4/6 |
| `d3fcc4a1` | `bf52b4c6` | `dd576e7d83f6` | 两端待办 6/6 |
| `73e633b2` | `b58334e5` | `1c750caff78b` | 两端待办 6/6 |
| `cdc82e28` | `1f472b73` | `1c750caff78b` | 目录拒绝 6/6 |
| `ec9055de` | `5ca34a9b` | `28b7f0810783` | 两端待办 6/6，双目标并发 6/6，启动 3/6，旧连接选取四项 3/4 |
| `e6ee4a10` | `4a6748f8` | `fe58f152fc87` | 旧代 401、403、404 共 18/18 |
| `ae513184` | `e08b65c7` | `a42aae69e6cf` | 四目标拒绝、双目标并发及启动各 6/6 |

复现使用已推送的最终提交。预验快照是本地提交前生成的临时 Git 对象。逐项比较，`4a6748f8` 至 `e6ee4a10` 只新增五个 Node 状态测试，运行代码、接口及 Python 夹具未变，其余各行整树一致。预验快照无需出现在远端。`ae513184` 本地检查包括领域 67、目录 289、运行时 60、HTTP 16、身份 11、恢复 17、交互 131，另过格式、资产、交互延迟、类型、架构、生产构建与预算。关联浏览器回归三核各 19 项。初稿多出 483 字节，统一重复错误构造后非终端非任务原始字节 1,449,441 / 1,449,521。中间检查曾因作用域模块导入无法在 Node 解析而失败，恢复领域层原类型导入后重跑。一次并行验证碰到构建清空输出，七项恢复测试未能启动浏览器。完成构建后串行复验。

~~~bash
set -eu
C=$(git rev-parse ae513184)
LAB=.local/fe13-check-b
PY=.venv/bin/python
SA=scripts/frontend_acceptance
"$PY" -B "$SA/fe13_lab.py" --lab "$LAB" prepare --frontend rust --commit "$C"
"$PY" -B "$SA/fe13_lab.py" --lab "$LAB" services --suite clients --jobs 1
for name in catalog_denied_pair interaction_targets_pair-case-startup interaction_targets_pair-case-burst; do
  "$PY" -B "$SA/fe13_replay.py" --lab "$LAB" --commit "$C" --jobs 1 \
    --case "$name-python" --case "$name-narrow-python"
done
~~~

每次使用此前不存在的隔离目录。全量批次保留早期失败，专项通过不重置其状态。`bb6c18ee` 的[索引核验](../../scripts/frontend_acceptance/fe13_observations.py)拒绝没有同内核检查的上下文标签、矛盾分母、运行版本和退出码。109 项 FE13 单元测试通过。抽取九个含失败的完整配对回放批次、两次双端服务批次和四份各 7,152 行的浏览器索引，核对可重算的计数。另四个分片缺少配对成员，保持不可汇总，需在完整任务集重新汇合。

<a id="fe13-cited-versions"></a>

## 2026-12-30 · FE13.14f 证据版本校验

对 `f5688cb1` 的[逐项结果](frontend-fe13-results.jsonl)独立核查。原检查只在当前工作树确认路径和范围。直接按产品或已有测试版本读取 Git 对象，933 条中 19 条缺少单独的版本信息。1,245 处引用中有 15 处在对应提交尚无文件，另 8 处行号超过当时文件长度。对照隔离检出元数据、实际脚本和报告提交，仅增加以下字段。未改原输入、结果、来源提交、限制或行序。

| 记录行 | 对照与定位 |
| --- | --- |
| 213，383～401 中的奇数行 | 原版 A 产品仍是 `9b68fa97`。W20-070 的测试检出是 `bcaa90db`，十项更新读取及设置是 `ea3f2327`。已逐文件比对隔离副本。 |
| 622～625 | 产品仍是 `173f72c2`。两组均使用与 `553df365` 内容一致的启动断流浏览器测试。该版本的单元用例另作补充，两组原浏览器反例各 0/6。 |
| 804～807 | Devtool 构建与中断验证的代码位置仍查各自提交。引用的[报告](frontend-fe13-build16.md)第 76～100 行写于 `828204d9`。 |

[导入器](../../scripts/frontend_acceptance/fe13_mapping_results.py)保留现有路径检查。每条证据默认在 `commit` 中定位，若有 `checkout` 则以检出为准，单独标明的 `testCommit` 优先。`reportCommit` 只覆盖 `docs/` 引用。逐一拒绝不存在的提交、文件和不完整范围。用 `git show <版本>:<路径>` 可以原样查看。新规则核查全部 1,245 处均能定位，[FE13 离线测试](../../scripts/frontend_acceptance/test_fe13_mapping.py)共 111 项通过，7,158 条 W 记录检查无新增。位置有效只说明可以追查来源，断言、执行环境和通过范围仍逐项判断。

<a id="fe13-opens"></a>

## 2026-12-30 · FE13.14f 用例前置条件、跨版本页面与旧计划

### 测试修改与反例

[整改登记](frontend-fe13-issues.jsonl)追加 I069～I073。本节测试修改所列的前端版本指隔离构建，探针预演均使用 `315a1e8b` 的 Python。三次 B 预演的前端源与 `ae513184` 一致，B 入口 `index-Bhjk-Nku.js`，工作台 `SessionWorkspace-C3NnD_90.js`。`e1b88b53`、`4df94f9e` 和 `1660dd03` 是预演树的本地编号，只在这里区分试验。可从正式的 `c4c3d1c8` 取最终脚本与同版静态资源，早期试验脚本不作为独立交付版本。

| 编号 | 首次证据 | 变更和复验 |
| --- | --- | --- |
| I069、I073 · P2 | 构造汇总自报退出成功、实际有失败，或仅用跨内核标记构造直接观察。账本另有[19 项版本定位缺失](#fe13-cited-versions)。 | `bb6c18ee` 按原状态、内核和任务复算。失败后重试不抹去首次失败。`787d5b62` 校验 Git 引用。未发现收集器曾输出上述合成矛盾。 |
| I070 · P2 · W15-095 等 | `026708b9` 的 Chromium 窄屏草稿运行耗时 30.351 秒且未收到报告。同条件重跑 25 项完整。单独延迟首条消息页和操作控件，能使响应等待先于外层等待拒绝，无法据此反推原空报告。 | [并行收集选择和首条响应](../../scripts/frontend_acceptance/draft_pair.mjs#L89)。保留成功状态、原等待期限和所有隔离、附件、重接与禁止重放断言。 |
| I071 · P2 · W19-463～465 | `c2a0663e` 进入准备断言时，A 有一次、B 有七次不满足联合条件。B 其中即时定位四次、重试路径三次。单独复现首笔 H052 为同作用域有效但不完整的快照，尚未送出计划。 | 仅[要求首个活跃目录已核验的测试](../../scripts/frontend_acceptance/plan_return_pair.py#L65)先用设备 WSS 和真实 GET 验证该目标的代次、完整性及唯一活跃行。原浏览器检查不变。不触发扫描，未将此预热当成冷启动或 Rust 证据。 |
| I072 · P2 · W18-811、812、816～818、820、823～825 | 启动回读和新修订重叠，首个回包不一定是应核对的请求。登录页已经空闲时，单靠等待页面空闲还会在版本推进前清除测试登录。另一种竞争是恢复到前台后首次请求已经覆盖第二次修订。 | [待办专项](../../scripts/frontend_acceptance/interaction_availability_pair.mjs)对本次目标的 H070 和目录请求观察 900 毫秒无活动后再触发。按修订和请求对象对应首个响应，同时监督 401、会话复查与版本信号。隐藏期间仍检查所有尝试，首个错误、目录抢先、原有业务期限和写入限制保留。 |

- `e1b88b53` 中草稿与定位原会话各组 18/18。同期待办 30 项中 A 30、B 26 取得完整观察。B 的登录过期桌面与窄屏、拒绝桌面、隐藏窄屏共四个未完成，均为 Chromium。报告与日志的原始失败保留。
- `4df94f9e` 待办两组各 30/30。受控反例中先让登录页空闲，随后将启动目录的第三次读取仅延后 25 毫秒，仍会在原修订上首先收到 401。另分别暂停真实 H070、H027，两次均能收到失败报告。
- `1660dd03` 使用最后的 900 毫秒局部观察，模拟恢复后将读取延后 485 毫秒，也能区分两次修订。Chromium、Firefox、WebKit 均覆盖桌面与模拟窄屏。两组各完成 30/30，分组审计均有 96 项浏览器检查，结果集 SHA-256 前缀为 A `a62289713e9e284d`、B `d3fde9603b43d0cc`。局部等待用于隔离此轮测试输入，无法保证任意负载下的网络空闲。

### 跨版本页面

[独立脚本](../../rust-frontend/tests/portable-live.mjs)的 SHA-256 为 `051acdc27b6511cb449a05b7005795a474a1ef263b7b0405b456e5dbf33e9f32`。旧页使用 `0a2e3791` 的原版，候选使用 `026708b9` 的新版。取两份已构建的独立公开目录，用新版 [prepare-portable-release.mjs](../../rust-frontend/scripts/prepare-portable-release.mjs) 打标，保留 73 项资源。逐个核对首页、构建标记、不同模块入口与 Service Worker。三核桌面 1280×800 和模拟触摸 390×844 合计 6/6。

旧页保留草稿，切换资源与运行环境代次，旧页重连。打开独立新页，先后选择 east、west、east 的同号会话。手机每次主动返回时核对空订阅和唯一高亮。验证旧订阅无效，当前订阅的初始帧、追加、重复帧和后续追加只形成一条消息，旧页没有新页正文。零命令、交互响应和会话生命周期写入。第 934～946 行分别登记 13 个 W 的部分证据。这是回环 HTTP 与模拟事件通道，未核对真实 WSS 授权、真实设备、已送出命令的服务恢复或发布回退。

### 计划和任务目标

[逐项结果](frontend-fe13-results.jsonl)第 947～985 行追加 39 条观察，涉及 21 个生效 W。`c2a0663e` 和 `8e7cf0ae` 对照 `9b68fa97` 的 Python，`026708b9` 对照 `e31dde22` 的 Python。B 21 条、A 17 条部分验证。A 另保留一个 I004 反例。具体入口和行范围见各条 evidence，未跨版本累计通过。

- W19-115、116、488、489 仅在正常合成重连、临时服务重启或空历史条件下核对。已有历史时验证了从标题栏打开，未将空历史的触摸入口外推到有清单的侧滑。`8e7cf0ae` 的 Firefox 两次在临时服务停机检查失败，原条件复测才各完成八项。
- W19-274 在管理权仍有效但缺模式修订时，三核双视口均保留编辑且禁用创建，直接提交也没有写入，修订恢复后可继续。旧题另把整个目标设为不可管理，B 四个旧版本各六次未等到预览内提示。W19-022 及 I047 要求撤下失效目标，未用前一个结果覆盖这组失败。
- W19-356 在 A 的六个早退反例中，追加已确认，控制与清单仍指向同一轮，上报号未变，界面提前报告结束。B 的独立上报用例核对等待、锁、重复上报新编号和恢复。W19-777、358 分别记录普通模式下新开或追加的澄清先结束场景。A 新开轮联合断言失败，仅取已核实的追加结果。
- 已替换的 W19-346 沿后继分开追踪。本批 W19-772 仅认第一笔生成方案，未代替 W19-773 或 774。仍要求旧按钮、提示词、旧计划布局的历史题继续保留原失败。W19-700 采用 I007 的待核订状态。

<a id="fe13-terminal-qa"></a>

## 2026-12-30 · FE13.14g～h · 终端、偏好和历史回放

### 固定输入与回读

A 的原版、Python、HTTP v2、事件和清单统一取 `315a1e8b`。B 的第一份检出是 `b302558d`。两组独立构建的资源清单摘要分别为 `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2` 和 `a42aae69e6cfa33fd200787d0769786ea3b4bd390ed3a1cad9c59eb2b29d0522`。B 后续修复按源码树分别记录。这里的 Python 使用临时状态、合成目标和独立设备。窄屏为触摸模拟。全量批次、旧反例及各自的重测结果分开统计。

- 双端先后打开同一运行会话。两组均覆盖 Chromium、Firefox、WebKit，每内核分别执行双桌面和桌面配窄屏。各 6/6，每次 15 个检查。核对待审批重放、重连、第二端拒绝、结构化作答、旧修订冲突、取消后的回执和两端最终消失。合成目标只收到明确提交的答复。对应 [W18-272、631、647、660、764、765、768](../../scripts/frontend_acceptance/interaction_pair.mjs#L275)。
- **I075 · P2**　W09-096、097、100 的旧偏好脚本在五秒内等错误。现行 H073 是十五秒。保留旧超时结果，[另测真实回包的交付与取消](../../scripts/frontend_acceptance/fe13_preference_pair.mjs#L122)。A 为 Chromium、WebKit 桌面和 Firefox 触摸，B 交换档位。6/6，每份 10 个检查。5.5 秒后仍只读且列表可用，十五秒前交付可解锁。再执行两次十五秒超时，首次静默，两秒后补读，第二次显示对应设备错误。28 秒再查未触发第三次，30.25 秒再查恢复，未写偏好。该预演与 `b302558d` 仅有五份前端进度文件之差。首帧 250 毫秒目标另计。

### 终端和按需入口

| 问题 | 原失败、修复和复验 |
| --- | --- |
| I074 · P1 · W23-014、015、016、369 | `b302558d` 在仅允许 Codex 的目标上隐藏已知摘要。`bc0d0f8f` 区分展示文本和可操作槽位。仅同一绑定且只收紧终端权限时保留已确认文字。握手、检查、窗口和实例标识清除，配置、账号或代次改变清除文字。三核各 63 项相关测试通过，历史菜单每核 28 行。Python 配对 6/6，重开后点击摘要没有检查连接、面板或忙状态。常规受限 Python 目录不主动提供旧槽位，本项使用受控投影。 |
| I076 · P1 · W23-008、W12-019、W20-046、047 | I054 处理的十个入口之外，另有终端、历史搜索、模型设置、额度四处触发双请求。`bc0d0f8f` 延迟 CSS 并只让首个模块请求失败，三核 12/12 出现第二次请求。`a0256061` 将四处纳入同一手动恢复规则，变更缓存散列。三核各 43/43，提示刷新，保留草稿、搜索词及可用焦点，终端关闭唯一预连接且零开窗帧。 |
| I076 的 Python 预演 | `a0256061` 同树 30 项中首次 25 通过，终端菜单 6/6，资源 17/18，模型状态 2/6。资源失败为 Chromium 触摸过期，未收集到具体断言，不能断定登录失败。原包单工重跑过期六项全过。模型状态四个失败单列处理。 |

[终端展示和约束](../../rust-frontend/tests/fe13/access-terminal.test.mjs#L290) · [迟到的样式](../../rust-frontend/tests/fe13/menu-assets.test.mjs#L113) · [真实页面重开](../../scripts/frontend_acceptance/terminal_menu_pair.mjs#L153)。`bc0d0f8f` 同树清单 `72609a22639651a4996eddc20394ab20ca25ae8112e1191f470dd67c5435b9e6`。`a0256061` 和 `0ccced6b` 同为 `9a230b46ac124fe5b1d2f88c76ea5026d147989d13fa8b44b58443b1f625f0aa`。后者未改变产品。前者构建预算的终端列表为 6,597/6,700 字节，gzip 3,086/3,100。非终端且不含任务模块为 1,446,306/1,449,521 字节。门槛未改。

### 历史验收的适用版本

- **I077 · P2**　`0ccced6b` 将 [无障碍检查](../../scripts/frontend_acceptance/fe13_coverage_runs.py#L202) 绑定到原版和新版各自的两份驱动。原版要求 10 组扫描和 8 个控制标志，新版 13 组和 9 个。每组须完成、命中已审查的顺序并且零违规。axe 的未决项仍需人工判断。原版没有新版的摘要焦点检查。错组、调换或缺失标志、删扫描及增加违规的反例均被拒绝。
- **I078 · P2**　历史局部适配器缺少 `readInteractionPreview`，提前中止批处理、编辑、阅读用例。`0ccced6b` 仅在实际提供该端口时补全缺失的绑定，保留显式替身。两个早期生成器按原摘要复现，未知版本拒绝。三核各跑 3 个文件、104 行断言，关联 24 个 W。未直接提升任何 W 的状态。
- 验收单测 114 项通过。用 `0a2e3791` 的同一组冻结材料重算。原先因错用九标志退出 2，新版完成 7,152 行并以 1 退出，仍有实际失败。预演与入库重算的观察摘要一致，均为 `e437b097468f60d8ede6b4c5d649263494465c4ed731394ee296c002483672d1`。退出 1 的索引只供诊断。

```bash
py=.venv/bin/python
tool=scripts/frontend_acceptance
"$py" -B -m unittest discover -s "$tool" -p 'test_fe13*.py'
rev=$(git rev-parse '0ccced6b^{commit}')
lab=.local/check-history-b
"$py" -B "$tool/fe13_lab.py" --lab "$lab" prepare --commit "$rev" --frontend rust
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine "$py" -B "$tool/fe13_lab.py" --lab "$lab" browser \
    --suite history --jobs 1 --cases --conditions \
    --match proof-early-batch.test.mjs,proof-mid-editor.test.mjs,proof-mid-read-state.test.mjs
done
```

<a id="fe13-upload-destination"></a>

## 2026-12-30 · FE13.14i · 工程上传目的地

**I079 · P0 · 前端可见的目录变化已处理。** I043 原本修正了一次回包的选取。增加同会话、同代次、同轮次的目录先到、旧控制后到，可以在原题之外重现误投。原版 A 在旧控制交付前就发起请求，旧 B 在旧控制交付后向已经变化的工程目录上传，隔离 SFTP 在新目录查到完整原件。`a0256061` 同树三核各有三项反例和三项正常对照。没有接触真实目录、设备或业务数据。

`11dbc81f` 要求目录与控制一致才可确认。已显示的提议保留旧目录和取消按钮。目录更新与正在查询的 H086 冲突时再读，旧值不能提前解除核对。每个原件写入前另读该会话 H086 并再次比对选择、身份写资格和目的地。这次单独读取不请求操作清单或身份接口。无法确认时不提交，不重放。对应 W16-160、162、178、179、186、191、192。可复查 [目录重排](../../rust-frontend/tests/fe13/upload-catalog-race.test.mjs) 与 [控制读的边界](../../rust-frontend/tests/commercial-ui/commands.test.mjs#L451)。

- 三种内核的 31 项上传关联回归各全过。10 项目录专项各全过，其中六项与前组重复。控制单测 29/29。额外四项检查无目录通知、批次中途变化、其他会话的响应和检查时取消。首版测试停用了启动所需的版本公告，导致页面未订阅，保留该轮错误。修正后仍不发布第二次目录变更。
- 同树资源清单 `9f097f6a6ad8928b665ab42db2fd28dc97032f34011412c4f4a92c66fdb1b179`。类型、架构、格式、依赖、身份、构建和预算通过。418 个源码文件，适配器外直接请求导入 0，身份 16 个位置 18 个引用。工程工作台预算 181,812/190,000 字节。非终端且不含任务模块 1,446,872/1,449,521 字节。
- 临时 Python、受控 SSH/SFTP 和 Chromium 初验覆盖先按确认、先变目录和服务先更新但浏览器没收到目录通知。新版均未发起 H101，两个临时目录均空。稳定双件按 H086、H101、H086、H101 执行，两份内容与原件一致，没有创建轮次。对应 Python 脚本与多内核复验单列。

**I080 · P0 · 等待接口和双后端联调。** 即使最后一次 H086 已经成功，此后到 H101 接收之前仍可发生服务端目录变化。隔离实验将旧 H086 回包延迟交付，直到服务端更新到新目录，期间不向页面交付新目录。`11dbc81f` 同树实测 H101 返回 201，原目录空，新目录有同字节原件。稳定对照落在原目录。此反例阻止整体放行。

[H101 现有输入](../../backend/codex_rc/server/project_files.py#L162) 使用目标、会话和连接代次定位，没有预期目录。服务端复核开始上传与完成上传时的一致性，缺少用户选件时的预期目录。建议主线在 H086 提供绑定目标、账号、会话、连接和目录版本的不可混用标识，H101 在接收内容前与最终提交前核对同一标识。不一致时拒绝且两处都没有新文件，页面提示重新选择。具体字段、老客户端兼容及返回状态交主线确认。Python 与 Rust 需在相同反例下复验。本分支未改变主线契约或正式清单。

## 2026-12-30 · FE13.15 · 联调与受影响场景

[前端复验记录](frontend-fe13-feedback.md)保留 007～011 的适用版本、问题逐项分类、复现与建议。追加 I081～I089 和 79 条分版观察，其中 A 21、B 42、模拟 16。向 34 个 W 追加证据。正式清单和六条历史替换关系未改。

截至本阶段 89 项中，71 项前端已修，5 项原版差异，3 项原版复现且 B 通过，5 项验收冲突，3 项待核订，环境受限与依赖后端各 1。前端已修含测试修订，不能等同于跨端验收关闭。I056 仍有取消导航后的异常，I080 等待目录绑定契约，I084 涉及整台目标不可管理后的预览保留范围。四组总体验收及放行由联调另行核对。

## 2026-12-30 · FE13.15a · 独立构建和失败追溯

产品固定在 `2a380d0d`，原版前端与 Python 均为 `315a1e8b`。下列验收工具修订没有改变 `rust-frontend/src`，产品树摘要为 `5d801c4dcd61e087e1987c88c1b2d8b8ac8c96ac`。实际测试入口仍按每条记录的版本确定。[问题记录](frontend-fe13-issues.jsonl)第 90～93 行和[分版结果](frontend-fe13-results.jsonl)第 1099～1110 行分别记录工具与产品的适用范围。

### 独立构建 FE13-I090

- `2a380d0d` 选择原版 Python 和新版前端运行 Devtool 的 `test`。第一次未显式启用在线审计，流程停止。启用 `RC_ONLINE_AUDIT=1` 后，120 项 FE13 单测有 1 项报错。该构建只检出所选 Web，原版 `frontend/package.json` 不在工作目录。
- [无障碍验收](../../scripts/frontend_acceptance/test_fe13_accessibility.py#L23)在这种检出中按照已核对的清单版本，读取 Git 中原版的包定义、无障碍入口和控件用例三份输入。测试对象仍是选中的前端。原版对象缺失时明确失败，完整检出直接读取两套实际文件。
- 分别按 `5612a157` 和 `34a7b3dc` 的完整 Git 树生成隔离检出，保留提交对象，工作目录排除 `frontend`。设置 `RC_TEST_FRONTEND=rust-frontend`，修复前 140 项中 1 项出错，修复后 141 项通过。`34a7b3dc` 的 Devtool 任务也通过这 141 项。此处只记录该步骤。

### 关联失败和后继交互 FE13-I091

[逐号汇总](../../scripts/frontend_acceptance/fe13_observations.py)保留每组退出状态。`5612a157` 新增两份可由私有原始文件复算的脱敏记录，`c7f0c646` 增加[逐号行号查询](../../scripts/frontend_acceptance/fe13_mapping_results.py#L150)。三份 JSONL 文件用途不同。

| 文件 | 能回答的问题 | 判定限制 |
| --- | --- | --- |
| `observations.jsonl` | 每个生效 W 在 A/B 各入口和内核有何观察 | 直接命中不自动等于完整功能通过 |
| [`python-failures.jsonl`](../../scripts/frontend_acceptance/fe13_failures.py) | 曾失败的服务或回放任务属于哪组，初次失败、丢弃和重试分别有哪些 W | `referenceW` 是预期范围，`stageW` 是阶段标记，`discardedW` 是未采信的断言。只有 `observedW` 表示对应尝试取得观察 |
| [`web-records.jsonl`](../../scripts/frontend_acceptance/fe13_web_records.py) | 浏览器批次、测试个数、跳过与失败的 TAP 序号、无法采信的运行命中 | `ineligibleHits` 表示无效批次内的命中，无法直接归因给某个 W |

- 两份补充表的首行为头部，引用的 `line` 从第 2 行开始。`attempt` 从 1 开始，按同组同任务计数。查询 F 仅展开其生效 W，历史编号只走后继关系。没有关联记录也不代表通过。
- 22 个修改单项关系再重算摘要的反例中，补强前有 14 个未被拒绝，补强后 22 个全部拒绝。四份历史候选按原运行数据重算的 8 份补充表逐字节一致，交叉指定候选的 8 次校验全部拒绝。下表各候选的原始审计退出码均为 1，按版本分列。
- 在 `026708b9` 上用 6 个 F、6 个历史 W 和 3 个生效 W 查到 548 处引用，按文件、行号、组别、尝试序号和字段逐一反查一致。查询有重复引用，不作覆盖数。追加后共 143 项 FE13 单测通过，1,442 个 F、7,152 个生效 W、6 个历史 W 的静态映射可复算。

| 候选 | 曾失败的 Python 任务 | Web 批次 |
| --- | ---: | ---: |
| `c2a0663e` | 524 | 226 |
| `8e7cf0ae` | 529 | 367 |
| `0a2e3791` | 515 | 365 |
| `026708b9` | 533 | 366 |

公开校验限定在同版来源、摘要和内部关系。原始浏览器标题、输入和日志保留在隔离环境。独立核验实际执行需在 `fe13_failures.py --check` 加入原 `--manifest`，在 `fe13_web_records.py --check` 加入原 `--a` 与 `--b` 审计文件，重新投影后比较字节。单独校验脱敏文件无法排除同时改写所有文件并重算全部摘要的情况。

### 冷启动与重发确认 FE13-I092～I093

- F22-002、W24-349。Chromium 模拟 390×844，删除服务工作线程接口。[原题](../../scripts/frontend_acceptance/bootstrap_pair.mjs#L141)在真实隔离 Python 上分别核对接口、注册次数、部署和能力响应、身份读取。A 首轮 28/28，B 前两次只完成前 20 项。B 第三次原入口 28/28，报告与独立副本相同。两次原始失败无分项日志，保留环境受限。
- 另两次冷启动观测中，浏览器对启动样式表报告 `ERR_TOO_MANY_RETRIES`，随后触发[一次资源恢复](../../rust-frontend/src/main.ts#L10)。其中一次相对于启动，199 毫秒发起 CSS 请求，255 毫秒失败，1813 毫秒重新导航，1942 毫秒 Python 首次收到该 CSS。重载后部署与能力各两次 200，身份一次，零注册、零写入。四次探测违反原题两次的要求。未放宽断言，也没有据此判定前两次同因。
- W17-122、W17-156、W22-110。Firefox [历史题](../web-feature-inventory/tests/delivery-scope.test.mjs#L45)在重发确认框打开后模拟东侧目标离线，发布同代次修订。整组第 44 题等待 5 秒超时，未走到写入断言。原文件独立复跑 6/6。原日志没有离线目录抵达时间。
- [固定时钟](../../scripts/frontend_acceptance/fe11_directory_clock.mjs#L103)三核共 15/15，覆盖账号、配置与三种离线时序。两目标、五目标和接近到期时，首个变更至目录读取分别为 6000、7500、250 毫秒。再次发布修订不推迟截止时间。离线目录到达后关闭确认，消息只尝试一次。[写前核对](../../rust-frontend/tests/fe13/access-boundaries.test.mjs#L158)另有 9/9，覆盖离线、撤权和确认时才发现撤权，均未发第二个 POST。这部分使用模拟接口。保留历史等待时间和[目录间隔](../../rust-frontend/src/application/runtime/useWorkspaceRuntime.ts#L44)，不以专项结果替换原组超时。

复验用未使用过的隔离目录。A 独立建立 `--frontend origin`，仅运行适用于原版的任务。以下 B 命令分别记录退出状态。

~~~bash
SA=scripts/frontend_acceptance
PY=.venv/bin/python
C=$(git rev-parse 2a380d0d)
LAB=.local/fe13-recheck-launch-b
"$PY" -B "$SA/fe13_lab.py" --lab "$LAB" prepare --frontend rust --commit "$C"
"$PY" -B "$SA/fe13_replay.py" --lab "$LAB" --commit "$C" --jobs 1 --case bootstrap_pair-python --engine chromium
PLAYWRIGHT_BROWSER=firefox "$PY" -B "$SA/fe13_lab.py" --lab "$LAB" browser --suite history --jobs 1 --conditions --cases --match delivery-scope.test.mjs
(
  cd "$LAB" || exit 1
  for engine in chromium firefox webkit; do
    PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=1 scripts/frontend_acceptance/fe11_directory_clock.mjs
    PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=1 --test-name-pattern=W17-122 frontend/tests/fe13/access-boundaries.test.mjs
  done
)
~~~

<a id="fe13-r14"></a>

## 2026-12-30 · FE13.15a · 第一份完整 A/B 对照

检出 `b302558d2a668e7209625077e6f33e460dc6140b`，B 的 `rust-frontend/src` 最后变更为 `ae513184`。原版 A 和两组 Python 为 `315a1e8b`。每组独立导出、安装和生产构建，各有临时状态与合成目标。浏览器使用桌面和模拟触摸，未操作个人会话或真实终端。本节是修正前的对照。后续提交另计。

| 口径 | A | B |
| --- | ---: | ---: |
| 公开资源摘要前缀 | `d69bf4ab4847` | `a42aae69e6cf` |
| Web 整批有效 / 失败 / 有跳过且无失败 | 87 / 110 / 5 | 111 / 47 / 6 |
| 历史测试文件，每内核 | 215 | 215 |
| Chromium / Firefox / WebKit 对生效 W 的直接观察 | 3,390 / 3,800 / 3,734 | 4,198 / 4,150 / 4,475 |
| 至少一浏览器直接观察 / 三核均直接观察 | 3,815 / 3,362 | 4,810 / 3,486 |
| 所有关联 W 均有三核直接观察的 F | 198 | 190 |
| Python 历史回放末次获得预期 | 2,239 / 2,556 | 2,436 / 2,556 |
| Python 服务专项获得预期 | 503 / 558 | 552 / 552 |
| 至少一种有效观察 / 无有效观察的 W | 6,333 / 819 | 6,740 / 412 |

- 三个内核取交集，单列 Node。两端都有 500 个 F 没有生效 W，另查[独立功能](frontend-fe13-independent.tsv)。有效批次的覆盖、服务检查、全组退出以及功能验收是不同口径。A 的 430 条直接浏览器观察在 B 没有直接浏览器观察，反方向为 1,425 条。某些观察由同批其他题失败关系影响。不能按两边相减得出净新增功能或退化个数。
- 按任务名合并回放，2,181 条两侧均取得预期，255 条仅 B，58 条仅 A，62 条两侧均未取得预期。B 记录 133 次失败，涉及 130 个任务。重跑 13 个，其中 10 个取得预期，3 个再次失败。末批 W16-214 的两次 Firefox 401 判断首败，原样重跑两次取得预期。原复合断言不足以区分 H086 先拒绝和 H101 拒绝。
- B 末次 120 个失败中，47 个超时、37 个断言、16 个无报告、12 个异常、8 个与历史预期不同。仅 A 取得预期的 58 个中，12 个为旧终端管理入口，6 个为终端菜单，另有读取失败后预览、目录翻页、目标权限、设置恢复等。W20-010、W21-007 和上传焦点另查下节，旧题保持原判。
- B 历史题和工作台共 56 处失败，22 个不同标题，与 A 同内核同题比对，26 处 A 通过，21 处 A 在同一位置失败，9 处 A 在另一位置停止。后续对合并批次另行拆分观察，首批失败不会改记为通过。

### 摘要和复算

按[复现入口](#复现入口)分两组运行。保留本次原始输入和每次退出，审计退出码为 1。生成的 7,152 行观察、502 条曾失败的 Python 任务和 366 个 Web 批次已分别离线校验、从原始文件重建并逐字节对照。下列摘要固定此次观察，不承诺较晚重跑的执行时序及结果相同。最终交接只附修订候选的完整脱敏索引。

| 文件 | SHA-256 |
| --- | --- |
| `observations.jsonl` | `11bb69621d4134251a8899121ac17e6529ec9bcb4f6fa4c2b72f28f811096495` |
| `summary.json` | `117977f087ff13601d0b437acbf0553df7d3665790fbe41e8232716d7ef6b2c8` |
| `python-failures.jsonl` | `271cd0d0a83eee6a1a4692ca39c16bfd5ef171960ffc2936ba667a51eb85b746` |
| `web-records.jsonl` | `f27f2f69a1f40a80df62c5d3b76057d6664c59fb91304b4eda26a54a91ee6fd5` |

<a id="fe13-candidate-ba54348a"></a>

## 2026-12-30 · FE13.15b · 分项修正与复验

**修订候选**为 `ba54348aacb108bb61042749247424e5ea2387e1`。主线、A 和两组 Python 均固定 `315a1e8b986f4692015035fe19a591ed0c86f46a`。前端分支不修改主线前端、Python 或正式清单。真实触摸设备、实际工作会话、长稳与生产发布均未执行。

各次修订的原始输出分开存放。对未提交时运行的用例，按 Git 树核对与正式版本的对应。若只复验页面，则核对前端子树和构建摘要。下列散列是同次独立生产构建的公开资源清单前缀，不能用于识别别的构建入口或可执行文件。

| 正式版本 | 前端来源及摘要 | 当次证据 |
| --- | --- | --- |
| `723cac70` | B `a9d677ae3928` | W20-010 同输入 503 与恢复 |
| `22caed21` | B `1eb7936f54e7` | 真实 Python 拒绝与前端流程图取消 |
| `465c2539` | B `0e630a6520bb` | 控制读取和未决操作，旧版按相同输入复现 |
| `b6d4a542`、`b7b66b37` | B `0e630a6520bb` | 只增补验收，单独复核各批输入及响应 |
| `ba54348a` | A `d69bf4ab4847`、B `11563b2dd580` | 两侧同检出，各 6 场双端先导、90 项浏览器检查，无跳过。三核桌面与模拟触摸。后续大批结果另计 |

### 目录、操作和投递

- **I094**　在会话已选中、控制已核验后使目录查询返回 `TARGET_READ_UNAVAILABLE` 503。原 B 三核在目录状态真正更新后均缺只读状态栏。`723cac70` 保留不可用提示，隐藏旧模型和额度，禁用设置。隔离 Python 双视口三核共 6/6，恢复目录后显示已核验信息。另验 403 清退等合成用例 45/45。普通 HTTP 503 可进入传输重试，未用它代替业务错误码。
- **I095**　`651a2369` 按发送点击和写入事件界定本次 H086。共享 Python 回执三核各 6/6。额外在 Chromium 注入点击前同址取消，分别在监听建立前后注入都能选对。两种错版反例仍失败。此前 `34a7b3dc` Devtool 的空响应缺少同等时序，保留失败。
- **I096**　未知或明确被拒的操作与临时控制读取失败原来共用错误字段。`465c2539` 保留当前操作的结果，成功重读后仅撤下临时错误，切到同原始会话号的另一目标时不保留错误或草稿。旧 B 三核桌面均在恢复时失败。新 B [浏览器与服务对照](../../scripts/frontend_acceptance/fe13_receipt_guard_pair.mjs)双视口 6/6，各 10 项。H086 和 H068 的拒绝交付为合成，实际 Python 原操作仍未决，原目标写一次，另一目标零次。命令用例 33/33，所属操作回归 114/114。
- 最终回执对照之前有三批各 5/6，分别停在 WebKit 的暂停展示、恢复等待以及 Firefox 的拒绝场景。第三批原样复验仍失败。另观察到发送后重读曾在按下与点击之间禁用按钮，不能把没有分发的点击计为成功。最终题先核实发出后实际目录及控制回包，再核启用的按钮、实际写入、卡片撤下及恢复结果。各次原输入保留。
- **I039** 的历史题要求未接入时立即显示三条失败气泡。`b7b66b37` 在独立题增加 W17-067 和 W17-053，保留 W17-070、071、072、086。B 三核双视口 6/6，每场 10 项。A 各完成前五项，均停在 W17-086 的暂时隐藏条件。设置恢复同版各侧 6/6，每场 9 项，包含 W20-205 的具体错误、W20-209 手动再应用前的三项读取和 W20-206 的面板、待核对状态。旧题未考虑关闭时入口已禁用的情况。没有修改原题预期。
- **I098**　`dde6a50c` 绑定发布后首个目录请求，`d2fd6c20` 增加[可复核的先到、迟到和缺失对照](../../rust-frontend/tests/fe13/access-terminal.test.mjs#L68)。三核各 29/29。记录每次请求顺序、响应状态和测试权限值。缺失时必须超时，未完成的关闭等待撤销。独立副本故意改错新响应的管理标记，三核各保留一次原始断言失败，无额外未处理超时。只核模拟终端，不连接真实 SSH。

### 附件焦点与其他分项

- **I097**　目录变化使超限确认禁用时，原版和修复前的新版均会失去按钮焦点。`e062a779` 在禁用前移向取消，原已在其他控件时不移动。焦点与顺序回归 45/45。
- **I101**　选择文件后读取期间发起按钮禁用，关闭提议时可能无处恢复。在[读取跨帧的独立题](../../rust-frontend/tests/fe13/upload-return-focus.test.mjs)中，修复前每核 2/5。取消、Esc 和遮罩每次都在回焦断言失败。`ba54348a` 在附件读取前记录焦点，弹窗打开前页面焦点已丢失才提供原控件。复用弹窗已有的可见、可用、未脱离、无其他焦点检查。三核共 15/15，覆盖后选输入框与粘贴。其余关联回归 138/138。联调原题输入在前端私有副本补测 39/39，含模拟触摸，共 27 次实际触发按钮被禁用后失焦。这项修正与 I080 分开评估。
- **I030、I074**　首份 A/B 对照中，B 的 3 项资源差异只有拦截计数从 2 次变为 1 次。按整份原回执检查，W19-469、471 分别保留 4、5 项检查。`b7b66b37` 的[脱机诊断](../../scripts/frontend_acceptance/fe13_task_asset_difference.py)可显式指定 `--case release`。仅计数不同仍退出 1。另 6 项终端菜单超时停在受限摘要等待，属于 I074 修订前。
- W19-357、358 真实计划拒绝两侧各 6/6，确认预检后权限改变时不会启动原生轮次。W13-144、148 流程图切换三核通过，点击时仍有作业运行，新目标第一条历史请求前已取消，旧占位为零，显示可复制的回退源码。W19-105、108、778 在 `2a380d0d` 另核 53/53，含旧读取晚到、空闲保留、两类修订。恢复事件由合成触发，不代表后端重启。
- W22-149 旧题记录 HTTP 单次 25 秒。在 `465c2539` 的 Chromium 桌面，H079 严格题调用方、请求层及取消均为 12 秒。W20-001、054 旧题 Chromium 窄屏仍在第 103 行超时，等待初始控制可用的独立题 8 项通过。W12-226 WebKit 窄屏原题 10 项通过，原有空报告无可定位断言。

<a id="fe13-quota-navigation"></a>

### 额度读取与重连

I099 对应 INT-060。`b6d4a542` 的 A、B 以原服务、合成 App Server 和真实浏览器核查 H064、H070 和事件通道。第一次 200 回包仅截去最后一个字节。按是否发生导航及实时连接是否中断区分三种输入。保留原首消息用例的 10 秒断言，也保留本次重连时两次浏览器请求事件相隔至少 30 秒的断言。

| 输入 | A | B |
| --- | --- | --- |
| 不导航，三核双视口 | 6/6 | 6/6 |
| Chromium 桌面与窄屏，导航 204，连接存续 | 2/2 | 2/2 |
| Firefox 桌面与窄屏，导航 204，同时断开并重连 | 桌面 29,976 毫秒，重试 29,961 毫秒，两次未达条件。窄屏 30,085 毫秒通过 | 30,065 和 30,133 毫秒，2/2 |

不丢失事件连接时，原读取在总时限内补读，页面、身份和目标代次未变，显示 88%。连接也断开时，收到中断后的旧读取必须按 W20-066 撤下。两端均看到 29.5 秒时还没有新额度请求。Playwright 测的是两次请求事件的到达时间，状态模块在发送之前已经记录 `attemptedAt`。不能用其中一个替代另一个。为单独核对 `W20-057`，`b7b66b37` 的[固定时钟](../../scripts/frontend_acceptance/fe13_quota_clock.mjs)向两版实际状态模块注入断线及普通拒绝。两侧各 2/2，29,999 毫秒不重新读取，30,000 毫秒放行。新版[请求与状态组合测试](../../rust-frontend/tests/fe13/quota-navigation.test.mjs)另验 7/7，包括换设备、换代、401、403 和 350 毫秒退避。以上均不覆盖 H096 发送及 H108 首消息读回。

### 生命周期与终端退出

`b6d4a542` 两组分别使用导出的唯一前端、临时 Python HTTPS、内存 SSH 及 App Server。合并上表及本节的单独命令共 59 次，含复跑与反例。A 取得预期 27 次、失败 2 次。B 取得预期 28 次、失败 2 次。没有将它们混入 2,556 条历史输入。

- [生命周期](../../scripts/frontend_acceptance/fe13_lifecycle_pair.mjs)两组各 12/12。批量锁场景分别有 27 个桌面或 22 个窄屏检查，加 1 个服务检查。归档和恢复各暂停一次，原按钮仍处于锁定状态，服务端分别收到两次原生操作。新建拒绝场景各有 14 个浏览器与 2 个服务检查。已选目录复查时元数据返回符号链接，未派发原生创建。原目录、名称、模型和推理强度可继续编辑，操作记录只有同号拒绝一次。
- [终端退出](../../scripts/frontend_acceptance/fe13_binding_exit.py)核对浏览器内核、输入、视口、菜单、进程退出和服务后置条件。A 手动关闭 6/6。B 自动退出 5/6，Chromium 桌面有一次在首个通道打开前退出，报告定位至登录阶段，尚无足够信息判断具体语句。相同输入复跑成功。每次成功均使用两个不同模拟实例、两条已释放连接，输入 0 字节。B 以旧手动关闭入口单独跑 Firefox 桌面，浏览器退出 1，无报告，有未捕获异常、路由读取、目标关闭和调用栈标记。仅建立并关闭一条通道，服务后置失败。该结果不解释全部历史空报告。

### 分项复跑

下例复验修订候选。重建较早的分项时选取上表对应的完整提交，使用新目录，不复用已完成实验室的同名输出。每项独立统计退出和输出，A 的 `detached` 及旧手动退出可能失败。三核分别设置 `PLAYWRIGHT_BROWSER`，窄屏场景在相应命令后增加 `--narrow`。

~~~bash
py=.venv/bin/python
tool=scripts/frontend_acceptance/fe13_lab.py
rev=ba54348aacb108bb61042749247424e5ea2387e1
lab=.local/fe13-review-15b
"$py" -B "$tool" --lab "$lab" prepare --frontend rust --commit "$rev"
"$py" -B "$tool" --lab "$lab" services --suite clients --jobs 1
export PLAYWRIGHT_BROWSER=chromium
for item in status-unavailable plan-refusal receipt-guard detached settings-focus
do
  "$py" -B "$tool" --lab "$lab" "$item"
done
"$py" -B "$tool" --lab "$lab" lifecycle --case round
"$py" -B "$tool" --lab "$lab" lifecycle --case rejected
"$py" -B "$tool" --lab "$lab" binding-exit --menu automatic
"$py" -B "$tool" --lab "$lab" quota-navigation --case body
"$py" -B "$tool" --lab "$lab" quota-navigation --case steady
PLAYWRIGHT_BROWSER=firefox "$py" -B "$tool" --lab "$lab" quota-navigation --case reconnect
node --test "$lab/scripts/frontend_acceptance/fe13_quota_clock.mjs"
"$py" -B "$tool" --lab "$lab" verify
~~~

原版用 `--frontend origin`、终端用 `--menu manual`。保留原件失败可单独运行 `PLAYWRIGHT_BROWSER=firefox "$py" -B "$tool" --lab "$lab" binding-exit --legacy`。另见[联调 015 与追加对照](frontend-fe13-feedback.md#fe13-integration-015)。

### 账本

本批新增 8 个问题、74 条分项记录与 43 个生效 W 的前端进度。现有 101 项问题中前端已修 79 项，验收冲突 7 项，原版差异 5 项，待核订 4 项，原版复现且 B 通过 3 项，环境受限 2 项，依赖后端 1 项。按最早严重性为 P0 九项、P1 三十七项、P2 五十三项、P3 两项。未解决的 P0 是 I080。按问题归属计数，前端已修包含验收工具修正。

1,184 条分项记录涉及 720 个不同 W，1,683 处版本化证据位置可定位。记录含原版对照、修复前问题、重跑和部分验证。显式追加到前端进度的 FE13 记录覆盖 675 个不同 W。进度账本保留 7,152 个生效 W 和 6 个已替换编号。前端进度仅追加，不用各版本的记录行数推导最新通过数。

<a id="fe13-first-backoff"></a>
## 2026-12-30 · FE13.15b · 首次退避与批次完整性

**I103 · P2 · 全量验收。** 在 `b302558d` 的清单副本中删除 B 组 35 个 Python 回放批次里的第 31 个，原始目录未动。遗漏的 5 次运行中 3 次失败，所有任务在别处都能找到。旧工具仍生成 7,152 行观察，B 组回放累计失败从 133 降到 130，末次失败由 120 变为 122。

[完整性修正](../../scripts/frontend_acceptance/fe13_evidence.py#L254)于 `397bd0be` 交付。全量聚合与 [Python 失败追溯](../../scripts/frontend_acceptance/fe13_failures.py#L379)分别在采集前后核对各自通道的实际目录集合。漏列副本均以 2 拒绝，前者不生成新结果。完整原件再算的 `summary.json`、`observations.jsonl` 逐字节一致，失败表校验通过，完整原件仍以 1 报告验收失败。已有五版清单均未发现同类漏列。检查只覆盖当前实验目录下仍存在的批次，各自使用独立目录，不能证明历史上从未移走原件。

**I104 · P2 · F23-046、F23-047 · W22-153、W22-164。** 原 [工作台时序测试](../../rust-frontend/tests/recovery-frame.mjs#L136)在第 7 秒中断读取，第 10 秒轮询时已在等待绘制。将中断移到 9950 毫秒后，恢复请求于 10250 毫秒到达，早于首个 350 毫秒退避结束。原版会先拿到浏览器登录锁并发出 H027。失联监听器同步请求身份时也能复现。

- `ba54348a` 在追加 13 项输入后通过 54/62。初版补丁通过 62/62。再让两次读取相隔 250 毫秒，发现有效绘制之后仍要等待同伴，增加[错开读取的反例](../../rust-frontend/tests/http-transport.mjs#L1025)后是 62/63。
- `076b13cf` 在[失联通知之前](../../rust-frontend/src/adapters/http/client.ts#L340)登记尚有绘制预算的 GET，同组一次有效绘制即可释放。取消、设备换绑和调用方截止时间仍生效。合成工作台 10900 毫秒恢复绘制后只核验一次，期间写入被拒绝。无新增计时器、补发写入或放宽退避上限。
- 最后两文件 63/63，完整 HTTP 64/64，身份协调 11/11、恢复 17/17、FE13 400/400。架构测试 11/11，418 个源码文件，适配层外无直接请求导入。身份预算 16 处 18 项，固定性能夹具、类型、格式、生产构建及包预算通过。前端验收 Python 单测 159/159，候选源码映射无未决定位。
- 同一前端树 `a674ce430bdf061f97b2d9fd19cc33a273756bf2` 与 Python `315a1e8b` 的独立预验。Chromium、Firefox、WebKit 各桌面与窄屏，双客户端 6/6，共 90 项。WebKit 首条确认后立即刷新并让额度读取保持在途，950、1800 毫秒各两视口，共 4/4。本轮未对真实设备作结论。

此前 `ba54348a` 的 WebKit 相同在途场景在 950 毫秒窄屏一次出现旧页身份读取错误。未保留可定位到本次竞态的时间线，I056 不关闭。该版取消首次导航后再重载的比较中，分别延迟响应头、成功响应正文，在 950、1800、4000 毫秒的两个视口均通过，两种 5400 毫秒输入各有 2 次未过。超过 5 秒现有限制的尝试仍计失败。

本批追加 2 条分项记录。现有 104 项问题中 82 项前端已修。1,186 条分项记录的 1,689 处证据位置可在对应提交定位，未提高整条交互的验收等级。

<a id="fe13-owner"></a>
## 2026-12-30 · FE13.15b · 排序归属、配色和上传过期

### 同号会话的排序

**I105 · P0 · F09-065～067、071 · W09-116、214～216。** 在一个目标等待已读写入时开始跨目标排序。另一个目标换了账号，原始会话号和同层次序保持不变。旧代码只检查次序。原版与 `ba54348a` 重构版的第一组 12 个合成状态用例各过 6 个。Chromium 在旧重构版也捕获到旧手势的 H114，包含新账号修订 7 和另一目标的修订 1。只验证了客户端会发出该请求，未向实际账号写入。

- `f4df509c` 在[拖动和等待前](../../rust-frontend/src/features/catalog/sessionReorderStore.ts#L38)记住每个参与者的绑定。改账号、丢失权限后恢复或重新接入都使旧手势失效。同一账号刷新仍使用最新修订。每次[偏好写入](../../rust-frontend/src/features/catalog/preferencesStore.ts#L147)持有自己的占用，旧写入结束不得释放后一笔。
- [键盘实测](../../rust-frontend/tests/fe13/order-account.test.mjs#L78)等待已读后检查没有旧 H114，排序方式仍为最近，下一次手势才写入一次。Chromium、Firefox、WebKit 各跑新旧账号与偏好两文件，各 12/12，含重复的 Node 用例。状态相关 77/77，完整会话列表 304/304。另在隔离导出用 8 个合成输入复查双目标同时等待、无关目标退出、冲突重读和账号换回，均过。
- **I106 · P2 · F09-074、068 · W09-239、241。** H114 丢失回执后第一方先补读。第二方尚在读时第一方重新接入，旧失败提示可能显示在新账号上。[回读结束后再核实绑定](../../rust-frontend/src/features/catalog/preferencesStore.ts#L185)，不向同组其他目标转移提示，保留用户后选的标题降序。[同账号刷新与重绑用例](../../rust-frontend/tests/session-list-store.mjs)分别核对提示保留和丢弃。旧 I100 的 11 秒超时缺少相同时间线，仍待核订。
- 首次打包偏好包 gzip 为 2380 字节，随后三次分别为 2319、2318、2325，均超出 2300。去掉重复占用记录，[静态压缩](../../rust-frontend/scripts/compress-assets.mjs#L17)沿用已有依赖，128 KiB 以下增加一次 Zopfli 候选，较大文件仍为三次，保留更小结果。相同源码下 115 个公开文件逐字节相同，83 个共有 gzip 中 79 个减小，合计少 7750 字节。新增一组满足原节省要求的 CSS 压缩件。最终偏好包 4633 / 5000 字节，gzip 2276 / 2300 字节，预算未变。

### 跟随系统的配色

**I107 · P2 · INT-066 · F21-001～003、005 · W24-006、120～123、149、214。** 系统颜色已经切换，媒体通知尚未到达，保存跟随系统的设置先返回。这时两版均可解析为旧颜色。分别在两个方向控制通知先后，修前的两个新增反例均失败，两个原有对照通过。`aa51dfd1` [按媒体查询的当前值解析](../../rust-frontend/src/features/settings/useWorkspaceAppearance.ts#L39)，旧通知只触发重新读取。显式配色保留，卸载解除监听。

[状态用例](../../rust-frontend/tests/session-list-store.mjs#L409)与原对照 4/4，完整列表 306/306。[多页验证](../../rust-frontend/tests/tab-sessions.mjs#L278)等模拟接口返回后再断言，同时取根节点、外框颜色、配色方案和系统媒体值，还核对历史项和指定浅色。多页及主题两个脚本均 3/3。原版打包时的多页失败在同版本重跑曾通过。不能据此确定历史失败原因或推断真机闪屏。

### 上传过期的两个位置

**I108 · P2 · INT-067 · F11-026 · W16-214。** 原网络用例按首个成功的 H086 安排临时登录失效。`ba54348a` 与追加用例的预验都出现过 Chromium 桌面版 `transfer` 报错，分别是 11/12，单独原样重跑均通过。另取私有副本只记录端口名、状态和顺序，4 次中有 1 次观察到先由独立刷新得到 200，目录预检随后返回 401，H101 零次。其余 3 次是目录 200、H101 一次并返回 401。历史失败没有这种端口记录，不直接认定同源。

`9ea88496` 保留原网络用例。新增的[端口核对](../../rust-frontend/tests/fe13/upload-observer.mjs#L72)只适用新版 Web。选好两个原件前另发一次同地址的控制读取，核对它正常返回同一目录。对[原件字节、调用顺序和实际失效响应](../../scripts/frontend_acceptance/fe13_upload_expiry_pair.mjs#L87)分别断言。失效事件须为一次，随后新发的 H027 确认匿名，工作台撤下。服务夹具[独立核查](../../scripts/frontend_acceptance/upload_receipt_pair.py#L21)没有残留文件、消息或新轮次。

| 输入 | 目录端口 | 文件端口 | 三内核两视口 B 组 |
| --- | --- | --- | --- |
| `owned-control` 在目录预检前使临时登录失效 | 401 | 0 次 | 6/6，仅为前置失败对照 |
| `owned-transfer` 确认目录后使临时登录失效 | 200，未取消 | 首件 401，无第二件 | 6/6，W16-214 |

两组都由隔离 Python 返回实际状态，SSH 与文件为合成数据。[负对照](../../rust-frontend/tests/fe13/upload-sequence.test.mjs#L5)拒绝错把刷新 401 和目录 409 算作预检失效，拒绝传输返回其他状态、缺少或多出控制读取。上传相关测试三内核各 22/22，含重复 Node 用例。I080 目录在检查和实际写入之间变化的风险另列，仍依赖服务端。

### 阅读清理的追加检查

**I078 · F10-023 · W10-167～169。** 从 `026708b9` 到 `b302558d`，三个编号的历史 Web 观察缺失，其中 W10-169 还没有另一条运行观察。原局部夹具缺少 `readInteractionPreview`，修复记录见 [I078](#fe13-terminal-qa)。旧断言仅证明调用过清理接口，故在 `0c923c75` 补充[真实前端阅读器和缓存](../../rust-frontend/tests/fe13/lifecycle-reading.test.mjs#L163)的合成批次。

一行确认、一行拒绝，分别检查归档、取消归档和模拟删除。选中行读取被取消，迟到正文不会再出现。后台行重新打开时停住下一次读取，已清内容不再显示。保留拒绝项、同号其他目标和新连接代次，改名不误清。只删除已确认行的草稿和外发。三版 `026708b9`、`b302558d`、`aa51dfd1` 注入同一测试各 6/6。私有副本分别移除缓存清理、移除阅读重置、误清全部、误清拒绝项、忽略代次，各有 2、3、4、5、1 个用例捕获错误。与原清理及阅读测试合跑 42/42，未调用真实删除接口，原始观察保持不变。

### 复算方式与累计记录

固定 `0c923c75`，在干净的私有副本安装依赖，先构建新版。以下以新版 Web 为例。用原版时，去掉两个 `owned-` 用例并用 `--frontend origin`。`lab` 指向仓库 `.local/` 下尚不存在的私有目录。

~~~bash
npm --prefix rust-frontend run test:session-list
(cd rust-frontend && node --test --test-concurrency=1 tests/fe13/lifecycle-reading.test.mjs \
  tests/workspace-cleanup.mjs tests/conversation/reading.test.mjs)
py=.venv/bin/python
tool=scripts/frontend_acceptance/fe13_lab.py
"$py" -B "$tool" --lab "${lab:?}" prepare --frontend rust --commit 0c923c75e48a2a46974c0b2a0da5b3d4aef9e18b
for engine in chromium firefox webkit; do
  (cd rust-frontend && PLAYWRIGHT_BROWSER="$engine" node --test --test-concurrency=1 \
    tests/fe13/order-account.test.mjs tests/fe13/preferences-state.test.mjs tests/fe13/upload-*.test.mjs)
  for case_name in control transfer owned-control owned-transfer; do
    PLAYWRIGHT_BROWSER="$engine" "$py" -B "$tool" --lab "$lab" upload-expiry --case "$case_name"
    PLAYWRIGHT_BROWSER="$engine" "$py" -B "$tool" --lab "$lab" upload-expiry --case "$case_name" --narrow
  done
done
~~~

本批追加 4 项问题和 17 条观察。累计 108 项中前端已修 86 项，验收冲突 7 项，原版差异 5 项，待核订 4 项，原版复现且 B 通过 3 项，环境受限 2 项，依赖后端 1 项。按原始严重性为 P0 十项、P1 三十七项、P2 五十九项、P3 两项。1,203 条分项观察涉及 690 个 W 和 44 个 F，1,721 处证据位置可按版本定位。前端进度累计追加到 689 个 W。各版局部证据不作全量通过判定。

<a id="fe13-frozen-pairs"></a>
## 2026-12-30 · FE13.15c · 逐次专项对照

固定 `0c923c75`，两个独立 Python 实验目录的双端先导各 6/6、90 项检查。[明细与复验](frontend-fe13-pairs.md)按参数、浏览器、视口和尝试编号核对首轮 533 次、复测 4 次，保留每次最后所见断言及原件摘要。A 首轮 104/166、B 首轮 326/367。新版单独执行的 201 组中 165 组符合预期。未混入全量历史回放或构建用例。

- W19-349 等 24 组计划案例和 6 组明确拒绝在 B 全部满足预期。A 上报和超时共 12 组在追加后未等到提示，之前的首份计划已通过。
- B 的 147 组目录上传有 33 组确认实际落点错误，涉及 I080 / INT-055。传输阶段与预检阶段的 24 组过期用例单独满足预期。提交目录条件与写入前校验仍依赖正式 H086 / H101 契约。
- 另有 4 次 WebKit 长延迟取消导航异常。终端绑定、空会话和两组续页初次失败后同版复测通过，保留初次记录。额外诊断未冲抵首败。
- [观察账](frontend-fe13-results.jsonl)第 1230～1259 行含 4 条 F 和 26 条 W。此时累计 1259 次，涉及 48 个 F 与 690 个 W，其中 689 个 W 已选入[进度账](frontend.jsonl)，历史结论保留。

<a id="fe13-batch-position"></a>

## FE13.15d · 目录中的批量选择与测试独立性

2026-12-30。主线输入固定 `315a1e8b986f4692015035fe19a591ed0c86f46a`。产品修复 `8f0048f83d93194a0bb3647cb449317c3674c9db`，测试候选 `5cc8be9c91411479e6b0c547964b2a0d14447521`。候选的 `rust-frontend/src` 树为 `fe1dee6988e1779f33a7fc5e54922303b7299682`。前端分支继续维护问题和证据，产品定义保持原树。下列预验均使用临时数据。

### I109 · F10-025 · W10-129、138、185 · P1

进入批量管理时列表已经可以勾选。延迟控制栏模块，记录同一目标第三行复选框中心，模块到达后仍点该坐标。原版桌面三核均选中第三行。`0c923c75` 的新版三核桌面和模拟触摸六组均选中第二行。桌面独立样本第三行中心由 (87.5, 363) 变为 (87.5, 429)，原坐标落在第二行。按下后等待模块再松手的 Firefox 对照没有勾选，先完成点击再等则仍为正确行。没有提交批量任务。

[占位状态](../../rust-frontend/src/workspace/SessionWorkspace.vue#L1670)与[筛选栏布局](../../rust-frontend/src/shared/styles/theme.css#L1013)共享高度和间距，等候时仍可勾选和退出。[坐标回归](../../rust-frontend/tests/fe13/batch-row-position.test.mjs#L11)用原坐标投递真实浏览器事件，检查唯一选中项、完整边界及偏好、命令与生命周期零写入。使用选择器自动重新定位会漏掉这个错误。

| 范围 | 修复前 | 修复后 |
| --- | --- | --- |
| 1360×840 鼠标，390×840 模拟触摸，三核 | 0/6 原行选中 | 6/6 原行选中 |
| 1360、1024、844、781、761 宽，鼠标与模拟触摸 | 30 组下移 66 像素 | 30 组位移 0 |
| 760、645、536、412、390、375、340、320、300、280 宽，两种输入 | 60 组下移 63 像素 | 60 组位移 0 |

后两行仅测几何，前一行验证结果。三核均运行下列 46 项，各 46/46，含[加载时勾选、退出与迟到](../../rust-frontend/tests/workspace/batch-loading.mjs)。候选包含相同的修复与断言。

~~~bash
cd rust-frontend
npm ci --no-audit --no-fund
npm run build
npm run quality:budget
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=1 \
    tests/fe13/{batch-row-position,menu-order-reverse,terminal-late-inventory,menu-assets,workspace-panels}.test.mjs \
    tests/workspace/batch-loading.mjs
done
~~~

### I110～112 · 验收逻辑

- **I110，F18-040、W19-312。** 上版 B Chromium 模拟触摸首次在第 29 个检查后取单笔响应正文异常，原题重跑 32 项通过。独立延迟 H068 正文 240 毫秒，H067 最近列表先交付能复现同形异常。操作可能由列表先结清并取消读单笔。原记录没有路径级错误分类，无法断定首败原因。[探针](../../scripts/frontend_acceptance/goal_receipt_pair.mjs#L217)先收全单笔正文，再解除列表阻塞。原有状态、方法、回执内容、操作数和原生结果仍须通过。两版 Chromium 模拟窄屏实服务各 32 项，桌面和窄屏回放各 2/2。主线 W19-312 的旧引用为 `plan-mode.mjs:1420–1438`，实际测试在[原版](../../frontend/tests/workspace/plan-mode.mjs#L1615)和[新版](../../rust-frontend/tests/workspace/plan-mode.mjs#L1615)第 1615 行开始，交清单维护者核订。
- **I111，F20-001、F20-017、W23-001。** Python 目标视图没有连接代次，首次已读可能先于测试处理 H086。旧版 Firefox 控制赋值延迟 400 毫秒时，唯一一次已读被夹具拦截，代次确定后相同谓词放行。[新先导](../../scripts/frontend_acceptance/terminal_pair.mjs#L142)从同页成功的 H073 获取代次，逐项检查 URL、目标、字段及后到控制。没有从待核的写请求推断代次。原始 PATCH 限制保留。
- 另在 Chromium B 先导及第一次原样重试中，已到的部署响应在登录后取正文失败。独立四次中一次确认浏览器已无法按请求标识取得该内容。将部署状态与开关校验移到登录前，同时覆盖[公共终端探针](../../scripts/frontend_acceptance/terminal_probe.mjs#L131)。按下列五个前缀全选，Chromium A、B 各 16/16，每版 330 条浏览器检查。未把所有标为 login 的原失败都归于此因。终端为内存夹具。
- **I112，F15-039、W18-393～395。** 旧题首个点击后直接改选。私有副本把点击换成仅聚焦，旧题通过。新版[逐次检查](../../rust-frontend/tests/fe13/interaction-requests.test.mjs#L121)在该反例中确实失败，期望 ✓，实际 ›。正常执行时三核关联题各 4/4。逐次核对暂选、取消上个勾选、题面未推进和统一提交前无新增写入。

~~~bash
# 在仓库根目录，用候选的独立 A/B 实验目录各执行一次
.venv/bin/python -B scripts/frontend_acceptance/fe13_replay.py \
  --lab "${lab:?}" --commit 5cc8be9c91411479e6b0c547964b2a0d14447521 --engine chromium \
  --prefix terminal_pair- --prefix terminal_candidate_pair- --prefix terminal_flow_pair- \
  --prefix terminal_inspect_pair- --prefix terminal_keys_pair- --jobs 3
~~~

### 待主线核订

**I113。** `F18-011` 和两版实测将 Shift 加方向键解释为调整尺寸。W19-491、495、499、503 仍要求平移，没有正式后继。独立[键盘对照](../../scripts/frontend_acceptance/fe13_plan_keyboard_pair.mjs#L30)同时读坐标、宽高、焦点、默认行为和记忆值。三核桌面 A/B 共 6/6，普通方向键各移动 24 像素。Shift 左会同时减小 x 并增大宽度，单看 x 会误判为移动。Shift 上改变高度，y 保持原值。按新版执行，四项不计通过。

**I114。** [W24-781](../product-inventory/interactions/W24.jsonl#L781)规定重复保存同一自动更新策略失败时保留旧成功。[新版实现](../../rust-frontend/src/features/settings/UpdatePolicy.vue#L38)在提交时撤下旧成功，409 后保留本次错误和确认勾选。[独立断言](../../rust-frontend/tests/fe13/update-workspace.test.mjs#L217)核对写入数、当前修订和勾选。按新版执行，仍交主线决定如何表述。没有执行软件更新。

以上两个定义问题单列在[问题账](frontend-fe13-issues.jsonl#L113)。已有 I007 也保留。W19-700 的静默读取错误在后续成功时清除，I046 涉及的是操作预检失败，需保留到手动刷新。两支断言见[目标用量](../../scripts/frontend_acceptance/goal_usage_pair.mjs#L61)，互不替代。

<a id="fe13-delivery"></a>

## FE13.16 · 分版证据与停止范围

2026-12-30 · [交付与收录条件](frontend-fe13-delivery.md) · [查一个编号](frontend-fe13-evidence/README.md) · [逐项交接](frontend-fe13-open.tsv)

本节更新 FE13.15a 提出的修订版全量计划。按所有者要求冻结参照、停止重复测试。已得到的结果按实际提交交付。未到达、无结束回执、未达指定时长的任务均不记通过。未向主线、后端或联调分支写入改动。

- 历史全量 `b302558d` 的[四份脱敏文件与校验清单](frontend-fe13-evidence/b302558d/SHA256SUMS)对应[当时汇总](#fe13-r14)，保留失败。按[查证说明](frontend-fe13-evidence/README.md)复算时须使用包内候选。后续源码定位可以换成修订版，历史运行结论不可换版本。
- [后续四版回放](frontend-fe13-evidence/replay.tsv)只计数据完整的批次，首轮与末次并列。`2a380d0d` 各有 2,556 个不同任务，末次 A 2,250、B 2,425 个获得预期。`ba54348a`、`0c923c75` 和 `5cc8be9c` 都停止了余下的重复运行。最后一版 A、B 各有 213 个不同任务进入统计，末次 A 202、B 205 个获得预期。各有 2,343 个任务未计入，不能按历史值补齐。
- [同版专项](frontend-fe13-pairs.md#fe13-stopped-pairs)保留 255 个已结束输入，单列 I080、I099 及中止的 Firefox 检查。[协同验收](frontend-fe13-collab.md#fe13-collab-5cc8)、[视口和失败计数](frontend-fe13-coverage.md#fe13-viewport-5cc8)、[现有构建中的短测](frontend-fe13-performance.md#fe13-perf-5cc8)分别计量，未合并为另一套全量。
- [逐项观察](frontend-fe13-results.jsonl)第 1,348～1,359 行补入目录与额度的反例。1,359 行涉及 63 个不同 F、706 个不同 W。[进度账](frontend.jsonl)中 705 个 W 有 FE13 对应更新，W24-788 只有间接的布局值对照。既有历史不改判。`rust-mock` 指新版前端与模拟 API，不能作为 Rust 服务验收。
- [问题账](frontend-fe13-issues.jsonl)中的每个修复均按当时输入解释。新增[未关闭清单](frontend-fe13-open.tsv)按原账行关联。I080 补列 F11-030、W16-238，I092 补列 W24-348。另列关联条件以免改写首败时的原始归属。

前端交付只覆盖当前分支，Rust 能力、迁移与回退须在独立候选核对。另见[构建记录](frontend-fe13-build16.md)和[四组计划](frontend-fe13-integration.md#final-review)。

<a id="fe13-directory-order"></a>

## FE13.16a · 同一页面的重发与撤权时序

2026-12-30。B 的 `5cc8be9c91411479e6b0c547964b2a0d14447521` 安装包与更新包都使用 `b430c72d7d5098a7f3b0fe706dc313b867c607d7fc5387da731db04f5625f0fe` 新建资源。两次 `test:workspace:domains` 在 Chromium 用合成接口，同一工作台共 695 项。安装包 695/695，更新包 693/695，进程退出 1，未生成本次更新归档。

| 原编号、来源与输入 | 原更新包失败位置 | 定向判别 |
| --- | --- | --- |
| I117，F12-032，W17-122、125，工作台第 105 项 | `delivery-boundaries.mjs:224`，`removed=true` 等待 H086 响应 8 秒超时。`false` 同批通过 | 仅凭缺响应不能证明已经点击，也不能判定权限失效后允许发送 |
| I118，F15-047，W18-712，工作台第 192 项 | `interaction-denial.mjs:146`，403 后东侧“项目 A”行数 0，期望 1。404 同批通过 | 未测拒绝前东侧新行是否早已出现。与 I068 分属不同测试 |

复现使用同版 B 独立导出的资源、Chromium、1280×800 和仓库模拟 API。以下额外安排只在临时夹具中使用，未将固定延时加入提交。两次首败没有完整时序，受控反例证明旧测试能够出现同样的失败，无法唯一确定原批次的原因。

### I117 · 预检与后台刷新

- 首次提交被拒后，[命令状态](../../rust-frontend/src/application/commands/commandStore.ts#L434)可以同时触发控制重读与稍后的目录刷新。[重发](../../rust-frontend/src/features/operations/useDelivery.ts#L103)另有自己的 [H086、操作记录和 H045 并行预检](../../rust-frontend/src/adapters/v2/commands.ts#L115)。原测试在开启确认框后把遇到的第一个 H045 用作撤权。
- 临时输入在打开重发确认后切换西侧代次并发布。观察到目录开始后 85 ms 才尝试点击。旧夹具观察到东侧撤权的 H045 于 350/360 ms 发起和返回，未观察到点击或 H086，8 秒超时。修订夹具点击前的目录读取正常，488 ms 点击，本次 H045 于 501/510 ms、H086 于 503/512 ms 发起和返回。两项都是 200，设备标识不变。两次计时从各自装入旁路记录开始，不能用来衡量产品速度。
- [共用标记](../../rust-frontend/tests/workspace/action-reads.mjs)只在确认控件的点击捕获阶段装入。按精确路径为下一个 GET 各标记一次，保留原有头和请求取消信号，标完还原。新的[重发断言](../../rust-frontend/tests/workspace/delivery-boundaries.mjs#L207)只对带标记的 H045 改动目标，等两项带标响应。撤权后的目录仍暂停。确认旧预览、输入、重试入口、草稿消失，授权恢复后不回填，命令写入总计保持 1。
- [恢复操作](../../rust-frontend/tests/fe13/history-resume.test.mjs#L84)沿用同一标记。桌面点击与模拟触摸都确认了设备头、不可管理结果和禁止重发。新增检查覆盖再次成功恢复之后的所有目标请求，仅拒绝时那次目录 GET 带标，见[第 266 行](../../rust-frontend/tests/fe13/history-resume.test.mjs#L266)。

### I118 · 另一目标的新代次行

- [工作台事件](../../rust-frontend/src/application/realtime/workspaceSync.ts#L46)会先移除东侧旧代次行。西侧旧历史读取如果属于上一轮目录，立即扣住它可能反过来阻止东侧新代次发布。
- 临时输入先以东侧前一代触发刷新，在浏览器发送前暂停西侧历史 GET。确认前一代东侧会话可见，切换东侧代次并释放该 GET。旧测试将它当成本轮请求，403 前东侧行数已经是 0，拒绝后还是 0。另一次对照仅将东侧新目录响应延后 640 ms，首次西侧请求时东侧为 0，拒绝后已恢复为 1。两种顺序不同。
- [修订后的用例](../../rust-frontend/tests/workspace/interaction-denial.mjs#L114)让上一轮读取结束，看到新目录请求才暂停西侧历史，等东侧目标、代次与会话三者组成的完整键可见再拒绝。保持拒绝后新目录响应未交付，释放西侧旧历史。受控 403 反例中的东侧行数变为 1/1，拒绝的西侧行与卡片不回填。重新核验后旧草稿仍为空，无命令及答复写入。

### 局部复验

产品资源使用 `5cc8be9c`，脚本修正为 `e6cc81e7e1628b9b43712456a4a339bddf6aef2c`。先验证上述两个反例，然后在同版页面上只选两个重发分支、403 与 404，以及共用读取标记的两种历史恢复输入，共 6/6。增加下一次恢复不携带旧标记的断言后，仅再核对受该断言影响的桌面与触摸两项，两项均通过。四个变更脚本的 Prettier 检查通过。

在隔离的 `rust-frontend/` 副本中使用已构建的对应 `dist/` 和上述脚本版本，可按下列名称筛选。先核对匹配总数为六，未选用例不入统计。

~~~bash
pattern='^W17-122/125 directory refusal during retry|^W18-712 a pre-denial directory|^F10-007 W10-042/044–046/048 .* · unknown · '
PLAYWRIGHT_BROWSER=chromium node --test --test-concurrency=1 --test-name-pattern="$pattern" \
  tests/workspace/delivery-boundaries.mjs tests/workspace/interaction-denial.mjs \
  tests/fe13/history-resume.test.mjs
~~~

[观察账](frontend-fe13-results.jsonl#L1360)新增七条。两个失败输入涉及三个 W，测试异常单列，四条修订后的对照仍为部分验证。累计 1,366 条记录、63 个不同 F、707 个不同 W，其中 706 个 W 有[进度账](frontend.jsonl)更新。[问题账](frontend-fe13-issues.jsonl#L117)的两项修复只针对验收夹具，未改产品逻辑。

> 2027-01-01　本文保留原阶段证据。当前前端产品为 [`5e171cf3`](frontend-017-delivery.md)，请先查看[联调 017 更新](frontend-017.md)。
