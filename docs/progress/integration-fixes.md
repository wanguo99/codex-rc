# 联调 08 缺陷整改交接

主线以 `315a1e8b` 为起点。问题范围取自 [08 评审](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.md) 和 [逐项分派](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/review.tsv)。新版页面按 [FE13 交付](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/docs/progress/frontend-fe13-delivery.md) 的 `85902868` 核对，Rust 按 [后端基线](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/operations/project.rs) `cae2643a` 核对。本文交接主线增量，各分支保留自己的实现、进度和验收记录。下列主线验证不代表联调关闭或上线。

## INT-055 工程上传目录绑定

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-055.md) · 主线 `909da767` · [公共契约与旧客户端策略](../architecture-overview.md#project-upload) · [实际验证](../product-inventory/reports/verification.md#int-055)

- Python 与原版页面已按同一 H086 快照绑定选件目录。H101 每件必带 `X-RC-Project-Directory-Version`。缺头、重复或格式错误返回 `422 PROJECT_DIRECTORY_VERSION_REQUIRED`，失配返回 `409 PROJECT_DIRECTORY_CHANGED`。只有文件名、字节数、原版本均匹配的 201 才能计为成功。旧页面需升级后重选。服务缺少版本时禁用工程上传。
- Rust 后端在 `rust/src/catalog/control.rs`、`rust/src/operations/project.rs` 和路由层对齐 [OpenAPI](../api-v2.json)。保留已有授权及路径保护，检查选择时绑定的条件，建临时文件前和发布前再核对原生目录。仅在接收 H101 时采集目录仍有错写窗口。补测 Linux、Windows 路径与撤权、同名、断流。
- 新版前端从主线契约再生类型，在 `rust-frontend/src/adapters/v2/commands.ts` 与上传客户端保留原版本、带头、验回执。保留逐件核对，禁止用新版本自动重试。直传、粘贴、超限转存和手机返回列表后的确认共用同一规则。
- 联调在隔离目录复用 [015 复验方法](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/acceptance/015/upload-replay.md)。分别延迟最后一份 H086 和已发送的 H101，在同一授权目标、会话和连接内切换目录。旧请求必须被明确拒绝。逐件记录状态、错误码和两处目录的文件名、字节及临时文件。成功首件留在原处，失败件两处均无成品，后续件不发。稳定目录和明确重选要能成功。取消、同名、跨目标同号会话、可观察的切回均不得错写。
- Python 30 项和原版 Chromium 6 项专项通过，含回环真 SSH/SFTP 与模拟原生会话。页面测试为模拟 API。跨分支适配、端到端在途时序及真实 Windows 仍待复验，超时按未判定保留。

## INT-054 页面已知目录变化

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-054.md) · 主线 `a8653eed` · [验收证据](../product-inventory/reports/verification.md#int-054)

- 原版页面显示工程目录，列表和控制信息一致才接受选件。每件发送前独立读取 H086，核对原目录和版本。已观察到的变化会使旧选择失效，旧响应和切回不能重新放行。确认被禁用时可取消，保留文字和有效附件。接口沿用 INT-055。
- 新版前端保留 `11dbc81f` 的可见变更保护，叠加版本核对。Rust 后端须先实现 INT-055。联调复验原版及新版，分别延迟旧控制回包、在超限弹窗等待时换目录、写前取消、首件后换目录。已知变化时 H101 新增次数为零，保留取消焦点、草稿和成功件。区分上传前核对与常规刷新，记录两处落盘和稳定目录、人工重选的正例。
- Chromium 上传专项 12 项通过，新增 6 项在三种浏览器均通过。WebKit 的请求拦截器不提供部分文件体，改由回环 HTTP 服务收件后核对。与 INT-055 合计 10 个原版 Chromium 端到端场景通过，使用临时 HTTPS、真实回环 SFTP 和模拟原生会话。历史联调超时和跨分支候选仍待原输入复验。
- 原版构建体积单独对照。由 `315a1e8b` 到 `664b9546` 再到 `48c1d35c`，JS/CSS 合计为 1,903,742、1,904,264、1,905,633 字节，工作台连同控制器 gzip 为 200,322、200,470、200,824 字节。目录绑定及确认合计新增 1,891 和 502 字节。按已有分项方式在相关原始体积合计中各计一次 2,100 字节，在工作台含控制器传输合计中增加 500 字节。单块、工作台自身、登录壳、任务面板和净资源目录上限不变。新版页面按自己的工具链单独核对。

## INT-006 常用提示词保存时继续编辑

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-006.md) · 主线 `098a0445` · [验收证据](../product-inventory/reports/verification.md#int-006)

- 原版普通输入和仅管理入口共用修复。成功只确认原提交。仅原编辑器仍打开、没有再编辑且不在合成时才清空收起、报成功和恢复焦点。改后改回、输入法合成、新文字及取消重开不受迟到回执干扰，下一条仍需明确添加。
- H042、H043 不变。Rust 保持同一账号的版本冲突与有序列表回读。新版页面保留 `1f1b7e2a` 的等效保护。联调用同一合成账号的两个设备提交相同文字，分别延迟 PUT 成功和 409 后的 GET，后续编辑须保留在各自输入框，不能自动重试、发消息或把后续内容报为已保存。回读不同列表要提示冲突，未再编辑要正常收起。
- 修复前两条失败路径均复现。主线 Chromium 12 项、Firefox 和 WebKit 各 9 项通过，另有 Python 账号作用域测试。真实 HTTPS 回执双设备验证覆盖三核桌面和模拟触摸共 6 组。WebKit 在服务生成响应后暂缓交付，绕开浏览器拦截超时。各组只有首件进库，两端的后续编辑、焦点及聊天草稿都保留。其他组合及真机仍待联调。

## INT-048 重新接入后的目标草稿

[问题](https://github.com/wanguo99/codex-rc/blob/17acf9f234c9a2191ea2b77f01a53ca8e215f31a/docs/issues/INT-048.md) · 主线 `c2b71612` · [验收证据](../product-inventory/reports/verification.md#int-048)

- 原版页面只在同一会话退出 Plan、核对控制的短暂期间识别原有的未接入目录行。保留此时的目标编辑，读写仍按实时接入和权限判定。再次明确断开、切换会话时清理旧稿。INT-044 的管理权取舍单独处理。
- H045、H067、H086、H088、H107 不变。Rust 保证控制与详情返回一致的接入、模式和目标修订。新版页面保持重接后的草稿保护。联调在设置回执交付前插入对端新目标，分别延迟目录及先同步目录。730 毫秒后 H088 目标回复应为 3 条，有冲突提示和新输入，禁用提交。手动刷新后第 4 条显示对端目标，展开可读本次冲突稿，无断开前输入。
- 主线三内核新增回归各 3 项均通过，含真实断开状态的对照。Chromium 含相邻场景共 11 项。Python 工作流 13 项通过。复用 [原始复验脚本](https://github.com/wanguo99/codex-rc/blob/85902868ee20bcd7247733ec3ba23f9c41fdf8f4/scripts/frontend_acceptance/goal_return_guard_pair.py) 的 early、synced，在 Python 和原版页面上三内核桌面及模拟触摸 12 场通过。每场合成原生端 2 次接入、5 次读目标、1 次切回默认模式、0 次写目标、0 次启动。其余组合待联调核对。
