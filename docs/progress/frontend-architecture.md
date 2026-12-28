# 前端工作台架构与代码入口

[统一功能清单](../product-inventory/README.md) · [交互矩阵](frontend-matrix.md) · [分支进度](frontend.md) · [前端测试](../testing.md#前端)

主线功能定义取自清单 `96bfb982`，对应产品 `ee625a36`。[视觉与性能基线](frontend-performance.md)取自前端分支起点 `bfc1b09c`。本文说明当前源码的职责分配。按 W 号复核时，保留原条件、异常分支和设备要求，另查[双后端与专项记录](frontend-fe10.md)中的实测版本和限制。

## 从启动到会话

1. [main.ts](../../frontend/src/main.ts) 加载 [startApp.ts](../../frontend/src/startApp.ts)。启动层检查部署能力，设置输入限制，再加载应用外壳。
2. [RcApp.vue](../../frontend/src/app/RcApp.vue) 使用 [useWebSession](../../frontend/src/auth/useWebSession.ts) 管理 Web 身份，创建工作台适配器。认证后按需加载[工作台入口](../../frontend/src/app/SessionWorkspace.ts)，以身份键挂载工作台，单独注入终端端口。
3. [SessionWorkspace.vue](../../frontend/src/workspace/SessionWorkspace.vue) 组合各功能和状态，向 [WorkspaceFrame.vue](../../frontend/src/workspace/WorkspaceFrame.vue) 提供列表、聊天与面板。桌面和窄屏共用会话选择与正文读取。手机主动返回列表后，刷新留在列表。

## 状态与失效边界

| 场景 | 从哪里查 | 职责 |
| --- | --- | --- |
| 目录刷新 | [运行调度](../../frontend/src/application/runtime/useWorkspaceRuntime.ts)、[刷新流程](../../frontend/src/application/queries/workspaceRefresh.ts)、[目录协调](../../frontend/src/features/catalog/useCatalogCoordinator.ts) | 核对授权环境，按目标读取目录，处理部分失败，按仍有效的作用域裁剪状态。 |
| 选择与恢复 | [会话选择](../../frontend/src/workspace/useSessionSelection.ts)、[页面历史](../../frontend/src/shared/browser/openSessionHistory.ts) | 按设备、用户和工作区核对定位信息。用目标、连接代次和原生会话 ID 区分会话，恢复时复核账号范围及目标配置版本。 |
| 实时与正文 | [工作台订阅](../../frontend/src/application/realtime/useWorkspaceRealtime.ts)、[事件适配](../../frontend/src/adapters/events.ts)、[正文读取器](../../frontend/src/workspace/transcriptStore.ts) | 工作台事件连接按当前身份建立，正文订阅只指向一个明确选择。历史分页与实时增量分别处理。独立终端使用自己的连接。 |
| 偏好与弹窗 | [偏好及额度](../../frontend/src/application/queries/workspaceAccess.ts)、[会话查询](../../frontend/src/workspace/runtime/sessionQueries.ts) | 多目标排序提交前和返回后逐一核对目标。模型、输入历史、删除诊断和终端入口读取受各自的选择及取消信号约束。[弹窗焦点](../../frontend/src/shared/accessibility/dialogFocus.ts)仅在没有其他控件接管时回到可见、可用且仍在键盘顺序中的入口。 |
| 消息与待处理 | [命令与回执](../../frontend/src/application/commands/)、[待处理请求](../../frontend/src/application/interactions/) | 消息投递、操作核对与请求处理分别维护。进入聊天不清除待处理状态，断线不自动重放写入。复核失败后，[行提示](../../frontend/src/features/interactions/useSessionInteractions.ts)保留同目标、同代次且修订未落后的已核验请求。[待办索引](../../frontend/src/application/interactions/pendingIndex.ts)在重新取得完整结果前继续阻止响应。 |
| 退出与失权 | [运行资源](../../frontend/src/workspace/runtime/workspaceLifetime.ts)、[失效处理](../../frontend/src/workspace/runtime/workspaceInvalidation.ts) | 停止调度时释放待办读取、分页、正文与实时订阅。区分身份过期、目标失权、单会话拒绝和本地清理，按对应范围撤下私有状态。 |

## 接口与依赖

[工作台端口](../../frontend/src/ports/workspace.ts)组合目录、生命周期、正文等能力。[ApiV2Adapter](../../frontend/src/adapters/v2/workspace.ts)绑定实现。功能模块按需接收端口，页面通过适配层访问同一套 v2 契约。Python 与 Rust 的能力、前置条件和拒绝结果仍须分别验证。

下表路径相对 `frontend/src/`。旧路径仅用于查找迁移前的引用。

| 旧入口 | 当前入口 |
| --- | --- |
| `api.ts` | HTTP 传输在 `adapters/http/client.ts`，v2 请求和路径辅助函数在 `adapters/v2/requests.ts`，错误分类见 `shared/requestFailure.ts`。 |
| `adapters/apiV2.ts` | 装配在 `adapters/v2/workspace.ts`。目录、生命周期、正文、任务、命令及操作回执分别在同目录对应模块。 |
| `adapters/ports.ts`、`features/catalog/catalogSource.ts` | 工作台组合接口在 `ports/workspace.ts`，目录、生命周期和正文接口在 `ports/catalog.ts`、`ports/lifecycle.ts`、`ports/transcript.ts`。 |
| `types.ts` | 会话领域类型在 `domain/session.ts`，响应转换在 `adapters/v2/sessions.ts` 和 `adapters/v2/interactions.ts`。通过 `adapters/v2/schema.ts` 引用生成的 v2 类型。 |
| `workspace/readFailure.ts` | 读取错误提示与重试分类在 `shared/readFailure.ts`。 |

[架构检查](../../frontend/scripts/check-architecture.mjs)区分类型依赖和运行时循环，检查退役入口、跨层依赖、网络调用和生成类型引用。[例外清单](../../frontend/tests/fixtures/architecture-budget.json)为空。历史测试的路径适配由[隔离回放工具](../../scripts/frontend_acceptance/fixtures.py)在临时副本中执行。静态检查、合成浏览器、同包服务配对和真机的证据分别记录。
