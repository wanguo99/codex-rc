# 联调 017 后新版前端复核

2027-01-01 · [分支进度](frontend.md) · [32 项原始问题与接口](frontend-017.tsv) · [确认规则](https://github.com/wanguo99/codex-rc/blob/468e1543/docs/issues/017-decisions.md)

## 起点

前端从 `7b4db3e5813535fbcc1c5051c3af9742be019591` 快进检查，无新增远端提交。上次产品为 `622b30619b1193ba8b018ed0fb907b541629dc52`，此后仅改交接。没有未推送提交、暂存、stash 或失效工作树。远端修剪移除已消失的 unified-inventory 跟踪引用。保留开发分支、报告、浏览器和锁定依赖。仅清理已退出测试进程的 56 份组件缓存，按文件系统分配量计 rust-frontend/.vite 从 226,410,496 降至 12,288 字节，保留预算图。

Node 22.23.5、npm 10.9.9、Playwright 1.65.0，三核版本 1254、1572、2388。按上次产品完整构建号复测，非终端非任务 1,449,365 / 1,449,521 字节、工作台压缩 182,051 / 190,000、完整 3,300,131 / 3,400,000。固定 [017-rules 主线](https://github.com/wanguo99/codex-rc/commit/8e1e7347c34440738a87baf6ce4a6781f71cebd7)，与共同祖先 909da767 间 21 个提交，无 Python、公共契约或 Devtool 变动。原版同步上传、提示词和目标草稿等改动。预演仅文档索引冲突。

## 取证范围

从联调 `468e1543` 的 review.tsv 筛选未关闭且责任含新版前端的记录，按编号关联 initial、additional、followup、handoff 四张表。共 67 条，已关闭 7 条。新版涉及 3 条 P1、29 条 P2，独立 5 条、共同 27 条。表中观察及停止点均属历史。另核 FE13-I113（F18-011，W19-491/495/499/503）与 I114（F24-010，W24-781，H007）。

[017 评估](https://github.com/wanguo99/codex-rc/blob/468e1543/docs/acceptance/017/README.md) 首轮 A 812/923、B 889/908、C 808/925、D 865/918。复测剩余 109、19、113、50 个输入。B 与 D 分别有 3,553 和 1,739 个 W 得到部分浏览器验证。旧专项只界定复验范围，每次改版均需重新验证受影响的流程。正式收录按 Linux x64 先 B 后 D，保留原版回退，销号由独立联调负责。

## 主线同步及优化

前端 `38cb19c2bda2cf4f4de4ef6b324a93bf102c0510` 的第二父提交为 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。索引逐条保留两边入口。原版、清单、服务及契约与第二父相同，新版与第一父相同。生成类型逐字节一致。quality:types、架构 11、生产构建、原体积预算、HTTP 64、交互 141 通过。

原有构建插件已能安全共享高频属性键，但按 .value 数量跳过不使用 Vue ref 的模块。这次移除该前置条件，保留逐键频率阈值、访问顺序、可选链及 sourcemap 排除。用户资料复用 WorkspaceModal，删除没有引用的两处 --shadow-card。未变更资源边界、依赖、预算及统计规则。锁定构建号下三项分别为 1,439,738（余 9,783）、181,991、3,291,325 字节。按需数学模块 gzip 增加 311 字节。依赖测试 6、资源测试 12 通过。

## 2027-01-01　INT-008、INT-009 的独立复验

原报和复验条件见联调 [468e1543 原始行](https://github.com/wanguo99/codex-rc/blob/468e1543/docs/issues/initial.tsv#L9-L10)与 [017 待复验项](https://github.com/wanguo99/codex-rc/blob/468e1543/docs/issues/017-open-items.md)。对照前端 `7b4db3e5`（产品 `622b3061`），其中 Python 服务树与 `8e1e7347` 相同。只改验收夹具。以下两项前端与联调共同负责，B 组专项通过，初次故障无分项证据，仍需联调在最终 B、D 候选复验。

- **INT-008**　F13-012，W16-228/229/230，H086、H101。001 B Chromium 桌面移除普通文件后的联合断言失败，未区分文件、正文和进度。017 的旧用例在根目录等待启用，无法执行后续检查。本次先用旧入口原样复现，Chromium 桌面第 25 项 W16-167 通过后在 `attachment_pair.mjs:100` 超时。按当前契约把禁止消息输入的合法目录和根目录分成两个合成会话。前者允许工程选件，后者没有目录版本、按钮禁用、零上传。改名前目录漂移应返回 409 和 `PROJECT_DIRECTORY_CHANGED`，重新选件前重读控制。
- [上传场景](../../scripts/frontend_acceptance/project_upload_pair.mjs)在首件完整写入并收到真实 201、浏览器尚未交付完成回调时，以及另一次临时文件完整写入、改名前原三秒核验窗内，两次逐一检查移除图片、普通文件保留、移除普通文件、文字不变、进度 100%、无提前成功或额外请求。第二次实际取消 XHR，剩余件不发。全部 6 次明确重选均收到同名 409，原件已完成且拒绝覆盖。浏览器取消不能保证撤销远端写入。[服务检查](../../scripts/frontend_acceptance/attachment_pair.py)核对所有原件字节、不覆盖、临时件清空、变化目录为空。工程上传没有启动轮次，最后明确发送普通附件、图片和文字仅启动一次，编号一致。三核双视口共 6/6，每次 83 项浏览器、1 项服务检查。
- **INT-009**　F15-056，W18-512/518/520/515，H070、H091。002 B Chromium 触摸通过 W18-512 后等待更题提示超时，未核对最终原生次数。本次先用旧脚本在同一视口通过。为区分刷新、队列和提示卡住的步骤，[双端场景](../../scripts/frontend_acceptance/interaction_delivery_pair.mjs)保留状态检查 14 秒、浏览器默认 10 秒，增加分项计时。每次开两个独立设备上下文。从触发同键更题到两端确认新修订 2969～3052 毫秒，确认第二端队列消失 3062～3148 毫秒，展开并看到提示 3221～3347 毫秒。用时包含测试动作。旧值清空、可编辑，旧答案从未提交。另一端只关闭新修订，原审批仍保留。之后独立题的明确排队回答只送达一次，未代批、未启动新轮次。三核双视口共 6/6，每次 8 项浏览器、1 项服务检查。原超时缺少分段时间与现场，无法确定曾卡在刷新还是渲染。

复测使用临时目录导出待验提交，保留 `backend` 与 `scripts`，仅将 `rust-frontend` 投影为 `frontend`，按锁文件准备依赖并构建。使用私有状态、回环 HTTPS、SSH/SFTP 和合成 App Server。桌面 1360×840，触摸为 390×844 模拟。未涉及生产服务或实机。在该副本根目录用已装项目依赖的 Python 执行以下命令。

```bash
export PYTHONPATH=backend:scripts
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  for viewport in '' '--narrow'; do
    python -B scripts/frontend_acceptance/fe11_uploads_pair.py $viewport
    python -B scripts/frontend_acceptance/fe11_pending_pair.py --case delivery $viewport
  done
done
```

### 独立责任专项

使用 `7b4db3e5` 的新版前端，Python 树 `aca9d05e2eaba0ca718fb2a8beb79e684c3e0a2c` 与 `8e1e7347` 一致。私有副本将新版投影为唯一 `frontend/`，Node 22.23.5，HTTPS 随机回环端口，临时数据库、合成用户及原生端。静态核验 115 个公开文件、84 份 Brotli 与 84 份 gzip。下列浏览器默认为 Chromium，触摸指模拟。原始输入保存在前端 `7b4db3e5`、联调 `468e1543` 的 initial、followup、additional 和 review 台账。B 结果不能替代 D 及后续候选重验。

- INT-010（F12-032、W17-086、H086）001 首次 404 断言拿到 200，未到隐藏步骤。原失败缺少对应请求证据，不能确认是哪个 200。保留 `64dd5213` 的 GET 对象匹配。三核各跑 `node --test --test-name-pattern='W17-086 local' tests/workspace/delivery-boundaries.mjs`，15/15。包括直接 403、404，旧成功插队、旧拒绝插队与未接入，均核对隐藏、历史、恢复、草稿和不重发。模拟接口，无后端改动。
- INT-021（F21-031、060、136，W09-107、W24-098，H114、H016）旧用例按后端语言等待 405、422，不能用于现行成功契约。修改 `fe11_preferences_pair.py --section order|appearance`，默认检查 200、修订加一、服务回读和界面，桌面及触摸 4/4。桌面分别加 `--case refuse`，仅在出站前改动修订，分别收到真实服务 409 和 422，原修订及顺序或设置不变、无额外写入，2/2。旧服务预期单列 `--case legacy`，未在本轮旧服务验证。相邻 `fe11_archives_pair.py --case pins|copy` 要求当前归档和菜单能力，桌面 2/2，各 60、22 个浏览器检查。无原生任务写入。
- INT-023（F18-078、079，W19-463～465，H099、100、080、105）原生页面操作已完成，旧夹具在确认卸载后仍套用配置修改的零目标读取要求。现用 `fe11_tool_pair.py --case workspace` 与 `--case connection --narrow` 核对只改设置零目标读，2/2。`plan_return_pair.py --case immediate|retry` 桌面 2/2，要求同号接入、两次只读目标核验、一次卸载和显式恢复。首次定位注入 503 后重查同一标识，未自动恢复、写目标或启动轮次。
- INT-043（F09-002、006、009～011，W08-124～129，H052、070、078，E00、04、09）旧脚本按后端语言要求无订阅持续扫描或一次目录异常即离线。现统一检查 `catalog_watch_pair.py` 和 `catalog_backoff_pair.py`，两种视口共 4/4。已加载会话加入及离开同步。第三台设备接入前核对 5.6 秒扫描和接入增量均为零，再核对同一代次最新集合。六次目录异常间隔在原 1、2、5、10、20 秒各自容差内，H078 两次串行，保留可核验历史。没有将目录降级当作真实 SSH 断线。
- INT-065（F12-032、F23-045，W17-086、W21-007，H045、067、068、086、096）015 旧拒绝残留，保留 `465c2539`。桌面 `fe13_receipt_guard_pair.py` 通过，10 个浏览器检查及原生核验，控制读取故障时暂隐，恢复后单一预览、独立草稿、真实未知回执和模拟明确拒绝分别验证，同号换目标清退，原生启动第一台一次、第二台零。另跑 `node --test --test-name-pattern=W21-007 tests/commercial-ui/commands.test.mjs` 4/4，确认明确预检拒绝没有被控制重读抹掉。

Python 探针从隔离副本根目录运行，使用 `PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance` 和虚拟环境 Python，在上述文件名前加 `scripts/frontend_acceptance/`。历史联调 `current_contract.py`、`current_catalog.py`、`plan_apply_fixture.py` 的脚本摘要和替换锚点只适用于原批次。新候选应核对新脚本来源、状态码、检查编号、服务后置及退出码，避免再叠加旧替换。五项均保留独立联调复验。

## 超时和恢复

- INT-003。前台轮询原来会重新开始 12 秒计时，后台重建首页可能提前清掉原游标提示。现在用户续页和中途重建共享截止时间，仅在相同作用域及游标保留提示。原位按钮显示「重试加载更多会话」。前台轮询实测 12,000.1 ms，隔离迟到成功、503、401、其他设备提示和成功重试。Chromium 的 fe11_paging 与 fe11_paging_retry 共 4/4，B 的 fe13_paging_pair 6 项和 catalog_paging_pair 10 项通过。首测修订了旧的累计错误数组应为空的条件，页面 alert 另查。
- INT-030。原提示没有明确标出结果待核对。保留超时、普通失败与卸载的分路，只改写操作到期文案和断言。B 的 invitation、issued_recovery、recovery_deadline、recovery_settings 四个 pair 共 93 个检查通过，覆盖密码清空、保留可核对字段、成功回读与不重发。这里是服务实际响应后触发表单的模拟截止。

## 目标、设置和视口

INT-028 原有用量刷新区分读取和操作错误，但拒绝后的手动读取仍会吞掉保存或执行拒绝。新增两例改前 0/2、改后 2/2，保留同版本操作拒绝，换版本清除。INT-044 原脚本等待已撤下窗口中的提示超时。现有工作台能在临时不能开工时保留编辑，禁用两个提交入口，恢复不自动发送。新增主动关窗再读同伴修订、换号和撤权验证。H045 模拟权限与隔离 Python 实际撤销第一台临时目标登记分别验证。后者桌面与触摸均通过，WSS 先隐去会话，目录确认撤权后清理定位，同号第二设备仍可访问。INT-048 保留短时重接的草稿保护，INT-045 三核触摸预检各 8 项通过。B 在回环跑 goal_usage、goal_preflight、goal_limits、goal_return_guard、fe13_goal_scope 等专项。合并后 Chromium 目标、更新、浮窗、布局、分页与权限合计 39/39。

### 联调 017 · 两项额外交互

依照主线 `8e1e7347`，在 `7b4db3e5` 加本轮体积修改的隔离副本上，先复现再改动。全程模拟服务，不操作实际升级或 Codex 会话。

- **FE13-I113，F18-011，W19-491、495、499、503**。旧定义将 Shift 加方向键归为移动，现有 PlanWindow 已按 24 像素增宽、减宽、减高或增高，普通方向键平移。保留产品实现，补足生产包的八个方向断言、输入选区、下拉框事件未被拦截、窄视口边界、尺寸重开、Home 清记忆和 Esc 归焦。已有专项另验鼠标拖拽、手机收展和返回。
- **FE13-I114，F24-010，W24-781，H006/H007**。原有重复保存会撤下成功文案，但成功响应可带上次检查缓存的错误，下一次保存被拒时两条错误同显。新增用例首次在 Chromium 复现旧提示残留（1 条，预期 0）。UpdatePolicy 在当前请求报错期间隐藏旧检查错误，未丢弃状态。连续两次同修订显式重提均为 409，均只见本次失败，输入和勾选保留，三次提交均为 configure，操作号不重复，没有安装回执。另验服务换版后重读、清除勾选并重新确认。

两项合并验证在 Chromium、Firefox、WebKit 各 13/13。代码变更后重新构建并通过原预算。复验时从新版前端目录运行以下命令，留给独立联调核对最终固定候选。

```bash
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test --test-concurrency=1 \
    --test-name-pattern='FE13-I11|W24-781|desktop resize|plan window:|FE13.5 W19-0' \
    tests/fe13/plan-views.test.mjs tests/fe13/update-workspace.test.mjs tests/workspace/task-progress.mjs
done
```

### 联调 017 · 手机与桌面体验

预算改动后的独立生产包，内容对应 `e1ab95ec`，构建标识固定为本次体积实验的相同值。主线契约取 `8e1e7347`。真实设备、系统软键盘与真实安全区域仍待验收。

- Chromium、Firefox、WebKit 各 5 组桌面、9 组触摸视口，深浅两色共 84 组。最窄 320×568，横屏含 844×300，另验平板双向、760 与 761 临界、宽屏 1920×1080。截图核对小屏短横屏、超长标题及窄双栏。输入、查看详情、拒绝、同意本次 336/336 完整可见且中心命中，采样最低色比 14.13 以上。axe 自动违规 0，仍保留 564 个跨场景重复计入的人工复核节点，涉及对比度及控件可见文本与辅助名称。
- 三核各通过 44 个连续切换状态（桌面 15、模拟触摸 29），含两侧断点、主题变更、选区及缩小视口的键盘打开和恢复，保持单连接。Firefox 触摸组有 10 笔读取，未重复查身份或重新读取消息。横屏键盘、多行、附件预览、输入及发送可达场景三核均通过。
- Chromium 另过 32 项布局与导航，含键盘、收起侧栏、焦点、125% 页面缩放、旋转后光标、面板返回、抽屉和取消手势。侧滑进入菜单和计划的两组边界通过。另过 15 项菜单、历史及消息，覆盖长回复手动阅读、未读、回到底部跟随、旧游标、缓存失败保留、图表、图片缩放重置及 125%/150% 菜单大字。三核流式 Markdown 另见体积报告。
- 新增 Chromium 合成安全区专项，叠加上述 I114 修改的生产包通过。使用 20px 标题、列表名称和编辑器字号，长设备名和会话标题，模拟顶部及底部 24px、横屏左右各 40px 安全区。四尺寸下标题、工作计划、更多、编辑器和发送按钮均在边界内且中心命中，无横向页面溢出，草稿不变，未触发会话写入。未据模拟结果重做样式。

在 `rust-frontend/` 已构建目录复验，设置 `CODEX_RC_SCREENSHOT_DIR` 可留存合成页面截图。

```bash
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER=$engine node --test tests/fe13/layout-viewport.test.mjs
  PLAYWRIGHT_BROWSER=$engine npm run test:breakpoints
  PLAYWRIGHT_BROWSER=$engine npm run test:landscape
done
PLAYWRIGHT_BROWSER=chromium node --test --test-concurrency=1 tests/fe13/{baseline-dock,layout-caret,layout-keyboard,navigation-input,navigation-viewport,navigation-workspace}.test.mjs
PLAYWRIGHT_BROWSER=chromium node tests/swipe-boundaries.mjs
PLAYWRIGHT_BROWSER=chromium node --test --test-concurrency=1 --test-name-pattern='^session menu: mobile|^session menu: a short|^session menu: empty|^chat: (jump|unread|rolling live|fullscreen|returning to cached|sending across|flowchart|historical flowcharts)|^large raster|^history shows multiple|^image viewer' tests/workspace/{reading,chat-refresh,session-menu}.mjs tests/commercial-ui/composer.test.mjs
```

## 清单与历史验收入口

原验收副本仅接受 315a1e8b 及以前的清单，017 合并后 test_fe13_inventory 首测 6 项有 3 项拒绝。现核对主线原版、服务、清单、HTTP 和事件树，使用 changes/definitions 的 prior 字段及少量原表差异复原历史摘要，保留无 Git 导出自检。H086 由 581 增至 588 条直接引用，历史矩阵和当前清单分别验证。联调 017 的契约变更使 24 条源码引用和 51 条旧迁移定位的摘录发生变化，按固定提交留在历史字段，不升级证据。159 个 FE13 脚本测试及 fe13_mapping.py --check 通过。旧上传用例首次 6/10，测试副本按新目录端口和真实派发阶段适配后，各内核 10/10。未改冻结题目。

INT-035 验收改为按新文档实际发出的 H070 对象核对，保留收到发送回执后立即刷新和回显后刷新两条路径，三核双视口共 12/12。INT-060 保留原时限不通过的证据。发生真实连接中断时 Firefox 两个视口未在 10 秒内恢复额度，另行观察约 39 秒出现第二读，消息无重放。该观察不能替代原检查。

## 32 项之外的主线规则

- INT-031（H027、W03-181～186）缺少 authenticated 时撤下匿名入口并显示「暂时无法核验登录」。同一故障反复 online 只自动重读一次，失败后用户可以手动读取。补测已核验工作台出现 429 并遮盖、首次重连仍失败、另一次真实 offline 事件后再恢复。匿名故障的重试次数不随离线事件清零。
- INT-036 创建和设置共用 modelOptions，跳过空白标识，显示名缺失回退到可用标识。保留推理档位等校验及按服务默认值创建路径。
- INT-042（H054、W10-163～165）仅批次读取在当前授权下返回 404 时停止检查，隐藏旧统计和明细，显示「无法核实批次，请人工核对」。保留批次标识、手动核对及未决操作锁，不推断损坏或丢失，也不重发。服务对损坏批次是否确实返回 404 仍需双方后端验收。
- INT-016 缺少迁移证明是服务端结论，所选 H020/H075 未提供该专用状态，页面不能从「离线」推断导入失败，仍保留手动重连。INT-037 的 preferencesStore 在身份补全时更换绑定、清除预览，按正式副本重读，临时排序只在同一临时身份保留。真实新旧库和连接代次仍由服务端专项核对。

上述身份、模型及批次专项在 Chromium、Firefox、WebKit 分别 7/7，使用模拟 API。执行 access-identity、creation-ready、usage/models 和 commercial-ui/receipts 中的 INT-031、INT-036、one batch ID 用例。
### FE276–302 架构与状态复审

浮窗遮挡修正前，`09b2ce52` 与初始提交相比，`rust-frontend/src` 涉及 22 个文件，增加 309 行，删除 171 行。FE299 核实后没有可删除的生产兼容分支。过期账号槽位清理（W01-014）、跨目标手动顺序（W09-059）和弹窗例外导入（W24-115）仍有产品依据。短时恢复策略见 W06-083。终端子协议由 [HTTP 服务的终端入口](../../backend/codex_rc/server/terminal.py)和[事件契约](../events-v2.json)共同规定。真正精简的是资料弹窗的重复遮罩及焦点处理、重复样式声明、无效的构建插件前置条件及活跃行不需要的时间观察器。

主检查使用 `25997b561276398cfafd795eef12d1782d2bd583` 的 `git archive`，仅解出 `rust-frontend/`。保留锁定依赖，独立构建输出和回环夹具。另对 `8f4aa077` 执行运行时回归。下列源码和检查命令均相对新版目录。独立构建和分层检查通过，工作台组合逻辑仍集中，异步失效处理需要持续回归。

| 节点 | 复核方法和结果 |
| --- | --- |
| FE276–278 | 按[架构文档](frontend-architecture.md)复算依赖图。418 个源码文件，静态运行边 753，含动态导入 791，加入类型边 1,354，三种均无环。无原版组件、页面或旧页面运行时引用。仅有新版目录的副本通过 `npm run build`，Vite 转换 608 个模块。 |
| FE279、284、300 | 去注释后按 TypeScript 打印函数体，对 417 个非生成源码与两个公开脚本筛查，未命中 180 字符以上完全相同的函数体。不能据此排除语义重复。已核对 `e1ab95ec` 复用的资料弹窗和现有导航、对话框焦点协调。审查时工作台 2,619 行（最终产品为 2,620 行），567 个编译绑定，51 个直接静态依赖，可达 206 个模块，引入动态加载后可达 289 个。正文状态 866 行，终端 785 行。工作台直接持有九处 watch，继续改批量、权限或导航时须联查回调和清退顺序。 |
| FE280–283、298 | 未发现按 Python/Rust 分支的业务流程或旧 HTTP 路由。生成 DTO 经 `src/adapters/v2/schema.ts` 引入，ports、domain 的业务投影按消费方约束。源码四处直接 fetch 在部署、身份、HTTP 客户端与恢复适配器，XMLHttpRequest 只用于客户端上传，两个 WebSocket 构造在工作台事件与独立终端适配器。公开 `sw.js` 另有四处 fetch。架构门禁 11/11，直接引入请求的越界文件数为零。 |
| FE285–286 | `identityKey` 覆盖主体、设备、工作区和身份代次。行、消息和问题按目标、连接代次、原始会话及问题键隔离。环境账号或配置改变时 `useEnvironmentRuntime` 联动 `workspaceInvalidation`，清退草稿、发送预览、正文、待答和终端。草稿的跨代次恢复仅保留已知账号的文本，需主动操作。页签内升级记录只存服务级操作编号，由有权限的更新监视器读取。 |
| FE287–290 | AST 清点 181 处 watch、5 处 watchEffect、6 处 setInterval，均为源码出现次数。六个周期任务有对应释放路径。抽查身份、导航、触摸、视口、终端、正文布局及工作台订阅，使用 AbortSignal、卸载钩子或 watch 清理。工作台停止时先停生命期及刷新，再撤分页、待答、正文、实时流与提示。交互、使用量和提示词读按作用域检查迟到响应。运行时覆盖重复登录、注销、重连后撤权、代次替换及在途 HTTP/正文，未观察到跨作用域发布。 |
| FE291–293 | H027 同代次读取共享，失效时撤旧请求。普通目标 GET 总并发 9，每目标最多 3，后台任务最多占 2。目录刷新串行，重新请求合并一次，隐藏时暂停 10 秒轮询。工作台可见性上报和回执核对分别服务活跃状态及结果未知的操作，回执只读不重发写入。检查 27 个无可执行语句的 catch，主要为禁用存储、通知、剪贴板及失效事件兜底。风险在于 `src/adapters/events.ts` 的解析保护也包裹下游通知，回调内部异常可能与无效帧一起被忽略。本轮没有复现具体状态损坏。 |
| FE294–295 | 用 PostCSS 解析 75 个样式块、1,470 条规则，604 个类名。未查到字面量引用的 10 个均是高亮库动态生成的 hljs 类，8 个图表颜色变量由 pele 的 SVG 使用。四组同选择器内重复属性依次提供 vh、svh/dvh 与可用高度回退。审查分段选择器时保留布局、交互和状态规则。独立 SVG 属 W24-347，两个 PNG 供安装和推送，两份许可文本随包保留。 |
| FE296–299 | 扫描源码、公开入口和构建配置，未发现依赖测试夹具、Playwright 或历史 INT 编号的运行分支。保留 `legacy` 短时恢复策略、终端 `codex-rc-terminal-v1` 子协议、部署 v2 校验和 WSS 能力协商。`docs/events-v2.json` 的 TargetChange 允许缺省 schemaVersion，默认 2，恢复能力须重新协商。两版沿用相同的 `central` 命名空间、操作记录字段顺序、退出锁、外观键和 history.state 阅读位置。新版另用 `retired-reading.v1` 防止重复提交已完成的阅读回执。换包实测限于身份、设备及设置。此次审查没有确认可安全删除的生产兼容代码。只在测试中将旧服务预期单列，未删除正式协议。 |

#### 独立回归

- `25997b56` 的 `quality:architecture` 11/11、`test:auth-inventory` 16 处 18 次、`test:auth-coordinator` 11/11、`test:domain` 67/67、`test:interactions` 141/141、`test:session-list` 306/306。含排序提交成功、较新回复、卸载、失败四种已读等待情况。生产构建及全部体积预算通过，非终端非任务原始 1,440,255 字节、工作台压缩 182,176、整包 3,292,448。
- `8f4aa077` 未构建时 17 项夹具因缺少 dist 报 ENOENT。完成独立构建后，原样串行运行 `tests/fe13/workspace-{dialogs,panels}.test.mjs`、`tests/{workspace-runtime,runtime-boundaries,runtime-bookmarks,runtime-recovery,startup-runtime,live-transcript}.mjs` 共 63/63。另跑 `test:runtime` 60/60、`test:http` 64/64、`test:assets` 12/12。重叠项不累加。结果限临时副本、模拟接口与 Chromium，不证明长期无泄漏或所有设备通过。
- `25997b56` 另按单并发复核 Chromium 工作台弹窗、偏好、同号目标、权限、Goal 与更新测试 105/105。范围为 `tests/fe13/{workspace-dialogs,workspace-panels,preferences-state,order-account,access-boundaries,goal-alerts,plan-goals,update-workspace}.test.mjs` 与 `tests/tasks/{goals,goal-reentry,review/goals}.test.mjs`。

## 联调 017 共同责任问题专项复核

以下 20 项与[初始台账](frontend-017.tsv)逐号对应。依据[联调 468e1543](https://github.com/wanguo99/codex-rc/blob/468e1543/docs/issues/017-open-items.md)的原始失败、责任和复验条件，保留未通过和证据缺口。没有为这些测试变更产品接口或生产实现。先前修复另列，修改验收脚本的提交不作为产品修复号。以下仅为前端自验，正式销号需独立联调在固定候选复验。

### 复验环境与入口

2027-01-01 在隔离副本验证前端 `7b4db3e5`（产品 `622b3061`），Python 服务树与主线 `8e1e7347` 相同。构建时只把新版 Web 投影到 `frontend/`，构建号为上次完整产品提交。三核指 Chromium、Firefox、WebKit。桌面与模拟触摸默认分别为 1360×840、390×844。B 使用临时 HTTPS 服务和合成目标。明确标记为浏览器模拟的项目使用模拟接口，不能推断后端或真机行为。未运行 Rust 二进制。前端后续提交需补测。

- 下文 `*_pair` 和 `fe13_binding_exit` 为 `scripts/frontend_acceptance/` 同名 Python 入口，用 `PYTHONPATH=backend:scripts:tests` 和项目虚拟环境的 `python -B` 执行。浏览器由 `PLAYWRIGHT_BROWSER` 选择，增加 `--narrow` 运行触摸布局。Node 测试从投影的前端根目录执行。
- `test_rust_*` 取自后端分支 `15b1ce44` 的隔离脚本副本。仅运行 `--python-only --dist frontend/dist` 或明确指定的 Python 对照。原始测试保留。只在临时副本增加分项计数，未补造响应或更改通过时限。`468e1543` 的诊断也只应用在临时副本。
- 每组只评估下述步骤。历史中断缺少计数时，复验结果不能证明当时的原因。特别保留 INT-053 首轮中断和 INT-060 原时限失败。

### 目录、草稿及操作

- **INT-007 · F21-035 / W15-158**　联调的 `former-prompts` 映射到 `fe13_prompt_pair`。旧 `PromptTarget` 在 D 的页面完成后仍按单轮读取检查未加载行的消息时间，与当前服务按条目限四条、降序、延后图片的读取不符。此次让提示词目标使用联调 `prompts-current` 相同的严格核验，保留禁止写入、额外恢复和越界读取。`test_prompt_target` 2/2，覆盖两种模拟服务模式、旧单轮、错误页长、图片、越界和写入反例。B 的 `prompts_pair` Chromium 双视口通过，`fe13_prompt_pair` 三核双视口及分项计数均 6/6。开窗前每端 GET 一次，开窗再读一次，后续编辑和冲突见 INT-050。仍需 D 复核真实原生帧。
- **INT-012 · F09-032 / W09-020**　D 初次在输入、延时、行及双游标的联合检查中止。B 的 `catalog_search_pair --narrow` 三核各 24 项通过。分查 152 个空格加带尾空格的搜索词，输入实长和上限均 160。输入至撤旧行依次为 301.2、307、304 毫秒，均满足 ≥240 且 <1200 毫秒。首项唯一，索引和目录均有后续游标，相同条件不重读。原失败未再现。
- **INT-022 · F21-042 / W15-095、096**　B 曾在重连后点详情等待状态响应超时。`draft_pair --narrow` 三核各 25 项通过，保留 10 秒时限。另按真实点击记录资源起始时间。同账号及换账号两轮中，Chromium 在点击前已有两次状态请求，Firefox、WebKit 各一次。点击后各新增一次，1～38 毫秒内发起，选中该次 200 和新代次。原代次独立草稿保留，同账号新代次仅手动恢复，账号变更清退，未自动发消息或工程文件。首报无请求身份，原因未明。
- **INT-032 · F10-029 / W10-153**　D 曾在等待确认归档两项的按钮禁用时中止。B 使用 `b6d4a542` 的 `fe13_lifecycle_pair --case round`，Firefox 桌面及触摸均通过。沿用原暂缓条件，两次操作均为同一控件实例，全套批次控件锁定。禁用时再点没有第二次提交。两行各归档、取消归档一次，最后仍未加载。D 待同条件复核。
- **INT-033 · F10-002 / W10-029**　D 首轮目录变成合成链接后的联合断言未通过。`fe13_lifecycle_pair --case rejected --narrow` 三核各 14 项浏览器、2 项服务检查通过。核验目录、待办、权限及既有操作后只提交一次，拒绝时显示警告，路径、名称和继续操作能力保留。最后一次元数据确认为链接，原生创建零次。D 原因待查。
- **INT-035 · F11-002、006、F16-011**　WebKit 的 H096 回执即刷新曾报待办访问错误。`25997b56` 在 `fe13_blank_pair --case immediate` 和 `--case rendered` 额外核对导航后新请求的 H070、设备、目标、代次及完整空索引，旧页响应不得抵数。三核双视口两种时机 12/12，174 项浏览器、48 项服务检查。无待办页面错误，H108 仅有原编号消息一次，每场 `turn/start` 一次。原版 A 的首次错误仍交主线复验。
- **INT-038 · F03-024 / W04-057**　D 曾在换号后等待迟到邀请交付时中止，未到可见性检查。Chromium 的 `test_rust_late.run(root, None, dist)` 原题和临时计数各通过一次。保留 12 秒页面时限，邀请服务 201、交付完成、浏览器接收、释放身份核验各一次，请求失败零次。旧面板退出，未瞬时插入旧邀请，新账号列表为空。旧身份每次提交只签发一次。D 应分查已取消请求、路由交付和页面接收。
- **INT-040 · F09-073 / W09-226、227**　C 曾在无效副本后观察到两个目标的回读次数为 1、2。B `catalog_receipts_pair` 加 `current_order.ranks-reads` 计数，三核桌面各 13 种异常回执均通过。缺失和重复排名均为真实 H114 成功后只改页面副本，提交一次，每目标 H073 各一次，与原真实回执完全一致。另三核触摸只核对撤权与迟到回执，未覆盖桌面 13 种变异。原 C 的额外读取来源仍未证实。

### 排序、提示词和手机手势

- **INT-049 · F21-116 / W09-223**　排序冲突时曾在 5 秒内未见内层已读调用。Chromium 触摸 `test_rust_order_seen.py` 四场均完成。另按每次可见后重置的 CDP 计数，四种时序各两次访问，5 秒内外层与内层 `markSeen` 各一次，观察为 9～76 毫秒。交付前 H074 均为零。保存成功、更新回复、移除目标、409 冲突交付后分别为 1、0、0、0，最终修订为 [1,2]、[1,1]、[1,已移除]、[0,1]。刷新后仅成功场景的原可见回复为已读。额外 `fe13_order_seen` 首次漏加 `tests` 导入路径，补齐后双视口通过，另属 F21-112。
- **INT-050 · F21-034、035、040 / W15-165**　D 曾在第二端主动再保存的联合检查中断。B 复核 `1f1b7e2a`，`fe13_prompt_pair` 三核双视口 6/6。第一端 GET、GET、PUT、PUT，第二端 GET、GET、PUT、GET、GET、PUT。第二端冲突 409 后读回修订 1，保留在途新编辑和焦点，第一端主动提交修订 2 后第二端读回，再主动提交修订 3。逐端验证列表顺序、编辑器关闭、聊天草稿未变、消息零提交。原中断未再现。
- **INT-053 · F22-035、F18-085、F21-094 / W19-621、658**　Chromium 375×812 触摸 `test_rust_chat_controls.py` 原题在启用终端时通过，禁用终端、从菜单进入工作计划后右滑，等待面板移除在 `rust_chat_controls.mjs:249` 超时。首轮无落点，不能确认原因。另保留横坐标 75、向右移动 170 和原时限，分别观察标题高度起点与连续三帧稳定的正文起点。两组各 6 次均命中正文非控件，有滑动预览，正确返回聊天或原菜单，终端开关两种场景同步修订分别 9、3，原生写入零次。`node --test tests/fe13/plan-gesture.test.mjs` 三核各 2/2，含落在控件上的反例。Chromium 为模拟触摸，另两核为合成 DOM 事件。请联调保留首败，复核命中及手势启动条件。

### 并发、恢复与外观

- **INT-056 · F11-023～026、F13-010 / W16-162、179、186、191**　原用例把目录核验和控制刷新混为同一 GET。复核 `5cf8d78d` 与 `622b3061`，`node --test --test-concurrency=1 tests/fe13/upload-catalog-race.test.mjs tests/fe13/upload-sequence.test.mjs` 三核各 19/19。模拟工作台内区分逐件核验与额外刷新，覆盖相同请求、缺核验、未交付回执、路径不变版本变化、两件之间变化、换会话与取消。真实隔离 SFTP 文件结果另见 INT-008。`25997b56` 修订历史测试的目录版本参数及响应观察，保留原始断言。`run_browser.py --fe13 --suite history --match uploads-project.test.mjs --cases --conditions` 在旧适配器 Chromium 为 6/10，更新后三核各 10/10、各 70 行断言。两个适配器测试模块共 15 项通过。
- **INT-058 · F21-031 / W09-106、107、199**　D 的 Python 参照曾出现未分类 GET。Chromium `test_rust_order_keys.py` 原题和逐键观察通过。单目标和跨目标，最近排序和手动排序中首行上移、末行下移共 8 次，全页每次请求数均为零。有效换位单目标写一次、跨目标两次，真实回执和偏好回读一致。保留全页零请求判据，未复现旧 GET，来源不明。
- **INT-060 · F16-011、F19-021、023、024 / W08-029、W20-052、057、066**　`25997b56` 在 `fe13_blank_pair --case immediate --cancel-reload --cut-limits-body --reload-ms 950` 真正释放 H064 的 200 和除末字节外的正文，在导航抵达后中断，再以 204 取消导航。原先只延迟正文的 Firefox 两场无法保证页面先看到响应头，单列。截断后两个 Firefox 输入都在 10 秒内缺少新 H064，原条件仍失败。此时已确认 H096，观察到一次额度请求、一次中断、一次 WSS 关闭、两次连接，未走最终原生和历史核对。Chromium、WebKit 在首轮截断对照 4/4。增加新文档待办核对后，Chromium 桌面另一次在取消阶段未通过，额度已读两次，正式刷新前记录初始化两次和资源错误一次，原因不明。其余三场及 Chromium 桌面原样重放两次均完成。

  单独追加 `--observe-reconnect`，Firefox 两视口均通过。保留 H045、H067、H086 的原时限，对断线后 H064 单列 30 秒间隔，并排除重连时无 Cookie 的静态入口读取。29.5 秒内仍只有一次 H064，第二次在 38,862 / 39,045 毫秒发起，原设备有效、H108 仅同一条、原生发送一次。`fe13_quota_navigation_pair --case body` 仅截断正文、不掉线时为 476 / 500 毫秒。`--case reconnect` 为 30,152 / 30,124 毫秒。`node --test scripts/frontend_acceptance/fe13_quota_clock.mjs` 2/2，前端 `node --test tests/fe13/quota-navigation.test.mjs` 7/7，含主动取消、失权、同设备重新绑定及旧代次。请主线与联调按 W20-057、066 区分传输中断和实时连接断开。独立观察不替代原 10 秒失败，不在前端绕开刷新间隔。
- **INT-061 · F23-045、F12-032、F20-038 / W21-007、W17-086、W23-014**　原联合断言要求控制未知时仍展示预览，另要求手动关闭已撤下的菜单。复核 `465c2539` 和 `b6d4a542`。Firefox 双视口 `fe13_receipt_guard_pair`、`fe13_detached_pair` 各 2/2。只改浏览器交付副本模拟拒绝。未核验内容暂隐，未决号、草稿和禁发保留，恢复后预览一次。明确拒绝仍显示未执行，同号第二目标无旧内容，两目标原生启动为 1、0。`fe13_binding_exit --menu automatic` 2/2。强制选择 `--menu manual` 的两场均被拒绝，实测均为自动关闭。四场 Node 退出 0、有报告、无错误输出，旧通道清退，新实例不同，两次连接均关闭、输入零字节。未覆盖原版手动关闭或历史空报告原因。
- **INT-062 · F20-038 / W23-014**　撤权后先收到旧目录会让旧测试误读管理标记。复核 `dde6a50c` 和 `d2fd6c20`，`node --test --test-name-pattern='old H045|stale H045|retire a pane' tests/fe13/access-terminal.test.mjs` 三核各 7/7，含旧响应先到、后到、缺新读取，另核对限制、代次、撤权及退出。旧响应不能满足新状态，旧窗口及模拟通道退出，无额外输入、写入或悬挂等待。无真实终端验收结论。
- **INT-063 · F12-005、014、023、009 / W17-052、063、046、157**　旧测试把发送监听开始后、实际点击前的同址 GET 当作预检。`651a2369` 的 `scripts/probe-browser-receipts.py -v` 在 Chromium 和 Python 通过 6/6。按 `preflight_probe_controls` 单跑 `BrowserProbe.test_peer_finishes_turn_after_preflight_before_dispatch`，正常选第一条。受控取消旧请求后选第二条 H086，状态 200，输入版本匹配，H096 只暂缓一条。均完成两次原生启动、两次确认、一次拒绝。仅把预期版本改错时按预期失败，原生启动为零。只向观察数组加入一个重复项也被原断言拒绝，未实际发送重复消息。D 首轮空响应的原始时序仍无直接证据。
- **INT-064 · F09-068 / W09-241**　B 曾在最后一次跨目标长按后等写入 11 秒超时，复测无报告。Chromium `session_order_pair --narrow` 原题及 `current_order` 的 `ranks-confirm` 加 `rank_confirm_probe.traced` 各通过一次。保留先成功、第二端单目标变更、旧写 409、再次拖动、改选标题降序、丢弃回执的顺序。末次按下、移动和抬起各一次，无取消，长按后目标行偏移零。H114 一次、路由允许、真实 200 后按计划丢弃，两次 H073 均由写后请求匹配，修订 3、2，服务、页面和独立回读顺序均为 `0213`，后选模式保留。子进程退出 0、有报告、无错误输出，两目标原生写入零。首轮超时和复测空报告均无法追溯到具体阶段。
- **INT-066 · F21-002、003 / W24-006、120、122**　D 首次选择跟随系统后读到浅色。复核 `aa51dfd1`，`node tests/tab-sessions.mjs`、`node tests/theme.mjs` 模拟接口三核各通过一次。先设暗色再选跟随，已选跟随后再切换媒体，核对 PUT、当前媒体、根节点、网页配色及主题元数据、重载和历史初始化。另 `node --test --test-name-pattern='theme|appearance' tests/session-list-store.mjs` 2/2，覆盖媒体通知到达前读取当前值。初次偏差原因未证实。
- **INT-067 · F11-026 / W16-214**　旧输入在选件前失效，可能只命中 H086，未证明 H101 发出。复核 `9ea88496`，`fe13_upload_expiry_pair --case owned-control` 与 `--case owned-transfer` 三核双视口共 12/12。每场独立控制刷新一次，目录核对一次。前者 H086 返回真实 401、零文件请求。后者 H086 成功并暂缓交付，临时登录过期后首件实际发送一次、H101 返回真实 401。均仅触发一次失效、H027 确认匿名并返回登录，未发第二件、未落盘、无消息和原生启动。原 D 仍需按两条路径复核。

资料弹窗的类名现在落在外层遮罩，作用域规则通过 `.account-profile :deep(.dialog)` 约束内层最大宽度。体积实验前后分别进入用户资料，三核各对照桌面 1360 × 840 和模拟手机 390 × 844，六对合成截图各自的 PNG 字节完全相同。桌面弹窗 400 × 425，移动端 366 × 413，焦点均在弹窗内，可用 Esc 关闭。对应 SHA-256 前 12 位如下。

| 内核 | 桌面 | 模拟手机 |
| --- | --- | --- |
| chromium | `a93cf9c870ed` | `952e77d8d332` |
| firefox | `f012cdcbd39a` | `5bc7850dc94f` |
| webkit | `6242773973c9` | `bbfe98f2d4d1` |

上述 INT-007 夹具与人工确认过的源码定位提交为 `c02a2dc8`。在 `79bf0ba0` 核对 21,890 个引用，原位 13,232，按上下文迁移 8,251，人工确认替代位置 407，未定位 0。候选脚本保留唯一命中要求，指向实现不代表行为已经验收。另见[性能和内存复核](frontend-017-performance.md)。

### INT-019、INT-020 导航与保存焦点

原始问题在 010 的 A，原版导航返回在三核分别有 15/25 项未同时满足旧条件，Chromium 的两倍缩放在保存后的焦点等待超时。B 原批次未见该失败。本轮在 `25997b56` 的独立生产构建按 017 规则重验。模拟接口与 390×844 触摸视口，不含真机、原版复验或跨分支销号。

- **INT-019** 对应 F21-054、W24-014～017、W24-191～192 等。Chromium、Firefox、WebKit 各跑 `npm run test:rail-focus` 25/25，覆盖原入口、导航栏折叠、固定与短屏、抽屉切换、同一次 Esc 中移焦以及点击和触摸。另跑 `node tests/workspace-panel-guards.mjs` 各 20 项，含可用、禁用、inert、隐藏、负 tabindex，每种各测保持原位和移到其他控件。原触发器失效时没有再次聚焦旧节点。可用替代导航适用于当前布局。
- **INT-020** 对应 F21-060、W24-767～768、H016。三核 `node --test --test-name-pattern='W24-76[78]' tests/interaction-review.mjs` 各 6/6，覆盖保存、拒绝、面板销毁和用户移焦。新增 `node --test tests/fe13/settings-focus.test.mjs` 各 2/2。键盘保存数值 74 后恢复按钮焦点，面板外 Esc 不关闭。第二次保存 76，响应前用户在输入框改到 77。两次 PUT 各 200，后一请求使用新修订，输入和焦点不变，无错误的旧成功提示。面板内 Esc 关闭且不再写入。Chromium 窄屏通过 CDP 设置页面缩放 2，复核两次保存后 visualViewport.scale 仍超过 1.95。Firefox 与 WebKit 测原视口。
- **按钮重建条件** 普通路径只禁用按钮，保存后仍为同一个节点。为单独核验重建条件，在 `79bf0ba0` 的临时副本仅给保存按钮添加 `:key="Number(saving)"` 触发 Vue 重建。确认旧按钮断开，保存已成功，原先捕获点击节点使桌面和两倍缩放两例均丢失焦点。改由当前组件的模板引用获取保存按钮，沿用可用、可见、未抢占焦点检查。相同受控输入在 Chromium 两例均通过。产品模板不包含实验 key。
- **可访问性** 三核 `npm run test:accessibility` 各完成 13 个场景和九组操作检查，axe 未报明确违规。自动扫描仍有 bypass、color-contrast 和 label-content-name-mismatch 未判定项，须人工核对。不能据此断言符合全部无障碍要求。

- **修改后回归** 以 `79bf0ba0` 加模板引用修复和专项用例再建，不含实验 key。三核的保存两文件合计各 8/8，导航各 25 项通过。Chromium 另跑 panel-guards、panel-focus 与可访问性检查均通过。核验 axe 未判定节点时，符号按钮均有操作名称，桌面和移动触发器抽样对比度最低约 5.44，设置深色次序按钮 18 个最低 15.39。部分处于滚动区外的消息元信息需实际滚动复核，导航绕过、伪元素、辅助技术朗读仍待人工确认。构建、预算、架构和身份预算通过。

## FE369–371 · 同一浏览器升级与回退

2027-01-01，Linux x64。隔离复制 `fe13_lab` 两个构建，A 的原版资源和两组 Python 后端均取 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`，B 的新版资源取 `79bf0ba0d20e367e1c80b6fa06a230bda8ab1de7`。同一回环 HTTPS 端口、临时证书、会话密钥、账号及个人 SQLite、同一 Chromium 158.0.8127.18 临时配置。依次启动三次独立 Python ASGI 应用，保留浏览器及 Service Worker。不替换 HTTP/WSS 响应。登录后预热刷新一次，后两次服务重启均由工作台自行发现入口变化并各重新加载一次。

| 阶段 | 页面及缓存入口 | 公开文件 / br / gzip | 读取修订 | 显式保存 | 累计文档 / 收到帧的 WSS |
| --- | --- | ---: | ---: | --- | ---: |
| A 初始 | `index-CbG0RSSP.js` | 105 / 58 / 58 | 0 | 浅色、正文宽度 73% | 2 / 2 |
| B 升级 | `index-P-UNJASv.js` | 116 / 85 / 85 | 1 | 仅改为深色 | 3 / 4 |
| A 回退 | `index-CbG0RSSP.js` | 105 / 58 / 58 | 2 | 无 | 4 / 6 |

- 三次均通过 `runtime_pair.verify_dist` 逐文件及协商压缩副本比对，汇总摘要与各自构建清单一致。每次核对缓存 HTML 与当前入口脚本 SHA-256。两次切换后上一版哈希脚本仍在缓存，新文档资源计时中均无其记录，缓存内 API 条目为 0。记录的是当前页面载入结果，旧文件仍会占用浏览器缓存。
- 一次登录、两次用户点击保存。三次账号、工作区、设备、设置读取设备头和数据库身份一致，数据库始终各一个用户、设备、Web 会话。B 和回退 A 均完整读回上次保存的设置，UI 主题、根节点和正文宽度一致，数据库独立复核为修订 1、2、2。每个文档均收到 WSS 帧，页面异常及观测到的外域请求均为 0。跨重启累计连接数不能当作同时在线数。
- 初次探索用 Esc 关闭原版保存后的设置面板，未关闭。换版专项随后明确点击「关闭设置」，保留原版焦点差异。已跑通两轮，第二轮加严逐文档 WSS 和缓存断言。反例将 B 当成 A，脚本在登录前拒绝。未接入 SSH、实际会话、真实用户数据或升级任务，未验证单文件安装器、数据库跨版本迁移、离线切换和真机。

复验时从仓库根目录指向同一 Python 基线的两套已构建投影。更换 B 时同步替换两处路径。

```bash
PYTHONPATH=.local/fe017-b/backend:scripts .venv/bin/python -B \
  scripts/frontend_acceptance/fe13_web_switch.py .local/fe017-a .local/fe017-b
```

## FE392 独立差异复核与 INT-003 追加修正

在 Linux x64 隔离副本核对 `7b4db3e5..79bf0ba0d20e367e1c80b6fa06a230bda8ab1de7` 的新版前端产品差异，包含 21 个源码文件及 Vite 配置。以下浏览器用例使用合成账号、目录、响应和事件，实际运行浏览器引擎与前端构建。范围截止上述提交及本项追加补丁，不覆盖随后其他产品提交、真实手机或实机 SSH。

### 原候选

- 复查 Goal 读写回执分离、同版本拒绝保留，批次 404 仅在仍有权限且读取原批次时锁定并保留人工核查，身份重读限制和二次断网恢复，模型标识与显示名称过滤，历史时间观察器的注册及撤销。Chromium 在 `tests/commercial-ui/receipts.test.mjs`、`tests/fe13/{access-identity,creation-ready,performance-clock,reliability-catalog}.test.mjs`、`tests/tasks/goals.test.mjs` 和 `tests/usage/models.test.mjs` 中针对上述行为和普通分页的 11 项通过。
- 核对账号弹窗共用、账号操作超时提示、更新保存状态与构建键名复用。Vite 取消了仅对大量 `.value` 访问模块启用的限制，仍校验属性长度、使用次数并跳过可选访问。这些变更中未确认其他生产回归。
- INT-003 / W08-121 仍有两条漏测路径。刷新时点击的请求在排队结束后才开始计时。已发出的请求若被刷新中断，原计时器虽然还在，超时提示要等刷新拿到首页后才能发布。Chromium 分别拦截刷新首页和续页，在点击后 12,502 ms 两者仍忙碌且没有底部提示。原来的直接续页超时用例可通过，无法排除这两种时序。

### 修正与证据

- `sessionPaginationStore.ts` 在用户发起续页时创建唯一 12 秒截止信号，刷新排队、传输和中断复用它。到期按同一请求清理在途或等待状态，仅在相同授权作用域、查询和可见游标上提示。旧响应和旧清理不能影响主动重试，刷新成功后以新首页的合法游标发起尚未超时的排队请求。没有更改 API、预算或截止时间。
- `node --test tests/session-list-store.mjs` 193/193。新增可控截止验证覆盖排队过期不补发、恢复时沿用原计时、换游标、迟到成功不覆盖新重试、取消后不提示。另做 Chromium 真实计时，用户点击后再等待首页约 3.5 秒，至 12,505 ms 已显示超时且按钮可重试，期间只发出一次续页。
- `tests/fe13/reliability-catalog.test.mjs` 在 Chromium、Firefox、WebKit 各 2/2。保留已有直接续页超时测试。新增场景允许正常 WSS 版本快照，单独抑制定时轮询。首个续页已获得响应但未交付，3 秒后主动扫描并扣住首页，原截止仍生效。浏览器查到提示分别在续页发出后 12,474、12,064、12,094 ms。点击重试后等待首页，释放后才增加一次同游标读取，旧提示清除，历史出现一次，无命令或生命周期写入。诊断中若同时禁止 WSS 版本快照，界面会转入重连，不能当作持续有权场景。
- Chromium 串行执行 `scripts/frontend_acceptance/fe11_paging.mjs` 及 `tests/fe13/catalog-{cycle,revocation,startup,status}.test.mjs` 16/16。原 FE11 真实计时信号分别为 12,000.3、12,000.3 ms，保留前台十秒轮询，覆盖迟到数据、游标循环、拒绝优先和首次目录加载。
- `npm run build`、`npm run quality:budget` 和本项三文件 Prettier 检查通过。相同基准的非终端非任务原始量从 1,441,150 到 1,441,535 字节，工作台压缩量从 182,292 到 182,435 字节，完整构建从 3,294,218 到 3,295,067 字节。实际交接候选需另测。
- 联调保留 B、D 组复验，重点在慢首页、用户原位重试和真实撤权分流。没有据此判定跨分支销号。

与 252c8e5d 合并复核后，会话列表共 307/307，reliability-catalog 与 settings-focus 三核各 4/4，隔离构建与全部体积预算通过。

[新版前端的分域复审与历史九项差距复测](frontend-017-coverage.md)

### INT-030 账号表单按原生时限复验

- 使用 `09b2ce52f7093f149161e8de66f227e34dc59e19` 隔离 B 副本和 Python `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。Chromium 158.0.8127.18，回环 HTTPS、独立临时注册表和合成用户。公开清单摘要 `fc72ece1f3e801fa6ad4f2eee088fb0aba4e7b3ab306f436f5535c157a80406c`，压缩摘要 `f64a9bd51bbc0e3e87554bc9193a428bc184c33ed9908d16a729174daf1f7d88`，四场和默认模式均一致。
- 在装配后的 B 副本用 `RC_FE13_ACCOUNT_WALL_CLOCK=1` 分别执行 `scripts/frontend_acceptance/` 的 `invitation_pair.py`、`issued_recovery_pair.py`、`recovery_deadline_pair.py`、`recovery_settings_pair.py`。保留原有请求、响应与表单计时器。在服务已应答后暂缓向请求调用方交付响应，只有原信号因 `TimeoutError` 中止才释放等待。观察从点击前安装监听开始，包含提交调度开销。回执仅增加预期和实际毫秒数，不记录输入值。
- 四场分别通过 47、17、16、15 项，共 95 项。原加速模式复跑 45、17、16、15 项，共 93 项。Node 语法和 Prettier 检查通过。

| 交互 | 实测毫秒 | 用户实际可核对的结果 |
| --- | ---: | --- |
| W03-148 注册 | 15040 | 服务已创建，保留用户名，清空两次密码，主动返回登录后可用新账号进入。 |
| W03-149、150、151 自助恢复 | 15026、15030、15037 | 恢复码、问题、两者组合均保留原方式和核对所需字段。密码与已输入答案清空，逐次用新密码核实原用户。 |
| W03-152 管理员签发找回 | 15034 | 保留账号和一次性码，清空两次密码，重新登录同一临时用户核实结果。 |
| W03-153、154 定向及开放邀请 | 15036、15033 | 用户名和凭据保留可核对，密码清空，手动返回登录并用设置的密码逐个核对，仅一次兑换。 |
| W03-156、157 找回设置 | 20071、20131 | 读取到期展示错误并解锁。保存到期清空答案、保留方式和问题，关闭重开核实实际状态，随后显式再保存得到新码。 |

以上写操作均提示「请求超时，结果待核对」，没有自动重发。服务已经受理的邀请和找回通过登录核对，未重复消费一次性凭据。模拟了真实服务成功后浏览器尚未交付的时序，未断开真实网络链路，未覆盖 Rust、实体手机或真实用户。

### INT-060 · 固定 B 的分项计时

相同的 `09b2ce52` 产物与 `8e1e7347` Python，模拟目标和两个视口。以下结果分开判定，保留所有原始超时、刷新间隔和异常守卫。

- `fe13_blank_pair.py --case immediate --cancel-reload --cut-limits-body --reload-ms 950` 原时限 4/6。Chromium、WebKit 各两场 15 项通过。Firefox 两场在 11 项后、发出首条消息后的并发等待中超时，末次检查为 F16-011.send。另加 `--observe-reconnect` 的两场各通过 16 项，第二次 H064 分别相隔 38,706 和 38,893 ms。H108 历史只出现一次消息。后两场不抵消原失败。
- `fe13_quota_navigation_pair.py --case body` 只切断正文，Firefox 原事件间隔桌面 514、触摸 495 ms。只读恢复，未断开 WSS。新增页面发起时钟后，两组为 502 和 480 ms，页面派发 500 和 479 ms。
- `--case reconnect` 同时断开 WSS。首次桌面 30,044 ms 通过，触摸 29,968 ms 未达到 30,000 ms。首败只记录测试进程收到请求事件的时间，缺页面派发时刻。补充观测仅在隔离页面记录同源额度请求发起间隔和浏览器网络间隔，不保存地址、响应或身份。仍沿用原 Playwright 事件断言。源码按本次 `pull` 开始时间限制刷新，使用独立的 12 秒在途读取上限。无依据把 32 ms 差额归给某个时钟。

| Firefox 断线 | 测试进程事件 ms | 页面发起 ms | 浏览器网络 ms |
| --- | ---: | ---: | ---: |
| 桌面 | 30,013 | 30,011 | 30,010 |
| 触摸模拟 | 30,026 | 30,024 | 30,024 |
| 触摸复测 1 | 30,086 | 30,082 | 30,082 |
| 触摸复测 2 | 30,133 | 30,133 | 30,132 |
| 触摸复测 3 | 30,145 | 30,143 | 30,143 |

- `--case steady --narrow` 取消导航但保留 WSS。Chromium 452 ms 通过。WebKit 1,023 ms 已显示恢复额度，随后 FE3.account.scope 失败。临时增加分类计数后桌面一次、触摸两次均观察到导航开始 16 ms 后的浏览器读取错误，每场一次。窗口错误、未处理拒绝和守卫拦截的请求均为零。第二次 H064 在 1,006～1,030 ms 内出现。未放宽页面异常守卫。
- [无 RC 的回环对照](../../rust-frontend/scripts/probe-reload-fetch.mjs)枚举请求在刷新前完成、在途和刷新期间发起，分别开关路由并测两种视口。仅 WebKit 刷新期间的 4/12 观察到 pageerror，拒绝已捕获，服务未收到该次 GET，窗口错误、未处理拒绝均为零。Chromium 12 场均无异常。该对照可重现同类浏览器事件，不能确认应用中每次失败的具体请求。独立联调仍须核对原组合时限与 W20-057 的适用条件，以及真机导航行为。
