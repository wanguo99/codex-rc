# Codex RC 主题管理与移动浏览器配色适配方案

- 日期：2026-12-07
- 状态：**THEME-0 网页基线和 THEME-1 主题内核已验收。iPhone Safari 原生工具栏待真机复现及验收。**
- 当前基线：7002 Central 静态前端 `cddf202edbcf`、后端 `a2d0c27eb954`，见[线上部署交接](usr-local-deployment-handoff.md)。
- 目标：统一深色、浅色、跟随系统的解析、首次渲染、页面配色与浏览器取色提示，避免反复修复单一颜色造成反向回归。保留现有界面配色、侧栏选择器、登录隔离、手机输入体验和运行中的 Codex 会话。
- 关联：[工作台设计](ui-workspace-design.md) · [前端重构与实施](frontend-unification-progress.md) · [开发与交接](enterprise-refactor-work-plan.md) · [发布验收](release-checklist.md)。

## 1. 问题与现状审计

用户在 iPhone Safari 中观察到：浅色工作台时，地址栏、状态栏和底部工具栏区域曾显示深色；修正后又出现深色工作台而工具栏为浅色；增加首屏深色背景和视口边缘固定取色元素后，浅色工作台的原生工具栏再次显示深色。网页主体与浏览器原生界面应分别诊断，不能仅依据工具栏颜色判断应用主题是否生效。

| 层次 | 当前实现与源码 | 问题或待验证点 |
| --- | --- | --- |
| 用户偏好 | [appearance.ts](../frontend/src/appearance.ts)、[appearanceStore.ts](../frontend/src/workspace/appearanceStore.ts) 按已验证账号/工作区保存 `dark`、`light`、`system` | 偏好解析本身已经通过自动化回归，但加载晚于 HTML 初次渲染 |
| 主题入口 | [ToolRail.vue](../frontend/src/ToolRail.vue)、[SettingsDialog.vue](../frontend/src/SettingsDialog.vue) | 应继续共用同一主题状态，不增加独立的手机端偏好 |
| HTML 首屏 | [index.html](../frontend/index.html)、[browser-chrome.css](../frontend/src/browser-chrome.css) 默认深色背景及元数据 | 用户选择浅色时，初始背景与目标主题不同，浏览器可能在工作台完成加载前采样 |
| 启动与卸载 | [startApp.ts](../frontend/src/startApp.ts) 强制应用深色；工作台挂载后恢复偏好，卸载时重置为深色 | 登录恢复、组件重挂载等阶段可能发生不必要的颜色跳变 |
| 文档主题 | `applyDocumentTheme` 修改 `data-theme`、`theme-color`、`color-scheme`；[theme.css](../frontend/src/theme.css) 提供 CSS 令牌 | 已加载工作台的 DOM/CSS 与元数据一致性已测试；原生浏览器是否实时响应仍不能由 DOM 结果推出 |
| 视口边缘 | 6px 固定取色条、全屏固定工作台、移动端内部滚动 | 多个固定区域及覆盖层可能竞争取色；额外色条是否被 Safari 采用尚未真机确认 |
| 移动布局 | [SessionWorkspace.vue](../frontend/src/workspace/SessionWorkspace.vue)、[WorkspaceFrame.vue](../frontend/src/workspace/WorkspaceFrame.vue) 使用 `visualViewport`、动态工作台高度及安全区域 | 需要保障键盘、缩放、滚动、横竖屏时真实边缘一致，不能因配色修复破坏输入体验 |
| 独立 Web App | [manifest.webmanifest](../frontend/public/manifest.webmanifest) 固定深色启动色 | 安装后的启动屏及状态栏行为不同于普通 Safari 标签页，需独立验收 |

历史修复 `1be2c6ed1ff5` 已同步文档主题色与背景；`cddf202edbcf` 已让首屏在启动脚本之前绘制深色底色，并增加移动视口取色区域。两次均通过网页 DOM/CSS 自动化检查及线上匿名入口验证，但用户仍报告原生工具栏颜色不匹配。应把这些记录视为网页侧实现证据，而不是 iPhone 原生工具栏通过证明。

### 1.1 原因假设与验证边界

当前刷新路径为：HTML 深色默认值 → 浏览器初始绘制和可能的取色 → Vue 异步初始化 → 登录身份恢复 → 加载该账号的外观偏好 → 解析实际主题 → 更新页面及元数据。

优先验证两个互相关联的假设：

1. **初始取色过早。** 浅色账号刷新时，浏览器有机会先采样深色启动壳。若后续原生工具栏没有重新取色，网页已正确切换也会保留深色工具栏。
2. **动态取色存在浏览器边界。** 新版 Safari 通过视口边缘背景及固定/粘性元素决定颜色延伸。整个固定工作台、遮罩、抽屉和额外色条均可能影响取色，动态主题变化不保证原生界面实时更新。

这些是假设，尚未通过 iPhone Web Inspector 或可重复真机对照定位具体触发条件。也应排除旧静态资源、系统与网页主题反向、Safari 自身设置及不同版本行为差异；不将所有问题直接归因于浏览器缓存。

## 2. 浏览器兼容性与设计边界

WebKit 已公开说明 Safari 15 支持 HTML `theme-color` 与 Manifest 的主题色；Safari 26 的颜色延伸会考虑靠近视口边缘的固定/粘性元素。另有 Safari 26.2 单页导航后状态栏背景异常的公开报告，其中动态修改主题元数据不能解决该复现。该报告不能直接证明 Codex RC 是同一缺陷。

| 环境 | 适配策略 | 限制 |
| --- | --- | --- |
| Chromium / Edge 等支持主题色的浏览器 | 使用解析后的 `theme-color`，统一页面背景和 `color-scheme` | 浏览器桌面/移动形态及用户设置决定是否显示主题色 |
| 旧版 Safari | 元数据提示配合页面真实背景 | 不依赖单一元数据覆盖所有系统区域 |
| 新版 Safari（包括 Liquid Glass 取色机制） | 首次渲染正确背景、真实且不透明的视口边缘、正确安全区，保留元数据兼容 | Native UI 的颜色、透明度、对比度及重取色时机由 Safari/iOS 决定 |
| iOS 主屏幕 Web App / PWA | Manifest 作为安装/启动默认配置，运行时同步网页主题和安全区域 | Manifest 不是每标签页动态配色接口；不能保证原生状态栏与启动屏动态变化 |
| 跟随系统 | 使用 `matchMedia('(prefers-color-scheme: dark)')` 在初始化和系统变化时解析 | 手动深/浅模式必须优先于系统主题 |

不通过 UA 版本字符串作为唯一控制条件，不伪造设备状态栏，不使用定时强制重绘、循环修改元数据或自动刷新来强制 Safari 取色。网页能够正确提供主题及背景，不具备读取或强制指定每一处 Safari 原生界面实际像素颜色的通用 API。无法保证的能力应在真实设备验收中明确说明。

## 3. 目标架构

保留三档偏好与现有色值，建立唯一主题解析与应用入口。偏好、实际主题和浏览器原生显示是不同概念。

```mermaid
flowchart TD
    Preference["用户偏好：dark / light / system"] --> Resolver["主题管理：解析实际 light / dark"]
    OS["系统 prefers-color-scheme"] --> Resolver
    Hint["当前标签页纯外观启动提示"] --> Bootstrap["首次渲染前初始化"]
    Bootstrap --> Document["统一文档主题应用"]
    Resolver --> Document
    Document --> Tokens["统一 CSS 主题令牌"]
    Document --> Meta["theme-color / color-scheme"]
    Tokens --> Canvas["HTML / Body / 应用背景"]
    Tokens --> UI["侧栏 / 顶栏 / 底栏 / 安全区域"]
    Canvas --> Browser["浏览器原生配色：尽力适配"]
    Meta --> Browser
    UI --> Browser
```

### 3.1 统一主题来源及生命周期

- 使用独立的主题管理职责（可从 `appearance.ts` 中拆分），对 `ThemePreference`、`ResolvedTheme`、主题解析、文档应用和系统主题监听建立明确类型与入口。
- 将浅/深色的文档背景、边缘背景、原生配色提示、文字色及各组件语义令牌建立统一契约。保持现有显式配色（浏览器浅色 `#f5fbff`，深色 `#030a11`），避免多个模块硬编码互相矛盾的默认值。顶部与底部实际可使用与主题一致的语义背景，不要求所有业务组件同色。
- 系统模式监听系统变化，显式模式不被系统变化覆盖。主题变化时一次性应用根属性、CSS 主题状态、`theme-color`、`color-scheme`，保持同一渲染周期内一致；不刷新页面、不重建会话组件、不新增网络请求。
- 对同一身份的组件重挂载或短时网络恢复，保留已解析主题，避免卸载时无条件恢复深色。真正登出、账号切换或身份失效后，根据登录壳主题策略清除旧外观提示。

### 3.2 首次渲染前初始化

在 HTML `head` 中、异步工作台加载前执行小型本地启动脚本；初始样式可直接渲染深/浅色，不能依赖 Vue 挂载后再补背景。启动脚本和运行时共用主题策略与令牌契约，遵守现有 CSP，不引入第三方脚本。

建议利用[现有标签页上下文](../frontend/src/tabSessions.ts)保存纯外观提示（主题偏好及对应当前历史条目的关联），而不是增加跨账号全局主题缓存：

| 场景 | 首次渲染与后续行为 |
| --- | --- |
| 同一已建立工作台的刷新 | 启动前以当前历史条目的合法外观提示解析主题；身份确认后以实际账号偏好校正 |
| 普通新标签页、复制工作台地址到新标签页 | 不继承其他标签页的登录或外观提示；保留现有默认深色公开登录页策略 |
| 登录、新账号、退出或身份失效 | 登录后仅加载已确认账号偏好；退出及身份失效时清除本条目的旧提示并恢复公开壳主题 |
| 跟随系统 | 缓存 `system` 偏好而不只缓存上一次解析结果，刷新时根据当前系统主题重新解析 |
| 无存储权限、无提示、无效字段或旧版本 | 安全回退公开默认主题；不影响登录、工作台或重试入口 |

外观提示必须只包含受限主题枚举及必要的本页关联，不包含用户标识、会话内容、权限、Cookie、SSH 凭据或令牌，不用于认证、请求作用域及访问授权。不增加认证查询或改变当前新标签页必须独立登录的规则。保持公共 HTML 与 Service Worker 可缓存资源无任何账号数据。

### 3.3 手机视口、安全区域及真实边缘

- 优先将真实的工作台顶栏、底部会话视图导航和聊天输入/状态栏设计成与主题协调的实体背景区域，而非继续叠加独立覆盖色条。[WorkspaceListHeader.vue](../frontend/src/workspace/WorkspaceListHeader.vue)、[WorkspaceSessionTabs.vue](../frontend/src/workspace/WorkspaceSessionTabs.vue)、[WorkspaceChatHeader.vue](../frontend/src/workspace/WorkspaceChatHeader.vue) 为重点审计组件。
- 对稳定参与取色的边缘区域使用不透明主题背景，避免颜色过渡中间值、滤镜、透明遮罩或底层反差色成为主要取色来源。确认真实边缘方案后移除不必要的 6px 取色条；只有真机对照证明有必要时保留最小的非交互兼容区域。
- 保留 `viewport-fit=cover`，统一 `env(safe-area-inset-*)`、动态视口单位与 `visualViewport` 的职责。安全区只由实际容器消费一次，避免同时增大多个容器的底部留白；不得禁止正常用户缩放。
- 验证列表/聊天切换、滚动、地址栏展开/收起、弹窗、横竖屏和键盘显示/隐藏。保持当前防输入框遮挡及页面偏移控制，不重构无关聊天组件；弹窗不得改变主要布局或导致主题状态跳变。

## 4. 分阶段开发计划

阶段编号 THEME-0 至 THEME-4；本文件编制完成不代表任一实现阶段已完成。

| 阶段 | 主要工作与交付物 | 通过条件 |
| --- | --- | --- |
| THEME-0 基线与复现 | 核对现网版本；制作独立合成主题对照（初始配色、元数据、真实边缘、固定色条分别启用）；记录设备、iOS/Safari 版本和系统/网页主题 | 可区分首次加载与运行时切换问题；真机未到位时注明复现缺口，不宣称根因已证实 |
| THEME-1 统一主题内核 | 拆分主题解析与文档应用，复用设置及侧栏入口，整理 CSS 令牌及生命周期 | 三档模式、系统变化、同一身份重挂载、登录/退出一致；不改变界面既有配色和身份策略 |
| THEME-2 首屏预加载 | 引入轻量独立启动逻辑，持久化当前历史条目的外观提示，覆盖无 JS/存储异常/弱网；核对公共缓存与 CSP | 同一标签页浅/深主题刷新时，第一帧即为预期背景；新标签页独立登录，其他账号无继承；构建首屏预算通过 |
| THEME-3 移动端边缘布局 | 真实顶栏/底栏和安全区适配，减少额外色条和背景竞争；保留现有输入框定位 | 各主题下主要布局尺寸、滚动、键盘防遮挡、无障碍及浮层交互回归通过 |
| THEME-4 集成及真机验收 | 三引擎回归、实际 iPhone Safari 与 PWA 对照；整理兼容矩阵、上线与回退证据 | 网页侧全部通过且原生工具栏双向切换完成实际验证；未验证或受浏览器限制的场景单独记录，不冒充完成 |

每阶段按实际修改运行相关测试、严格类型检查、格式检查和独立构建；通过后提交推送。需要更新 7002 静态服务时沿用独立构建、原子发布、旧指纹保留与回退检查点，不重启 RC/FRPC 或共享 Codex 后台。保持固定 M7 长稳任务及 CI 暂缓要求，不把此次主题专项改变其运行证据。

### 4.1 THEME-0 基线记录

- 7002 的回环、LAN、FRP 均通过可信 HTTPS 就绪检查，三入口 HTML 与当前源码构建逐字节一致。项目原有主题回归在 Chromium、Firefox、WebKit 均通过，公开壳在关闭 JavaScript 时绘制深色背景。
- [取色对照页](../frontend/tests/fixtures/browser-theme-sampling.html)作为单文件夹具独立打开或通过测试站点托管。可分别选择首屏与目标主题是否相反、是否提供 `theme-color`、使用页面背景、真实顶栏和底栏或 6px 固定色条。打开对照后先观察首屏，再通过底栏按钮应用目标主题和往返切换。三个引擎在 390px 视口各验证 12 种组合及双向切换。
- 当前缺少有问题的 iPhone/iOS/Safari 版本和原生界面记录。真机验收时同时记下系统主题、网页主题和原生界面状态，分别记录首屏、稳定态和动态切换。

### 4.2 THEME-1 主题内核

- [文档主题](../frontend/src/documentTheme.ts)统一解析三档偏好，使用首屏样式定义的浏览器背景和文字令牌，同步根属性与元数据。快捷切换和设置继续写入同一作用域的外观偏好。
- 同一身份恢复期间保持主题，明确退出、身份失效及强制改密时恢复默认深色。身份协调器、API 和会话协议保持原有流程。
- Chromium、Firefox、WebKit 通过主题及标签页回归，包含系统主题双向变化、手动模式优先、同身份恢复期间保留浅色和替换身份后恢复默认。18 项领域、严格类型、构建与体积预算、格式及身份调用清单通过。

## 5. 验收矩阵

### 5.1 自动化验收

复用 [主题测试](../frontend/tests/theme.mjs)、[工作台独立域测试](../frontend/tests/workspace-domains.mjs)、[标签页登录隔离](../frontend/tests/tab-sessions.mjs)、[无障碍测试](../frontend/tests/workspace-accessibility.mjs) 及[完整工作台测试](../frontend/tests/workspace-read.mjs)。

| 测试项目 | 核对内容 |
| --- | --- |
| 首屏 | 延迟工作台模块、延迟身份恢复、无 JS 默认壳；在健康同标签页恢复中检查应用代码加载前的 HTML/Body 背景、实际主题属性和元数据 |
| 主题 | 深→浅、浅→深、跟随系统的双向系统变化、手动模式不受系统变化影响、连续快速切换 |
| 生命周期 | 登录、退出、身份失效、同身份重挂载、弱网重连、刷新与前进/后退恢复 |
| 多标签页 | 普通新标签页进入登录页；复制的工作台 URL 不继承登录；账号 A 深色与账号 B 浅色相互独立 |
| 移动布局 | 320/390px 及平板/桌面视口，列表与聊天，边缘背景、固定元素几何、安全区域、菜单及审批浮层、输入框焦点与可见性 |
| 性能与安全 | 不增加 API、认证请求、WSS 或会话写入；切换不清除草稿；启动资源预算、CSP、静态缓存、现有授权和匿名 HTTP/WSS 边界保持 |

本地建议命令：`npm --prefix frontend run build`、`quality:types`、`quality:budget`、`format:check`、`test:theme`、`test:workspace:domains`、`test:tabs`、`test:accessibility`、`test:workspace`、`test:auth-inventory`。浏览器测试分别设置 `PLAYWRIGHT_BROWSER=chromium/firefox/webkit` 实际运行并记录结果。

### 5.2 iPhone Safari 原生界面真机验收（不可由 Linux WebKit 替代）

至少在用户反馈问题的 iPhone 与 Safari 版本上测试；条件允许时覆盖另一 Safari 版本及 Safari on macOS、iOS 主屏幕 Web App。记录系统主题、应用偏好、解析主题、普通标签页/独立 Web App、是否允许网站着色（如有此设置）、当前构建及结果。通过对照页面和照片/截图检查真实原生区域，不使用模拟浏览器外壳截图冒充实测。

| 场景 | 检查目标 |
| --- | --- |
| 系统浅色 + 工作台深色；系统深色 + 工作台浅色 | 独立验证手动主题与系统相反时，网页与浏览器取色结果 |
| 深色 → 浅色 → 深色（不刷新） | 顶部状态/地址栏和底部工具栏不能残留上一主题颜色；若浏览器不动态响应，记录具体限制 |
| 深/浅各自刷新和冷启动 | 首次绘制与稳定态一致，无反向闪色；验证是否只有重新导航才更新原生取色 |
| 跟随系统、切换标签页、退回前台 | 页面正确更新，原生工具栏重新取色行为单独记录 |
| 列表/聊天、页面滚动、地址栏展开收起、横竖屏 | 网页边缘与内容布局无断层或覆盖 |
| 键盘弹出/关闭、未发送草稿、交互浮层 | 输入区可见、焦点正确、草稿与会话保留，避免主题操作中断正在运行的任务 |

原生界面无法精确控制的场景接受经过确认的系统配色或浏览器默认表现及可读性，但不能把明显的主题反向显示标记为已解决。若仍有差异，先用最小对照判断是否属于特定浏览器版本，再决定是否提供明确的兼容设置或使用 PWA；不得将强制刷新作为日常主题切换的默认行为。

## 6. 参考资料

- [WebKit：Safari 15 新功能及 theme-color](https://webkit.org/blog/11989/new-webkit-features-in-safari-15/)：主题元数据及媒体条件。
- [WebKit Bug 301756：Safari 浏览器顶部颜色来源](https://bugs.webkit.org/show_bug.cgi?id=301756)：WebKit 工程师说明固定/粘性元素的背景延伸行为。
- [WebKit Bug 305546：Safari 26.2 单页导航状态栏背景回归](https://bugs.webkit.org/show_bug.cgi?id=305546)：说明原生取色存在单页导航相关的已报告异常。
- [WebKit Bug 319479：固定/粘性边缘的 backdrop-filter 与取色报告](https://bugs.webkit.org/show_bug.cgi?id=319479)：作为真实边缘透明/模糊背景的待验证风险，不视为所有版本已确认的行为。
- [Apple Safari Release Notes](https://developer.apple.com/documentation/safari-release-notes)：核对具体设备版本及新版本变更。
