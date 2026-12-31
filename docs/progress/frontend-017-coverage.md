# 017 新版前端功能复审

2027-01-01 · [整改记录](frontend-017.md) · [原始编号、请求与复验条件](frontend-017.tsv) · [历史覆盖口径](frontend-fe13-coverage.md)

## 核对范围

主线定义固定为 [8e1e7347](https://github.com/wanguo99/codex-rc/commit/8e1e7347c34440738a87baf6ce4a6781f71cebd7)，新版产品固定为 `09b2ce52f7093f149161e8de66f227e34dc59e19`。使用当前分支的验收脚本运行下列只读检查。

```bash
PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance .venv/bin/python -B \
  scripts/frontend_acceptance/fe13_mapping.py --check --candidate 09b2ce52f7093f149161e8de66f227e34dc59e19
```

- [唯一产品清单](../product-inventory/README.md) 对应 1,442 个 F、7,152 个有效 W、6 个已替换 W。双向关系 8,388 条，942 个 F 有直接 W，另 500 个独立功能保留原责任和证据，包括 [166 项前端相关取证](frontend-fe13-independent.tsv)。140 个操作包括 114 个 HTTP、10 个工作台事件、14 个终端消息、2 个静态入口。只读复核未创建新的产品定义。
- 对比冻结清单，本轮工作版本报告 490 条引用变化、111 个定义有编辑。其中保留原 185 处移动和 4 处修订的统计口径。源码定位共 21,890 条，原位 13,036、按块迁移 8,442、复核后通过唯一代码片段重新定位 412，未定位 0。共有 4,769 个编号的定位变化，含文件行号移动。旧摘录只作为历史记录。复核包含原版源码与检查、新版候选位置、服务和工具边界。
- 原表中 4,444 个通过、2,699 个部分、9 个差距是旧验收结果。按域列出的核对入口举例说明本轮覆盖范围，不能用 100% 定位率推断全部业务均通过。各行关联 F 可能跨域重复，计数只在行内去重。

| 交互域 | 生效 W | 关联 F 去重 | 变更涉及 W | 原通过 / 部分 / 差距 | 本轮复核入口与边界 |
| --- | ---: | ---: | ---: | --- | --- |
| [W01 应用启动](../product-inventory/interactions/W01.md) | 31 | 16 | 0 | 3 / 28 / 0 | 匿名与登录入口、静态文件、断连重建。runtime、worker、换版回退 |
| [W02 登录认证](../product-inventory/interactions/W02.md) | 55 | 21 | 0 | 18 / 37 / 0 | 缺字段、429、退出回包丢失和跨页锁定。INT-031、runtime |
| [W03 账户与找回](../product-inventory/interactions/W03.md) | 188 | 26 | 13 | 138 / 50 / 0 | 邀请与找回超时、换号迟到、资料弹窗。INT-030、038、三核截图 |
| [W04 用户管理](../product-inventory/interactions/W04.md) | 119 | 28 | 0 | 93 / 26 / 0 | 管理员及普通用户隔离、成员与设备。access-identity、access-boundaries |
| [W05 设备登记](../product-inventory/interactions/W05.md) | 105 | 33 | 0 | 46 / 59 / 0 | 首次信任策略、平台入口、已有密码。ssh_forms，未连接外部主机 |
| [W06 连接管理](../product-inventory/interactions/W06.md) | 178 | 47 | 2 | 95 / 83 / 0 | 目标在线、断线和手动恢复。INT-016、043，迁移缺证提示待正式状态 |
| [W07 工作台导航](../product-inventory/interactions/W07.md) | 429 | 58 | 0 | 322 / 107 / 0 | 列表和窗口定位、菜单、返回及 Windows 复制。navigation-workspace、windows_copy |
| [W08 会话发现](../product-inventory/interactions/W08.md) | 134 | 40 | 3 | 47 / 87 / 0 | 扫描、游标、搜索、原位重试、迟到隔离。INT-003、043，catalog_scan |
| [W09 会话整理](../product-inventory/interactions/W09.md) | 268 | 77 | 1 | 136 / 132 / 0 | 排序临时预览、跨目标拖动、冲突已读。INT-037、040、049、058、064 |
| [W10 会话生命周期](../product-inventory/interactions/W10.md) | 327 | 46 | 3 | 225 / 102 / 0 | 创建复核、历史恢复、归档和批次拒绝。INT-032、033、042，fe11_archives |
| [W11 工作目录](../product-inventory/interactions/W11.md) | 107 | 21 | 0 | 49 / 57 / 1 | 授权目录、搜索、分页、最后复核。INT-012，fe11_creation |
| [W12 消息阅读](../product-inventory/interactions/W12.md) | 279 | 64 | 0 | 182 / 97 / 0 | 选中、实时与历史、阅读锚点、未读。conversation、chat-refresh、INT-049 |
| [W13 消息渲染](../product-inventory/interactions/W13.md) | 200 | 29 | 0 | 186 / 14 / 0 | Markdown、图片、代码、表格与超长行。reading、plan-stream-performance |
| [W14 执行记录](../product-inventory/interactions/W14.md) | 175 | 21 | 0 | 136 / 38 / 1 | 历史三页、近端与输出。fe11_activity，重复游标仍须分层判定 |
| [W15 消息输入](../product-inventory/interactions/W15.md) | 231 | 23 | 3 | 149 / 82 / 0 | 草稿隔离、焦点、重连与提示词。INT-007、022、050 |
| [W16 附件与上传](../product-inventory/interactions/W16.md) | 243 | 39 | 16 | 203 / 40 / 0 | 普通附件、目录版本、进度、取消、预览下载。INT-008、056、067 |
| [W17 消息执行](../product-inventory/interactions/W17.md) | 224 | 41 | 0 | 123 / 101 / 0 | 发送、追加、停止、回执与刷新。INT-010、035、063、065 |
| [W18 人工交互](../product-inventory/interactions/W18.md) | 954 | 62 | 1 | 611 / 343 / 0 | 审批、多选、保留输入、同键修订和关闭。INT-009、interaction_answers |
| [W19 计划与目标](../product-inventory/interactions/W19.md) | 790 | 109 | 8 | 629 / 154 / 7 | 窗口尺寸、折叠顺序、计划回读和目标。INT-023、028、044、045、053、I113 |
| [W20 模型与用量](../product-inventory/interactions/W20.md) | 247 | 29 | 0 | 176 / 71 / 0 | 模型、推理、偏好、恢复与额度。INT-021、036、060，usage、fe13_preference |
| [W21 操作核对](../product-inventory/interactions/W21.md) | 174 | 22 | 0 | 68 / 106 / 0 | 回执核对、只读恢复和人工处理。INT-042、061，commercial-ui/receipts |
| [W22 实时同步](../product-inventory/interactions/W22.md) | 224 | 59 | 0 | 41 / 183 / 0 | 设备切换、WSS 复订阅、通知、空闲和恢复。runtime、wakeup、双端长稳 |
| [W23 独立终端](../product-inventory/interactions/W23.md) | 676 | 71 | 0 | 225 / 451 / 0 | 面板替换、撤权、输入、粘贴及触摸。INT-061、062，合成终端 |
| [W24 系统与扩展](../product-inventory/interactions/W24.md) | 794 | 89 | 3 | 543 / 251 / 0 | 主题、系统配色、设置焦点与更新。INT-019、020、066、I114 |

## 实现差异与未决事项

- 明确补齐的差距包括续页从点击起计时、错误重读与拒绝回执分离、账号请求超时、身份缺字段、无效模型过滤、批次核对 404、设置按钮重建后的焦点及重复保存提示。原有工作计划键盘规则、权限变化时的 Goal 草稿保护、双端同键问题及附件移除沿用通过专项的实现。新增时钟条件与资料弹窗复用只调整渲染和公共组件。
- I080 依赖的 H086/H101 目录版本已在主线契约及新版上传路径实现，当前拒绝与允许的证据见 INT-008、056、067。I084 的 W23-014 要求撤下失权目标的握手、观测、面板和旧槽位，保留摘要的条件仅适用于目标本身仍可管理的终端能力变化，见 INT-061、062。旧问题表的状态不重写。
- INT-016 缺少导入来源确认的专用可见状态。INT-037 的同号和换号需要服务区分。INT-042 界面依赖服务正确返回 404。INT-060 保留 Firefox 原时限不通过记录。上述范围不通过前端猜测补造状态。旧 Rust 进度表中的 61 个待完善 F 仅属冻结记录，不能代替本轮 D 组结果。
- 新版独立构建，无按后端语言分流。用户可见的能力依据部署声明和已核实授权决定。两套页面继续保留各自入口和依赖锁。当前抽查没有发现应随正式切换删除的产品接口。旧的测试选择与运行时兼容分开维护。

### 九项历史 D 差距的同包复验

`468e1543:docs/progress/frontend-fe13-integration.md` 第 102、105 行的 4,444 通过、2,699 部分、9 差距取自前端 `013b64c1`。本分支 `frontend.jsonl` 末次记录已将这九条列为部分验证，其中目录和活动依据 `9515c24a`，计划依据 `0c923c75` 和 `026708b9`。旧 017 批次用 `e1f4650e`、`622b3061` 和 `7802d126`。保留旧记录，下面单列新样本。

- 前端 `79bf0ba0d20e367e1c80b6fa06a230bda8ab1de7`，B 用 Python `8e1e7347c34440738a87baf6ce4a6781f71cebd7`，D 以 `--rust-binary` 指向 Rust `15b1ce44002c1a71281f67bda630b2513491b96c`。Chromium 158.0.8127.18 桌面 1360×840，真实回环 HTTP/WSS 服务与合成 SSH、App Server。
- 12 场响应的前端清单摘要均为 `3b9f7f6dee9f82e3a01e632f58068d31e37a03d04f4fb42b4b682616fd041f00`，压缩摘要均为 `b1dec156a0dfecd97107e6d4513e6c514b141cb16ffb2b6d51967e15e261f271`。116 个公开文件，Brotli 与 gzip 各 85。
- 在 `scripts/frontend_acceptance/` 依次运行 `fe11_creation_pair.py --case paths`、`fe11_activity_pair.py --case history` 及 `fe13_plan_pair.py --case` 分别选择 `stages`、`limits`、`report`、`timeout`。B 与 D 各场分别完成 16、55、13、32、8、9 项浏览器检查，服务端夹具校验均成功。每组共 133 项，含共用边界和重复场景，不等于 133 个独立功能。

| W 和关联 F | 本轮实测与适用边界 |
| --- | --- |
| W11-044 · F11-003 | H060 旧 D 多页原生回环出现不同公开游标。两组 `paths` 均返回已见游标，保留目录和当前选择，停止续读并提示预算。Rust 的 `directories.rs` 配合 `tokens/walk.rs` 在一次遍历内稳定标识原生位置，前端 `useDirectoryPicker.ts` 检查已见游标。 |
| W14-049 · F17-034 | 旧 D 在前置步骤中止。两组 `history` 均实际到达 `W14-049.middle`、`W14-049.newest`。H109 跨页返回先前游标，`activityPages.ts` 在合并前拒绝，保留原列表和两个恢复入口，再以原游标重取成功。H070 提供关联历史。原地不推进被服务拒绝另列 W14-048。 |
| W19-105 · F18-015 | `limits` 在同一活动轮次触发 15 次原生上报，无手动刷新，逐次核对 H088 自动重读和全新上报号。`stages` 用手动读取另证换轮、历史分组和高亮。两场没有专门注入切换时迟到的 H088。 |
| W19-108 · F18-012 | `limits` 验证 100、101、499、500 项、单项 4096 字符、总计 200000 字符整表替换。501 项、4097 字符、总量超限、空表、空白、非法状态和格式保留上次确认时间及正文，给出明确原因，后续合法上报恢复。 |
| W19-349 · F18-060、F18-113 | `report` 核对普通模式新轮 H096 预检、消息原文、设备、回执与唯一操作号，合成上游只收一次相应 `turn/start`。回执后仍等待 H088 绑定本轮有效上报，聊天草稿保留。 |
| W19-350 · F18-061、F18-113 | 向相同活动轮次追加 `turn/steer`，按 `expectedTurnId` 核验。取消重新划分时发送计数不增，确认后的空表保留原进度，主动重试成功替换。 |
| W19-356 · F12-021、F18-113 | 旧样本出现上报后仍等待或同一活跃轮提前解锁。`report` 中新轮和追加回执后均显示等待，禁用状态再触发不新增请求。首条原文在回复区可见，追加原文在请求和原生端核对。未独立注入旧目录滞后的全部时序。 |
| W19-358 · F12-021、F18-113 | `timeout` 实等至少 60 秒。无新清单时重读同对象 H088，原上报号、清单及草稿不变，界面解锁且未重发 H096。明确发送拒绝和实际轮次结束另验。 |
| W19-778 · F18-112、F18-113 | H096 生成和修订方案与阶段上报分开核验。相同内容再报时 `planRevision` 不变、`planReportId` 更新，提示阶段和进度未变，恢复请求入口。 |

**原失败解释。** B 的 `fe11_plan_pair.py` 实际通过 13 项。另一次 `fe13_plan_pair.py` 未带必需的 `--case`，仅触发命令行参数校验。D 首次运行的进程退出问题单列。D 第二次 FE11 前六项通过后止于 `FE11.rust.reportId.gap`。`plan_fixture.mjs` 和 `fe11_plan_pair.mjs` 在旧 Rust 路径专门断言重复上报没有编号，并预期旧截断和空表行为。当前 Rust 的 `sessions/checklist.rs` 校验线程、轮次、上限和格式，为同轮上报分配新编号，合法清单才替换旧值，`sessions.rs` 在接入时公开该编号。上述旧反例与当前正向规则冲突。原脚本和失败记录均保留，改用已有 FE13 正向入口，同时启用前端正向断言和服务夹具 `legacy_rust=False`，无需产品按后端类型分流。

另用前端组件夹具执行 `tests/tasks/modes.test.mjs`，Chromium、Firefox、WebKit 各 16 项通过，计划模块与 `79bf0ba0` 内容一致。覆盖 W19-356/358 的目录行仍旧、控制已更新、请求保持锁定、轮次结束后先重读再解除、明确拒绝不重发，以及 W19-105/778 的独立方案修订不能替代阶段上报。此补测不接真实后端。

本次同包样本触达九个历史差距，未再观察原有偏差。后续前端产品提交、其他浏览器、真机和正式四组候选仍按独立联调采样，保留既有部分验证记录，不据此销号。

### W19-053、054、115、488、489 历史阶段复核

- 旧入口 `plan_restore_pair.py` 的 B 回执里 `W19-053.release` 已在成功检查数组内。报告的 `failed` 沿用上一检查名，异常实际发生在 `plan_restore_pair.mjs` 第 115 行。旧选择器 `.plan-steps details` 同时命中清单组和各阶段，单元素读取失败，后续还要求整组默认收起并且没有任何进度条。主线 `40cd74db` 对 W19-115 要求默认展示上次确认的清单和进度。`TaskPlan.vue` 将单行摘要、清单组和阶段详情分层，只有历史时首组默认展开，进度条标记为「上次已完成阶段」。
- 保留 FE8 原题，新增 `scripts/frontend_acceptance/fe13_plan_restore_pair.py` 和同名浏览器脚本，沿用原 `RestoreTarget`、H088 真读取及浏览器写操作约束。两种服务采用同一正向预期。检查摘要单行收起、清单组展开、上次进行到第 2 阶段、历史完成 1/2、原确认时间和状态、无当前高亮及写入口。手动收放不重读，合成对端重新接入后自动重读并恢复操作区，浏览器没有请求恢复或启动任务。
- 以 `79bf0ba0` 已构建资源配 `8e1e7347` Python，在隔离回环服务及合成 SSH、App Server 上运行新入口，Chromium、Firefox 和 WebKit 分别运行 1360×840 桌面和 `--narrow` 390×844 模拟触摸，共 6 场各 6 项通过，均经过真实 `W19-053.release` 原窗关闭分支，触摸另测右滑返回。Chromium 右滑经 CDP 命中，Firefox 和 WebKit 用合成触摸事件。Node 语法和 Ruff 检查通过。未命中原窗保留分支。此场不含真实手机、服务进程重启或真实 Codex 会话。

### W16-154/162/180 目录替换与在途控制读取

- 关联 F11-023、F11-024 与 F13-010。工作台域首次全跑第 335 项 `checking=false` 在 `tests/workspace/project-upload.mjs` 原第 572 行等待打开会话的配置版本变化，7,000 ms 超时。相邻的 `checking=true` 通过。首败日志缺少逐请求时间线，无法断定当次有哪一次旧读取。
- 从 `09b2ce52f7093f149161e8de66f227e34dc59e19` 的隔离前端构建复制完整目录。Node 22.23.5 下在 Chromium、Firefox、WebKit 运行 `node --test --test-name-pattern='W16-154/162/180 catalog replacement' tests/workspace/project-upload.mjs`，每个引擎连跑三轮。两种控制读取分支在修订前原样 18/18，修订后 18/18。
- 单独控制旧读交付顺序。文件选择器打开后触发一次工作台刷新，等 `GET /targets` 已收到配置版本 1，再发布版本 2 并交付先前结果。原夹具无差别扣住同地址 `east/active-threads`，令旧刷新阻塞新刷新。三引擎均复现同一 7,000 ms 超时，退出时仍为版本 1。Chromium 在实验启动后 284 ms 即扣住旧目录。
- 测试改为仅在已打开会话切换到新配置版本后扣住对应目录，且等待该目录请求真的被拦下再继续。应用源码和接口未改。修订后三引擎受控重放 3/3。保留 7,000 ms 限制、300 ms 观察窗口、旧控制回执交付、旧文件选择失效、附件入口恢复、零上传及零命令写入断言。Chromium 复跑整个 `tests/workspace/project-upload.mjs`，20/20 通过，文件格式检查通过。
- 证据为三引擎模拟工作台试验。确认存在夹具竞态，尚无证据证明产品会向替换后的目录发送旧文件。全量复跑及跨分支验收另计。

### 双后端的分页复验

`fe13_paging_pair` 原脚本在 D 完成 6 条浏览器检查和底层游标检查之后，因只接受 Python 模式退出。保留原生目标、拒绝位置、游标、读取次数和所有浏览器断言，允许指定 Rust 二进制。产品 `09b2ce52`，B、D 桌面及模拟触摸各 6 条通过，原生层每场三次同游标，包含一次 503 和主动重试。这里没有模拟 12 秒截止，慢首页与中断的真实计时另见 [INT-003 复核](frontend-017.md)。
