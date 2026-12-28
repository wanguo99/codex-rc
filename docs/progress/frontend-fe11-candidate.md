# FE11.7 候选构建和三内核回归

## 复验条件

前端分支以 `bef2b7d7913379ee7d0a400e61ab2a435845f763` 作为第一轮，清单为 `da458a80`。私有目录使用同一锁文件独立安装，Node 22.23.5，Python 3.13.5。在构建后的实际静态资源上运行 Chromium、Firefox、WebKit。执行器固定源码、构建、测试和输出摘要。工作台接口由浏览器夹具提供，设备为桌面和模拟移动端。服务配对、真实设备和真实 Codex 业务证据另计。

## 首轮完整结果

首轮 HTML 的 SHA-256 为 `0d3e3216a38b20883abd63ac15095147a7a186cd62b4629f8c2a4b0140d7686a`。下表按题名计数。失败保留其首个停止位置，停止后的断言不能由这个运行证明。跳过不进通过数。

| 套件 | 内核 | 通过 | 失败 | 跳过 | 共计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 历史 | Chromium | 1,449 | 7 | 0 | 1,456 |
| 历史 | Firefox | 1,449 | 7 | 0 | 1,456 |
| 历史 | WebKit | 1,444 | 11 | 1 | 1,456 |
| 工作台 | Chromium | 679 | 3 | 0 | 682 |
| 工作台 | Firefox | 675 | 4 | 3 | 682 |
| 工作台 | WebKit | 677 | 2 | 3 | 682 |
| 合计 | 全部 | 6,373 | 34 | 7 | 6,414 |

### 34 个失败的处理

1. 三内核各 4 个 W19 历史题停止于 Shift+方向键旧位移、Plan 模式仍查找生成计划、浮窗无障碍说明未包含调整尺寸、讨论轮活动时的旧提示。分别见 `paths-mid-remark.test.mjs:287`、`planning-mode.test.mjs:231`、`planning-panels.test.mjs:43`、`refresh-plan-switch.test.mjs:134`。4 题合计关联 62 个 W，不能按题名连带给出结论。仅 W19-491、495、499、503 仍与主线新定义存在文字冲突，按[主线差异](frontend-fe11.md#需由主线处理的清单冲突)保留。
2. 三内核各 2 个快速面板历史题在 `proof-early-organization.test.mjs:201` 进入旧的无高亮断言。W08-130、132 明确要求唯一当前会话及持续高亮。保留旧失败，用 `fe11_catalog_highlight.mjs` 独立查底色、左侧标识、菜单、当前会话状态和目标。
3. 三内核各 1 个 W20-029 窄屏失败和 WebKit 1 个 W18-942 标题点击失败，见 [R19 和 R20](frontend-fe11-repairs.md#fe117-首轮回归后补修)。
4. WebKit 的 `delivery-scope.test.mjs:45,61` 共 2 项。第二项完成清理浏览器数据的原断言后，在补充身份条件中超时。串行三次各 5/6，失败位置分别为 H073、等待重试确认关闭、H045 后等待标题。夹具修改 HTTP 状态后仍发送原连接集合，普通目录事件的调度间隔至少 6 秒，原等待仅 5 秒。保留时间限制和失败结果。单独用 `rejected_binding.mjs` 验证账户、配置、权限、清除及断线，用 R21 和 R22 排除后一次请求掩盖问题。
5. WebKit 手机设置 `system-appearance.test.mjs:40` 进入 W24-031 通知时停止 1 次，W24-032 尚未到达。Firefox 的 W18-565 至 567 等待首张加载卡 1 次超时，原题独立三次，主动移焦和不移焦共 6/6。隔离复测未稳定重现两处超时，不能据此认定首轮已通过。
6. MR06 两种宽度在三内核各失败，共 6 次。W07-266、267 菜单就绪前取初值，在 Chromium、Firefox 各失败 1 次。见[恢复与隔离断言](frontend-fe11-repairs.md#失败用例与补测的关系)。

### 7 个跳过的处理

Firefox、WebKit 各 2 个通知窗口复用场景及各 1 个依赖 Chromium CDP 的触摸场景。WebKit 另有 1 个原生无样式文本框不支持手动调高的场景。保留父运行及其跳过原因。在相同浏览器下按文件再跑，`fe11_supported.py` 核对完整有序题名、数量和跳过原因，再独立执行可运行部分。工作台各 23/23、历史 17/17。未把跳过的能力改成已验证。

## 候选冻结前的检查

- [整改表](frontend-fe11-repairs.md#fe117-首轮回归后补修)记录了补修 R19 至 R23。控制层对照中，以相同 13 个场景比较普通模式澄清结束，首轮各 9/13，第一次调整后各 11/13，等待读取完成后各 13/13。进一步补足确认前的活跃轮、失败、超时、卸载和模式变化，三内核各 22/22。
- 无缓存生产构建 HTML 的 SHA-256 为 `63faad561c2ce70899d0c8d450067936e7067f82c5f32c1511c6612f670ac4f7`。完整预算通过。`composerStatusRaw` 7,993/8,000 字节、`transcriptStore` 8,690/8,700 字节、`nonTerminalWithoutTasksRaw` 1,449,450/1,449,521 字节，留量很小，保留全部原限制。
- 类型与未使用符号检查、格式、架构、依赖锁定、身份预算、领域、目录、交互、身份协调、资源、HTTP、恢复、运行时及性能限制共 16 个 npm 入口通过。架构扫描 412 文件，适配器外直接导入请求数 0。身份预算 16 个位置 18 个引用。矩阵 33 项与 FE11 专项 45 项通过。完整前端验收工具单测 132 项通过，包含上述工具单测。工具校验了可执行断言位置和结果边界，无法据此自动判定对应功能。
- 本页复验入口末尾的专项组合在三个内核各 112/112，无跳过。每个内核在锁定构建上用 Python 与合成原生端各执行新轮和活跃轮一次。6 次均实际到达业务结果。与组件时钟夹具分开。

### 复验入口

在隔离的相应提交副本中构建。脚本使用该目录下的 `frontend/dist`，结果记入私有 `.local`。完整套件中预期不符或跳过的题名须保留，三个内核分别查看退出码及 TAP 汇总。额外场景单独执行。

```bash
export PYTHONPATH=backend:tests:scripts
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix frontend run quality:budget -- --full
for job in quality:types format:check quality:architecture test:matrix test:build-dependencies test:domain test:session-list test:interactions test:auth-coordinator test:auth-inventory test:assets test:fixture-assets test:http test:recovery test:runtime test:performance-limits; do
  npm --prefix frontend run "$job"
done
.venv/bin/python -B -m unittest discover -s scripts/frontend_acceptance
for engine in chromium firefox webkit; do
  export PLAYWRIGHT_BROWSER="$engine"
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 2
  .venv/bin/python -B scripts/frontend_acceptance/run_browser.py --suite workspace --conditions --jobs 2
  node --test --test-concurrency=3 scripts/frontend_acceptance/{fe11_dock_anchor,fe11_catalog_highlight,rejected_binding,plan_contracts}.mjs scripts/frontend_acceptance/{fe11_retry_preflight,plan_hints,plan_readback}.mjs scripts/frontend_acceptance/plan_idle.mjs frontend/tests/workspace/{delivery-boundaries,operation-receipts,drag-steps,session-preferences}.mjs
done
```
