# FE12 功能补齐与统一构建验收

2026-12-29。起点 `0811b40d`，前端代码 `a739f687`，主线及清单 `9b68fa97`，最新 Rust 检出线索 `bc1da31e`。仅前端分支，使用隔离合成数据。沿用新版交互。取消长稳，不发布。

| 阶段 | 输出与验收 |
| --- | --- |
| FE12.1 | 复核静态与部分项，输出可重建的待查清单，优先修复实证功能缺口 |
| FE12.2 | 复现附件、待办、窗口及目录异常，核对最终界面、回执和写入次数 |
| FE12.3 | 拆分工作台独立职责，运行权限、卸载和分层检查 |
| FE12.4 | 固定 Rust 版本，逐项核对 14 个旧差距，分开记录局部与完整结果 |
| FE12.5 | 用固定工作量检查大目录、资源和体积，原预算不变 |
| FE12.6 | 统一产物执行工程、三核桌面与触屏和四组服务回归，记录失败、未测及合并判断 |

## FE12.1 证据复查与目录修复

[筛查工具](../../scripts/frontend_acceptance/fe12_triage.py)从固定 Git 对象提取 FE11 数据，检查当前产品清单、逐号判定、直接服务证据和后继。不根据静态映射授予新结论。根目录执行 `.venv/bin/python -B scripts/frontend_acceptance/fe12_triage.py --jsonl` 输出 2,808 行，或使用 `--id W09-251` 查单号。2,677 个部分项按下一步工作分为服务证据对照 1,997、共用断言拆分 558、其他浏览器补测 104、另有专项或冲突 18。另有 117 项静态、14 项 Rust 差距。该分组用于筛查，不能将证据不足当成功能缺失。

### R51 P1 切换排序没有撤销原手势

W09-251、122 至 125，F09-065。鼠标按住会话行，在越过拖动阈值前或出现浮层后用键盘切换排序，原行保留。旧版仅清空候选，移动时仍出现拖影、内联排序与占位，两个条件各测得 5 个残留节点，Chromium 0/2。[重排状态](../../frontend/src/features/catalog/sessionReorderStore.ts)现在用单个惰性取消信号同步撤销同一列表内的等待、动画及预览，保留各行卸载和提示词的独立清理。[回归](../../frontend/tests/workspace/drag-lifetime.mjs)在松开前检查零残留，松开后核对新排序不变、零移动写入。三核各 2/2。连同拖动步长和行选择，Chromium 26 项通过，Firefox、WebKit 各 25 项通过和 1 项原有跳过。

### R52 P1 目录续页回环与超时反馈

W08-058、059、064、069、070。A → B → A 回环若正好出现在要求的最后一页，旧刷新逻辑会先发布错误页，手动续页也只比较相邻游标。另一个反例中，读取达到 12 秒时错误被当成主动取消，页面没有提示。[合并逻辑](../../frontend/src/domain/environment.ts)随当前目录快照记住已消费游标，刷新和手动继续共用发布前检查，末页释放。[分页状态](../../frontend/src/features/catalog/sessionPaginationStore.ts)区分截止时间和主动取消，保持已读页，等待用户重试。这只覆盖 H080 相同公开游标，无法识别后端对相同原生位置生成的不同值。

- [目录测试](../../frontend/tests/session-list-store.mjs)在原实现 230 通过、2 失败，修复后 232/232。覆盖主动取消无提示、失败不写入、显式重试、深度与既有行。第一次仅按标题过滤时 Vite 提前结束，改用完整套件取反例。
- 两项修复合并后，三核各跑 drag-lifetime、catalog-paging、catalog-availability、catalog-search，均 24/24。领域、类型、格式、架构、身份预算、生产构建和全量体积预算通过。命令在隔离锁文件安装副本执行，浏览器取生产 dist。

## FE12.2 上传隔离与联验可靠性

### R53 P0 文件选择结果进入另一个会话

W16-007、165。会话 A 打开文件选择器，切到 B 并打开同类选择器，随后向旧节点投递合成的 A 文件。旧产物的普通草稿收到错误文件，工程入口向 B 提交了 A 的文件，且真正的 B 选择不再生效。[选择器](../../frontend/src/features/composer/useAttachments.ts)失效时更换两个输入节点，接收事件时同时核对当前节点。保留目录、权限和代次复核。没有向实际工程上传文件。

[新增回归](../../frontend/tests/workspace/project-upload.mjs)分别核对草稿内容、工程请求和当前选择仍可用。原实现 Chromium 两例失败。修改后 project-upload、interaction-delivery 三核各 37/37。run_browser.py 重放 uploads-attachments、uploads-project、proof-mid-attachment-scope 各 25/25。原 fe11_mobile_preferences.mjs 三核各完成四组检查，未重现 Firefox 选择超时，不能由此断言旧超时根因。领域、架构、身份、格式、严格类型、生产构建和原预算通过。

### R54 P2 双设备与父窗口的验收时序

- W18-471。B 端确认后 A 端可能先收到请求列表再更新卡片。实际观察两者相差约 39ms。[探针](../../scripts/frontend_acceptance/async_question_label.mjs)在原定位器时限内等可见首卡的精确标题，仍检查列表、写次数和卡片。B 组 Chromium 两视口各完成 33 检查。
- W19-628。WebKit 下父目录一次性路由注销与操作记录请求重叠可导致同一请求被二次放行。用两个回环 GET 复现。[目录拦截](../../scripts/frontend_acceptance/plan_parent_catalog.mjs)只处理首个匹配请求，核对设备、目标、代次、原始行和交付，再放行后续读取。失败只报告步骤。B 组原产物 WebKit 桌面连续三次完成各 4 浏览器和 1 原生检查。[专项](../../scripts/frontend_acceptance/test_fe12_pair_waits.mjs)三核各 3/3，覆盖过期标题、交错请求及错误。保留 FE11 旧脚本指纹，旧证据在对应提交复核。
- W10-157、165、166。C 组 Firefox 桌面在 Rust `bc1da31e` 重跑 catalog-recovery-default 完成 8 检查，包括双项未知、刷新和未重发。未稳定复现旧超时，不以单次成功作根因判断。

## FE12.3 操作记录入口与回执

R55 P2，W21-008、045 至 049。工作台原来分三处决定进入历史的目标。命令入口直接使用 selected，其余先检查管理权，管理核对还有等待期间原窗口被替换的风险。[入口协调](../../frontend/src/features/operations/operationPanel.ts)统一使用已核验选择和实时可管理目标。核对返回后重查原入口对象、待办和授权，卸载后拒绝继续打开。新建只传目标，管理只传原目标与会话。网络、服务回执、受限记录归属仍由 operationHistory 负责，面板保留目标切换与取消读取。

[状态测试](../../frontend/tests/session-list-store.mjs)新增 5 例，含同编号跨目标、替换、已解决、撤权和卸载，总计 237/237。operation-history、operation-receipts、session-menu 三核各 32/32。领域、格式、身份预算、架构、严格类型、构建和体积预算通过。工作台仍是大型装配组件，本次仅拆分可以独立测试的入口职责。
