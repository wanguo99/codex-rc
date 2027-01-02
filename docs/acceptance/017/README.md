# 017 · 联调 10 冻结候选与整体收录评估

**暂缓收录。** 09 已完成迁移和回退演练，导入后的首次自动恢复仍受阻。四组构建可复现。D 仍有业务输入未通过，工程审计和完整打包尚未完成。保留主线现有原版入口，未收录、切换、部署或发布。责任与解除条件见[问题台账](../../issues/review.md)和[同批对照](../../comparison/017/README.md)。

## 版本与成品

[固定清单](../../../integration/batches/017.json) · [来源树与锁文件](versions.json) · [冻结摘要](freeze.json) · [四组启动和产物](matrix.json) · [08 定向复验](../../progress/integration.md#batch-017) · [09 升级回退](migration.md)

批号 `885c89fee5e7455da4dad41d611eb751`。主线 `e1f4650e` 提供原版页面、Python、公共契约和当前清单。新版页面 `622b3061`，前端交接 `7b4db3e5` 仅供阅读，Rust `7802d126`，联调装配 `5a19f17b`。阶段 10 重新核对同批四组和 Devtool 0.35.14 的来源。沿用 08 已构建的四个成品，工程另行装配，A、B、C、D 的工程批号前缀依次为 `7a98f283`、`6b7f3385`、`dbfa7fc3`、`9830aebc`。工程装配逐一核对来源，页面和单文件摘要均与下表一致。旧批次只作定位。

| 组 | 实际运行 | 静态文件数 | 页面摘要前缀 | 程序字节 | 程序摘要前缀 |
| --- | --- | ---: | --- | ---: | --- |
| A | 原版 Web 与 Python | 221 | `0187dac47ce4` | 48,884,800 | `3ef1ce958137` |
| B | 新版 Web 与 Python | 283 | `ccc705bbe6a6` | 48,946,720 | `ab81e93c179c` |
| C | 原版 Web 与 Rust | 221 | `0187dac47ce4` | 31,108,472 | `7a861d1e422f` |
| D | 新版 Web 与 Rust | 283 | `ccc705bbe6a6` | 31,107,704 | `16fe40be38fa` |

A/C、B/D 分别使用相同的受控 Web。四组 `test-integration` 均通过。浏览器双端与切换专项的 A/B 使用同版主线 Python 源码与受控页面，C/D 使用对应的 Rust 程序。单文件启动和服务源码实测分别记账。用 A 页面冒充 B、D 的反例被拒绝。[前端验收工具自检](frontend-checks.json)为 18 个模块、159 项。全部运行在 Linux x86_64，使用隔离合成账号、状态副本、目标和回环服务。桌面与触摸视口不证明实体设备、其他平台或生产网络行为。

## 六项收录条件

| 条件 | 当前判断和复验入口 |
| --- | --- |
| 原版能力与 Rust 独立实现 | 部分验证。Rust 程序独立启动，服务样本未把占位响应算作成功。原版差异、导入后的连接恢复、历史回放未到达的路径仍待确认。见[逐项对照](../../comparison/017/README.md)。 |
| 每项定义均可追查 | 已建立按版本、组合和编号查询的索引。[18 项历史适用性及 5 项部分实现](../../comparison/017/legacy.md)逐条列出。浏览器未测项、旧夹具提前停止及协议总表复核缺口仍在。 |
| P0、P1 与功能差距清零 | 未满足。P0 四项均维持关闭，P1 尚余 12 项。按[问题台账](../../issues/review.md)逐项复验，产品取舍见[七项裁决](../../progress/integration.md#decisions-017)。 |
| D 独立验收和工程门禁 | 未满足。保留业务失败、未验证的真实终端输入及 INT-018 可信审计阻塞。不得用 A/B/C 或离线补验折算 D 的通过率。 |
| 数据、升级和整套回退 | [09](migration.md)成功覆盖显式重连、重启和迁移前整套回退。导入首次接入 0/12，损坏批次读取仍有分歧。见 INT-016、042。 |
| 原版独立构建和完整交付 | 单文件与页面已验证。包任务在审计阶段退出，完整发布包与拟收录树的隔离仍待验证。 |

仅完成冻结候选评估。保留原版入口，未合入任何开发分支，未执行正式切换、部署或发布。

## 双客户端四组结果

[逐组核对](../../comparison/017/retests/summary.json) · [首败与重放对应行](../../comparison/017/retests/failed.tsv) · [分套复测](retests/)

43 套的独立输入按组合、套件、场景、内核和视口核对。每套保留需要的双设备先导。复测仅选首败输入及必要的先导，保留不同失败位置。失败指该输入未通过，包括超时、夹具、缺报告和已观察到的产品差异。

| 组 | 业务通过 / 首轮 | 先导通过 / 首轮 | 首败 | 复测通过 | 复测仍未通过 | 复测附加先导通过 / 总数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 812 / 923 | 146 / 146 | 111 | 2 | 109 | 45 / 45 |
| B | 889 / 908 | 137 / 137 | 19 | 0 | 19 | 18 / 18 |
| C | 808 / 925 | 147 / 147 | 117 | 4 | 113 | 54 / 54 |
| D | 865 / 918 | 146 / 146 | 53 | 3 | 50 | 38 / 38 |
| 合计 | 3,374 / 3,674 | 576 / 576 | 300 | 9 | 291 | 155 / 155 |

D 的失败重放中，18 个输入属于分页超时提示、首次原生身份及整体管理权限撤下三项待裁决行为。另有 32 个输入分布在旧上传条件 6 个、上传中发送 12 个、旧设置 7 个、计划找回 4 个、旧发现 2 个和旧提示词 1 个。保留失败和未完成的断言，现行对照只解释各自覆盖到的环节。 D 另有两次 W09-226 与一次消息交付前登录中断，均在同输入重放中恢复。

### 旧用例与当前定义

| 问题 | 当前批次的观察和判定 |
| --- | --- |
| INT-003 | [历史续页](lifecycle.jsonl)两轮 A/C 走过迟到页拒收、静默、503，第三次加载未过 W08-120 联合断言。B/D 的 `history` 通过，`history-spec` 静默检查失败。提示语义交所有者裁决。 |
| INT-006、007 | [提示词](priority.jsonl)和[丢稿复现](draft-loss.jsonl)的 A/C 仍有取数总计或更早登录失败。独立[启动读数](prompt-startup.jsonl)和[保存冲突检查](prompt.jsonl)支持维持 INT-006 的关闭结论。INT-007 仍待修订旧用例。[重开](prompt-repeat.jsonl)、[检查](prompt-inspect.jsonl)、[双端](prompt-devices.jsonl)及[首个响应](prompt-first.jsonl)保留读取总数、开窗前中断或登录失败。[旧原生条件](former-prompts.jsonl)两轮均有 A/C 在 W15-165.followup1 中断，D 到页面末尾后缺合格报告。现行 `prompts-current` D 为 6/6，未到达的检查另列。 |
| INT-021 | [旧设置](former-settings.jsonl)两轮 C/D 各有 7 个业务输入未通过，分别止于登录、归档副本或置顶检查。[现行设置](settings.jsonl)四组共 120/120，含双端先导。保留原拒绝预期和现行成功路径。 |
| INT-023 | [旧找回](strict-return.jsonl)两轮 C/D 各 4 场均未通过原生尾检。旧脚本 `task_fixture_pair.py:80` 要求目标读取为零。[现行条件](changes.jsonl)中找回两种时序四组共 48/48，核对同一线程两次只读、卸载及恢复的次序。 |
| INT-028 | [目标用量](goals.jsonl)的 `goal-usage` 在 A/C 各 6 场首轮及重放均已见刷新目标，未通过 W19-700。该断言同时核对读取次数、作用域、用量和旧提示，不能据此单独归因于旧提示。操作失败及手动刷新未走到。B/D 通过。 |
| INT-030、031 | [账号和邀请](accounts.jsonl)两轮 A/C 的 deadline、invitations、links、recovery 各有 3 次失败，A 的 members 另有 1 次无合格回执。[原版超时、邀请与恢复](account-reference.jsonl)的 18 个业务输入均通过，[服务不可用](unavailable.jsonl)的四组桌面 Chromium 均通过。超时文案与匿名字段缺失按各自定义复核。 |
| INT-035 | [首条消息刷新](blank.jsonl)与[失败重放](retests/blank.json)中，A 的 WebKit 两视口收到首条消息回执后立即刷新，各观察到 1 次 `/pending` 页面访问错误。确认发送、开始重载、收到历史各 1 次。等渲染后刷新四组 24/24。B/C/D 立即刷新通过。页面报错不能证明发生重复写入。 |
| INT-039、040、064 | C 的[原触摸排序](ranks.jsonl)在 Chromium 两轮均未过 W09-241。[重新取坐标](ranks-live.jsonl)和[修订跟踪](ranks-sync.jsonl)各有一次 C 首败，复测均通过。首轮写入、预期和独立回读均为 `200.0213.0213.0213`，修订跟踪看到旧回复与写后快照不一致。[限写后请求关联](ranks-confirm.jsonl)的四组均过。这些观察不足以认定服务写入了错误顺序。[额外读取](ranks-reads.jsonl)的 C/D 各一例复测通过，保留原 `ranks-receipt` 中 C 对 W09-226、227 的失败。 |
| INT-041 | [旧写入断言](writes.jsonl)的 C/D 按钮和回车入口未取得有效运行报告。[串行声明](serial.jsonl)中四组按钮和回车共 48/48，含双设备先导共 72/72。按 H086 实际能力核对操作号和发送次数。 |
| INT-043 | [旧发现](former-discovery.jsonl)两轮 C/D 的 watch 在页面末尾后缺合格回执，backoff 已过初态，等待首次异常离线未果。[现行自动发现](discovery.jsonl)四组 watch、backoff 分别 24/24。 |
| FE13-I113、I114 | Plan 的 Shift 加方向键与同一修订再次保存遭拒后的成功提示均沿用[原裁决入口](../../progress/integration.md#decisions-017)。排序、面板和保存成功的常规样本不覆盖这些分歧。 |

## 上传与双端业务的边界

- [上传目录专项](upload.jsonl)及[工程落点、旧客户端和拒绝条件](../../progress/integration.md#batch-017)使用 017 原有证据。INT-054、055 的关闭依据保持有效。历史 `priority/uploads` 在四组各 6 个输入都通过 W16-167 后停止。前端夹具 `attachment_pair.py` 把第二个线程目录固定为 `/`，`attachment_pair.mjs:100` 却要求工程入口可用，之后还等待发出根目录 H101。当前 H086 无合法目录版本时应禁用入口。后继断言未执行，原失败保留。前端与联调应拆开有效非根目录的选件、草稿和根目录的拒绝检查。
- INT-008 单独使用合法目录保留原移除、编辑、进度与最终落盘条件。B、D 在三内核两视口的[提交前](removal-staged.json)和[201 等待交付时](removal.json)各 12/12。前者沿用 3 秒最终目录检查窗口。移除前后均只有内容一致的临时文件，尚未改名，136～353 ms 内完成移除，进度仍为 100%。后者首件已写入，浏览器回调仍挂起。两轮均允许编辑、禁止再选，移除图片保留普通文件，移除普通文件后保留文字与进度。最后各只有原目录 1 份正确文件，切目录后停止第二件，没有临时文件或消息写入。两轮都未执行原用例的取消、重试尾段。旧联合失败缺少分项值，不能认定历史丢稿或据此销号。
- [会话切换](transitions/)中 `upload_switch` 的四组原测均为 4/6。WebKit 两个视口都未走完原路径，复验仍失败。另用[真实文件传输观察](upload-transport.json)分离 HTTP 结果与页面收尾。8 次均有 201，原目录写入原件 20 字节，新目录 0 份。A、C 触摸末尾 `FE3.account.scope` 失败，[A 的独立切换](upload-switch.json)也在 WebKit 触摸走完返回和无重发后出现该错误，[重放](upload-switch-repeat.json)仍失败。原始布局检查尚未完整走到，保留 INT-029。
- [双端完成](completion-groups.json)、[原版完成](completion.json)、[不确定作答](answer-uncertain.json)及[其他组合](transitions/)分开看业务检查与真实推送。完成同步和不确定作答四组分别 24/24。完成同步的 A/B 记录 3 台设备、2 次前台处理、1 次入队和 1 次发送，C/D 对应的浏览器业务检查没有同层推送计数。原版计划等待的[执行次序](regenerate-check-runs.json)、[再生成](regenerate-check.json)和[复验](regenerate-check-repeat.json)仍卡在 `INT.regen.early.gap`，INT-001 交主线。旧题修订、旧队列清理、提示及禁止重复作答须逐项判定，双端完成不能代表外部推送已验。

## 历史回放与页面观察

### FE10 历史任务

逐项对照历史观察。首轮失败全部单独重放一次，每组的两轮明细按作业名关联。沿用当批脚本和原始预期。命中只表示复现历史观察。未命中包含业务差异、历史夹具差异、断言、超时与报告缺失，不按缺陷数相加。

| 组 | 明细 | 任务数 | 首轮命中 | 首轮未命中 | 重放后恢复 | 仍未命中 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [A](archive-A/summary.json) | [逐项](archive-A/jobs.jsonl) | 2,556 | 2,245 | 311 | 13 | 298 |
| [B](archive-B/summary.json) | [逐项](archive-B/jobs.jsonl) | 2,556 | 2,422 | 134 | 8 | 126 |
| [C](archive-C/summary.json) | [逐项](archive-C/jobs.jsonl) | 2,283 | 603 | 1,680 | 5 | 1,675 |
| [D](archive-D/summary.json) | [逐项](archive-D/jobs.jsonl) | 2,283 | 656 | 1,627 | 7 | 1,620 |

同一服务上的两版页面差异及旧能力断言分类见[四组对照](../../comparison/017/README.md)和[历史输入定位](../../comparison/017/triage/failures.tsv)。

### 历史工作台页面

[A 运行记录](../../comparison/017/ui/A/attempts.jsonl)与[B 运行记录](../../comparison/017/ui/B/attempts.jsonl)各从 215 个文件、每个内核 20 组开始。只对首轮有失败的组做整组重放，再按独立文件或必须一起选取的文件拆分。各轮分母不同，不能相加。通过数按 TAP，跳过只列首轮。直接观察按有效回执可关联到的 W 去重，浏览器和 Node 单独看。

| 组 | 内核 | 首轮通过 / 总计 | 首轮跳过 | 组重放通过 / 总计 | 拆分通过 / 总计 | 直接观察 W |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | Chromium | 1,382 / 1,456 | 0 | 1,176 / 1,250 | 1,176 / 1,250 | 3,314 |
| A | Firefox | 1,382 / 1,456 | 0 | 1,176 / 1,250 | 1,176 / 1,250 | 3,310 |
| A | WebKit | 1,380 / 1,456 | 1 | 1,174 / 1,250 | 1,173 / 1,250 | 3,255 |
| B | Chromium | 1,423 / 1,456 | 0 | 1,045 / 1,077 | 1,044 / 1,077 | 3,848 |
| B | Firefox | 1,423 / 1,456 | 0 | 1,028 / 1,061 | 1,029 / 1,061 | 3,825 |
| B | WebKit | 1,423 / 1,456 | 1 | 1,028 / 1,061 | 1,026 / 1,061 | 3,854 |

A 的 573 份和 B 的 497 份回执均已核对。Node 对应的直接 W 各 66 个。WebKit 跳过项为原生文本域拖动。详见 [A 汇总](../../comparison/017/ui/A/summary.json)和[B 汇总](../../comparison/017/ui/B/summary.json)。

- A 三个内核首轮有同名 40 项在加载模块时中断。按 Chromium 日志核对 25 个不同的源码相对路径，均只在 B 存在，如 `src/domain/interactionWindows.ts`、`src/adapters/http/client.ts`。这是新版组件测试对原版页面的输入差异，不能据此认定缺失 40 项产品能力。
- 两版 `uploads-project.test.mjs:379` 沿用四参数调用。当前上传端口的第三参是选件时绑定的目录版本，旧回执也缺该字段。B 的第 81、86、98、163 次运行可查。原样失败继续保留，产品结论另看本批 H086/H101 专项。
- B 的一组剪贴板夹具仍传 `canPasteFiles` 并监听 `pasteFiles` 事件。见 B 第 36、44、70、102、160 次运行。新版 `ComposerInput.vue` 接收回调，由 `SessionWorkspace.vue:2023` 绑定。另有 `proof-late-sync.test.mjs:210` 对 W22-107 只接受 `queuePendingRefresh(scope)`，见 B 第 143 次运行。当前调用还带 `'frame'`，目标与代次相同。前端应按现行接口检查真实效果，保留对错误作用域的拒绝条件。
- B 的 `early-catalog.test.mjs:59` 要求续页超时后没有告警，实际为 1 条。与双端 `history-spec` 的超时提示一并交 INT-003 裁决。
- A 的 WebKit 三轮 `proof-mid-motion.test.mjs:182` 重发后跟随到底部的联合检查未通过。此前已确认两次内容一致、独立草稿保留，未观察到丢稿。
- B WebKit 第 395 次运行的 `paths-late-notices.test.mjs:44` 单独执行时未观察到预期目标的活动列表请求。同内核前两轮未复现。A 的 WebKit 拆分项 `3-4` 在 `composer-prompts.test.mjs:586` 的减少动态效果检查中观测到 2 个动画，预期为 0，未到写入断言。保留两项单次差异，原因未定。

## 浏览器负载与资源

[通用驱动实测](load.json)首轮 39/43，4 项失败复测均重现。A 的弹窗触发器返回焦点三内核失败，保存后焦点在 Chromium 超时，见 INT-019、020。B 的 18 个视口检查均通过。两版原生无障碍脚本分别在三个内核运行，6 次退出 0。FE13 归档因 `Review main source changes` 中止，保留未核验，不能抵消通用脚本的失败。

| 页面 | 首 500 条 ms | 全 2,000 条 ms | 拖动帧间隔 P95 ms | 几何读取次数 | 拖动长任务 | 首次堆字节 | 两次采样堆增量字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 448 | 7,459 | 1,128.2 | 212,000 | 16 | 89,814,192 | 867,548 |
| B | 318 | 1,454 | 32 | 80 | 0 | 68,534,368 | 5,521,196 |

Chromium 固定四个目标，各 500 条，AB、BA、AB 交替。帧间隔合并样本取 P95，其他列各取三次的中位数。B 首次用堆较小，两次采样增量较大。未强制回收，不能据此认定泄漏或证明长稳。验收并行运行，时延只作观察。

两版三内核各 15 个启动样本，共 90 个，初次请求峰值 A 22、B 21，上限 24。身份查询各 1 次，后续消息、审批和普通读均为 0 次。桌面、移动视口连续切换会话，Chromium 各 60 次，Firefox 和 WebKit 各 20 次。各轮订阅数与切换数相符，保留 1 条连接、净增长 0。本批 A 的 WebKit 桌面手动回到最新后恢复尾随，INT-059 的历史失败仍保留。

## 工程、审计与原版入口

- 从独立干净的主线检出，使用原版配置执行 `./devtool build package --jobs 3`。[原版结果](original-build.json)中，源码归档 1,159 项通过校验，页面与 Linux 单文件都与 A 相同。后续审计未完成，命令退出 2。未产出、校验或发布本批正式安装包。候选参考源码进入未来主线后的打包隔离仍须在实际拟收录树复核。
- [工程 A](engineering-A.json)和[工程 B](engineering-B.json)在前端依赖审计处退出 2，后续任务未执行。自动审批拒绝向外部 npm 和 Python 服务发送依赖信息。[离线补验](offline-supplement.json)另记实跑的格式、浏览器、单元与体积检查，不补签原流水线。
- [工程 C](engineering-C.json)和[工程 D](engineering-D.json)的后端审计未完成。[C 审计检查](audit-C.json)和[D 审计检查](audit-D.json)仍缺合格的当批独立可信回执，INT-018 保持阻塞。解除时对准完整源码、配置、镜像及锁文件，在获准联网环境运行原审计并由独立签发方出具可复核材料，补跑受阻的工程和打包步骤。历史材料、离线测试和本地日志都不能填补这项缺口。
- 两版离线补验的 TAP 分别为 A 484/484、B 1,464/1,464，另各有 18 条 Chromium 浏览器检查。B 通过严格未使用项类型检查，418 个源文件中适配器外直接请求引用为 0。身份预算 A 为 19 处引用、17 个位置，B 为 18 处引用、16 个位置。体积预算 A 38 项、B 46 项，B 收紧 10 项、新增 8 项，均达标。
- Python 参考执行的 104 个模块按全部测试与跳过清单摘要核对。每轮 1,014 项，1,004 项通过，Windows 9 项和终端复用 1 项跳过。当前主线直接关联 855 个 F、726 个 W，不能外推为 Rust 结果。U0529、U0535 仅存历史名称。[Y001～019 独立脚本](reference-Y.json)在 A、B 分别 19/19。未把分开的离线日志合成一次通过的 CI。
- [C、D 的 Cargo 和过滤用例](native.json)各有 504 项通过、4 项按原配置忽略，两份通过清单的摘要相同。另验个人数据离线转换、5 个模拟服务管理场景、16 个发布校验向量、8 项更新链检查和历史标记。未执行真实服务更新。C、D 的页面与同版 A、B 体积预算逐项相符，前端 TAP 分别 484/484、1,464/1,464。
- [四个成品的版本命令和 Python 队列](maintenance.json)均通过。F18-017、F22-046 涉及的 5 个 Python 队列输入通过。[Rust 队列](rust-queue.json)的 5 个输入只编入已核对的源码片段，未据此外推完整运行时行为。[维护辅助脚本](local-helpers.json)的 F24-079、130 仅静态检查，F24-131 使用模拟命令。
- [A 跨内核](other-A.json)和[B 跨内核](other-B.json)另跑 Firefox、WebKit。两内核各自 operations 为 A 66/66、B 118/118，浏览器主流程各 18 项，A 另各有 6 项回执。工作台 A 两内核各通过 415/418，B 分别通过 695/698、694/698。每轮跳过两项通知复用及一项依赖 Chromium CDP 的触摸排序。另见[原版附件](attachments-A.json)、[新版附件](attachments-B.json)、[Python 跨层](other-python.json)和[新版目录及预览](catalog-tests.json)。
- B 的 WebKit 工作台第 336 项首轮失败。原脚本 `tests/workspace/project-upload.mjs:549` 在 `checking=true` 下等待 H086 超过 7 秒，尚未执行选件与提交。关联 W16-154、162、180，交前端与联调核对触发顺序。只重放该项，原时限通过 1/1，日志 SHA-256 为 `0754d886541f4cb014046b5f4ddc7c3307267cca905a88ca2afb4693a038a254`。复现时用 B 的原始 WebKit 环境在前端目录执行 `node --test --test-name-pattern='^W16-154/162/180 catalog replacement invalidates prior control, checking=true$' tests/workspace-domains.mjs`。单项重放无法证明整套顺序下的稳定性。

## 重放与复核

从 [017 清单](../../../integration/batches/017.json)和[联调入口](../../../integration/README.md)准备同批矩阵。先用 `integration/evidence.py` 核对全部四组及摘要。历史总表按原始程序和批次保留。使用全新的私有目录，不修改主线或开发分支。

1. 以联调 `d5055e4b` 的验收工具为基础，依次在隔离检出应用 [09 服务适配](../../../integration/batches/017-service.patch)、[10 固定版本与夹具](../../../integration/batches/017-regression.patch)、[上传移除](../../../integration/batches/017-removal.patch)。[WebKit 调度](../../../integration/batches/017-parallel.patch)仅用于尚未启动的 `units`。每组最多三个独立进程，原始浏览器任务仍为 `--jobs 1`，每项有独立网络、主目录、日志和回执。按原选择顺序登记。[刷新计数](../../../integration/batches/017-blank.patch)仅供 017 的 `blank` 归档。保留原 14 项，按已有 `blank_012.NAMES` 核对 22 项和失败时的 `reload_pending_errors`。48 份计数原样保留，错误输入及将两次页面错误标成成功的反例均拒收。
2. 在前端 `622b3061` 的独立副本还原 [FE13 清单差异](../../../integration/batches/017-history.patch)。仅将生成的 `fe13_lab.py` 和 `fe13_inventory.py` 放到干净检出的 `.local/frozen/`。原工具与适配副本均须通过摘要检查。历史表仅用于确定既有 FE10 标识。产品、运行测试、契约和页面资产使用固定来源。
3. 用 `joint.py` 原范围执行 43 套双端输入。以 `joint_repeat.py` 复测首败，`joint_repeat_summary.py` 核对每个输入与复测。历史任务使用 `archive_lab.py`、`archive_results.py`、`rust_archive.py` 和 `candidate_rust_archive.py audit`。工作台用 `history_lab.py` 和 `history_results.py --through units`，按三内核首轮、整组复测和独立文件复测依次核对。
4. 索引目录只放本批 `matrix.json`、`versions.json`、`joint.SUITES` 指定的 43 个原始 JSONL 和四组归档各自的 `summary.json`、`jobs.jsonl`，逐个核对原字节。以 `candidate_rust_archive.py compare --with-python` 与 `observations.py` 形成[分组对照](../../comparison/017/README.md)。08 专项、其他格式的原始回执和失败重放分别留在各自的入口。

本次仅在私有副本复现工具差异。静态检查通过，保留实际执行版本的指纹。临时夹具中 `candidate_accessibility_evidence.py`、`candidate_transitions.py`、`fe13_lab.py`、`transition_fixture.py`、`upload_switch_probe.py` 有格式差异，未记为全部格式通过。原台账保护测试 7 项、复测调度测试 3 项、刷新计数测试 1 项均通过。
