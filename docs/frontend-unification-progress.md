# 前端统一重构实施记录

实施依据为 [v1.2 方案](frontend-unification-plan.md)。各阶段记录实际测试与上线状态。永久删除验收使用合成夹具。

## U0：基线与夹具

基线提交为 `d3a83c9`，当前双模式前端仍由 `App.vue` 与 `CentralApp.vue` 分别挂载。隔离构建的静态产物存放在忽略目录 `.local/unification/u0/frontend/dist`，可用于前端回退。线上 Local 6201、Central 6202 的 HTTPS 部署发现均返回正确模式。

### 动作和数据来源审计

补充方案第 5.2 节的矩阵。v1、v2 相对路径均以对应 API 版本为前缀，Central 目标及会话接口以 `/targets/{target_id}` 为前缀。

| 动作 | Local | Central | 验收与限制 |
| --- | --- | --- | --- |
| 登录、密码修改、退出 | auth/session、login、password、logout，另有受限的 token/ssh/pair | auth/session、login、password、logout、confirm | 首次改密码、设备与用户身份切换、撤权，敏感动作确认只在对应模式启用 |
| 会话目录、扫描 | state、threads?kind=catalog、threads/scan | targets、threads、目标 threads/scan | 合并历史和活动状态，按查询与环境分页；仅读取不恢复 |
| 会话详情、分页、执行记录 | threads/{id}、transcript、turns、items、turns/{turn}/activity | 目标 threads/{id}/control、details、transcript、items、turns/{turn}/activity | 默认 30 条文字、执行记录按需读、按目标与 epoch 校验 |
| 搜索历史与时间戳 | history-search、message-time | history-search、目标聊天记录 | 查询游标独立，真实消息时间与排序时间分开 |
| 创建、恢复、重命名、归档 | workspaces、threads、resume、PATCH threads/{id}、archive/unarchive | directories、threads、resume、rename、archive/unarchive | Local manage；Central 已授权目标，显式选择目录 |
| 发送、停止、队列、图片 | messages、interrupt、queue、queue/reorder、queue/start | 对应目标会话接口 | Local message；Central 原范围操作 ID 与连接代次；未知结果按原操作核对 |
| 审批、问答 | interactions、responses | interactions、responses | Local approve，异步回答另需 message；Central 原目标及请求键 |
| 模型、Fast、权限与用量 | models、settings、permission-profiles、account/limits、account/usage | 相应目标接口、limits、account/usage | Local model 控制写入，按目标缓存，未知值保留未知 |
| 标签、置顶、排序与批量 | preferences、逐项生命周期操作 | 目标 preferences、batch | CAS、单目标限制；模拟删除 |
| 派生会话、目标说明、高级操作 | children、goal、fork、compact | details；按实际接口能力显示 | 高级操作以原有能力门控为准 |
| 操作核对 | operations/{operation_id} | operations、operation-history、review | 原始操作归属和 ID；未知状态不重放 |
| 通知、可信设备 | push、devices、pairings | push、devices | 保留设备、账号、目标授权 |
| SSH 环境与平台用户 | 隐藏 | targets、enroll-ssh、enrollment-policy、environment-requests、approved-bindings、connect/disconnect、credentials、admin/users | 目标授权和已核验 SSH 信任；平台管理员只管理平台账号 |
| 常用提示词 | 当前页面内存 | 当前页面内存 | U3–U4 新增账号级持久化 |

### 夹具与基准

- `frontend/tests/interaction.mjs` 已覆盖 west/east 相同 threadId、目标偏好、列表、聊天、审批及写入归属；保留原断言。新增查询外/分页外待办以及旧版 Local 的覆盖属于 U1–U2 待验项。
- Local 的 `state` 和状态事件提供活动待处理摘要。Central 当前 `pendingRows` 来自搜索/分页目录，WS 只给出目标版本，因此 U2 需要独立的、按权限读取的待处理索引。已有目录接口无法保证完整待办范围。
- 隔离生产构建成功。主要工作台 JS 671238 字节（gzip 232796），CSS 102972 字节（gzip 20011）；构建报告提示现有主包超过 chunk 大小建议。
- 合成 Chromium 全量浏览器回归通过；Local 桌面与手机截图、Central 双目标目录桌面与手机截图保存在 `.local/unification/u0-screens`。Central 合成目录单次测量从导航到列表可见约 565ms，期间 10 个 API 请求，后续以同样夹具复测。
- Ruff 检查通过，Python 综合测试 201 项通过（41.493 秒）。
- U0 为基线审计，无产品行为变更。原线上构建继续提供服务。后续各阶段在隔离构建通过后发布静态资源；涉及后端更新时只重启 RC 服务并检查部署状态。

## 本轮追加需求

交互横幅及展开浮窗移到输入框正上方，随输入区、桌面/手机视口变化定位；未打开聊天时在可见区域底部展示。保持非模态布局、输入焦点和原有人工确认语义。作为独立 UI 修改先行验证，再继续 U1。

### 输入框上方交互横幅

共用 `InteractionPanel.vue` 使用实际输入区的客户端矩形及视觉视口定位，展开向上延伸。320px 手机、1280px 桌面及缩小键盘视口的合成回归通过。新增断言检查输入区与浮窗相隔 8px、水平范围位于输入区内，保留原有输入焦点、自动关闭和人工审批断言。生产构建及 Chromium 全量套件通过。合成手机截图见忽略目录 `.local/unification/dock-screens/fixture-mobile-dock.png`。

## U1：身份与数据契约

公共 `frontend/src/domain/` 已建立会话 DTO、环境引用、连接代次、身份实例、能力可用性和操作状态契约。原有 Local wire 转换保持兼容，Central 草稿/附件、已呈现请求和偏好缓存继续使用原字串格式的公共复合键。Central 工作台组件按已验证 Web 用户、工作区、设备和身份代次挂载。后端 API 保持兼容。

- 新增 4 项领域测试，覆盖同 ID 跨目标及换代、身份实例键、隐藏和禁用能力、未知操作阻塞判断。
- TypeScript 类型检查、隔离生产构建、4 项领域测试、Chromium 全量模拟浏览器回归均通过。CI 已接入领域测试。
- U2 继续实现双模式读取适配器、独立待办索引和共用工作台的独立验证入口。

### 运行计时提示精简

两种模式共用 WorkingIndicator，已移除“Esc 停止”文字和对应展示属性，保留运行计时、停止按钮与原有键盘行为。Chromium 双模式完整回归通过，新增计时旁无 Esc 提示的断言。合并 U1 后再次构建通过。Firefox 的弹窗调整回归已通过；WebKit 在缩小视口后立即读取位置时遇到一帧布局更新时序差异，测试调整为等待定位达到原有遮挡约束，合并构建的 WebKit 回归继续验证。
