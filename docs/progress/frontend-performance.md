# FE0 前端视觉与性能基线

[前端进度](frontend.md) · [交互矩阵](frontend-matrix.md) · [视觉夹具](../../rust-frontend/tests/workspace-baseline.mjs) · [构建预算](../../rust-frontend/scripts/check-build-budget.mjs)

2026-12-28，Linux x86_64，Node 22.23.5，Playwright 1.65.0。产品源码取自前端分支 `bfc1b09c`，使用本阶段测试工具。重新构建的 `dist` 与同一版独立构建逐文件一致，入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。下列数据来自回环地址、合成身份和模拟 HTTP/WSS。未接入真实账号、手机或生产服务，不能替代 Python、Rust 配对和逐项 W 验收。

## 截图与资源

Chromium 158.0.8127.18、WebKit 27.2、Firefox 159.0 各采集 20 个状态。60 张 PNG 均核对文件摘要，页面根节点横向溢出均为 0。每次运行在独立私有目录 `.local/frontend-baseline-*/` 保存截图和 `report.json`。报告以 `complete: true` 标识完整批次，包含浏览器版本、视口、触摸能力、截图摘要、DOM 统计、静态资源、按 H 号脱敏的 HTTP 请求顺序及 Chromium 堆样本。不同浏览器的字体、动态时间与动画会影响截图摘要。回归时应按同一浏览器和视口对比。

| 场景 | 桌面 1280×800 元素数 | 触控 390×844 元素数 |
|---|---:|---:|
| 登录 | 53 | 53 |
| 三条会话的列表 | 224 | 186 |
| 聊天，另一会话有审批 | 388 | 341 |
| 关闭审批预览后的深色聊天 | 368 | 322 |

另测桌面 1920×1080、761/760×840，手机 320×680、375×812、430×932、844×390、844×300，平板 768×1024 和 1024×768。短横屏另采集收起审批卡片后的正文。交互响应和任务写入计数均为 0。三个内核的共享登录、登出和启动布局测试通过。该测试按 HTML 入口和身份返回后的实际脚本请求拦截加载，支持仅复制静态产物的夹具。

## 构建统计与缺口

构建时额外生成本地 `frontend/.vite/budget-graph.json`，发布目录内容保持不变。计算各入口的静态导入和 CSS 依赖，同一阶段的重复文件按路径去重，工作台扣除登录已加载的文件。压缩体积取现有 gzip 文件大小，未压缩的文件按原大小计，启动和登录含 HTML。以下为预算口径的字节数。

| 加载范围 | 原分组 | 全部同步依赖 | 上限 |
|---|---:|---:|---:|
| 启动 | 5,123 | 5,761 | 10,000 |
| 登录 | 47,899 | 87,589 | 90,000 |
| 工作台主体 | 187,916 | **191,890** | 190,000 |
| 工作台含控制器 | 199,253 | **203,227** | 200,000 |

工作台同步增量还包括连接诊断 661 B、消息搜索 389 B、行拖动 1,472 B、模态组件 739 B 和终端恢复 713 B。三种浏览器的资源记录均确认登录前未加载这五项。合成用户从登录到列表共新增 17 个 JS/CSS 文件，按上述规则计 226,522 B，包含管理面板等额外加载的 23,295 B。

原预算检查通过，干净构建 3,321,716 B。新增的全依赖检查在此基线失败，主体超 1,890 B，含控制器超 3,227 B。FE0 保留原有上限，额外锁定已发现的间接依赖总量 3,974 B。迁移时还需通过 `--full`。依赖图的三个独立用例已覆盖分块改名、共用样式、循环导入去重、登录提前加载工作台及文件缺失或未登记。

## 固定性能及无障碍夹具

- Chromium 五个网络场景各 3 次，启动身份请求均为 1，总请求最大 22。普通发送、打开审批、提交审批和普通读取的总请求峰值分别为 8、5、9、12，额外身份查询均为 0。视觉夹具包含独立登录、强制改密、主题修改等步骤，请求计数与此表分开。
- 桌面和触控各 100 次发送，气泡首绘 P95 分别为 20.2 ms、16.4 ms，回显 P95 为 87.1 ms、72.3 ms。两者阅读漂移均为 0.4 px，未出现气泡丢失、重复、替换、空白或健康发送后重读目录与历史。
- 两端各进行 3 轮、每轮 20 次会话切换，工作台同时最多 1 条 WSS，定时器净增长均为 0。每轮回收后的桌面堆大小为 7,607,844、7,791,324、8,066,196 B，触控为 7,753,656、8,032,276、8,262,464 B。三轮 DOM 节点及监听器数量稳定，堆值仍上升，未据短测判定长期内存稳定。
- Chromium 横屏、旋转、平板、键盘高度和发送操作通过。10 个 axe 场景无违规，另有需人工判断的对比度等项目。真实软键盘、系统边缘手势、读屏与长稳仍需专项验证。

## 复跑

从仓库根目录执行。依赖图与静态产物应取自同一轮干净构建。严格预算在上述产品基线预期报错，单独执行并保留退出码。

```bash
npm --prefix frontend run build
node --test frontend/tests/build-dependencies.mjs
npm --prefix frontend run quality:budget
for engine in chromium webkit firefox; do
  PLAYWRIGHT_BROWSER="$engine" node frontend/tests/tab-sessions.mjs
  PLAYWRIGHT_BROWSER="$engine" node frontend/tests/workspace-baseline.mjs
done
npm --prefix frontend run quality:performance
RC_TIMELINE_HEAP=1 npm --prefix frontend run test:timeline
npm --prefix frontend run test:landscape
npm --prefix frontend run test:accessibility
npm --prefix frontend run quality:budget -- --full
```
