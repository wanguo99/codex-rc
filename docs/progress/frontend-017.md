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
