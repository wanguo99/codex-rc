# FE13.14 前端独立验收

2026-12-29 开始。本文区分代码冻结、实测记录和最终结论。阶段执行中，尚无整体通过结论。沿用[前端计划](frontend-fe13.md)与[独立联调约定](frontend-fe13-integration.md)。实际后端接入使用主线 Python、独立状态、临时用户和合成目标。未对个人会话、正式部署或共享后台执行操作。未做长稳、真机或真实业务验收。

## 候选与资源

- 主线和 Python 为 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，后端 Git 树 `9d6cf600fe3771035e6b68b950d2ee3e986f7b24`。`frontend/`、`backend/`、统一清单、OpenAPI 和事件契约与主线相同。
- 首轮 `43f2790e` 的反例引出两处产品修复。第二轮冻结 `c2a0663ed9b0a75517e4cadc01eaa92529438158`，目录 A、B 每份只包含一个前端。`3cfe44a2` 追加两份浏览器测试，`b6506492` 追加汇总工具，均未改产品源码。
- 以下摘要来自各自的 `fe13-source.json`。验证压缩内容按实际构建的公开资源检查。与[构建预算和性能测试](frontend-fe13-performance.md)的历史候选分列。

| 组合 | Web 目录 | 公开文件 | Brotli / gzip 各 | 文件清单 SHA-256 | 压缩资源 SHA-256 |
| --- | --- | ---: | ---: | --- | --- |
| A | `frontend` | 105 | 58 | `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2` | `aab0223265b174bab01565b0f6a4a8ec8abec70d67dd9875e4204fe99904f6b1` |
| B | `rust-frontend` | 113 | 81 | `01ccc9552e00071425c5f1a1be8aa2ebb27f563eca86b811125cf7c3d0f95193` | `587737af378ae70ba0ab581bf5b0720c21484bec1c69f7328a14e3937052bb01` |

两版生产构建、`typecheck`、`quality:types`、`format:check`、`test:auth-inventory`、`quality:budget` 通过。A 身份调用及引用 19 处，分布在 17 个位置。B 为 18 处，分布在 16 个位置。B `quality:architecture` 11/11，检查 417 个源码文件，适配器外直接导入请求为 0，`test:build-dependencies` 6/6。工作台传输 180,225 / 190,000 字节，含控制器 191,951 / 200,000，干净目录 3,307,193 / 3,400,000，非终端且不含任务原始字节 1,445,771 / 1,449,521，最后一项余量 3,750 字节。

## 首轮问题与复验

按 [问题记录](frontend-fe13-issues.jsonl) 与 [逐号验证](frontend-fe13-results.jsonl) 留存。以下数字均指具体入口的执行次数，不能直接加总为通过的功能或交互数。

| 问题 | 条件与观察 | 处理、证据和边界 |
| --- | --- | --- |
| FE13-I032 · P0 · W15-095、096、101，W16-002、009 | 同代次恢复时控制先就绪，偏好读取仍在途。文字禁用期间的附件变更能覆盖保留的旧稿。首轮浏览器用例还出现准备时点不稳定，改用工作台版本事件再次在旧实现观察到附件按钮错误放行。 | `c4ed0b24` 使内联附件和正文受相同恢复条件保护。原文字、文件和新增文件共存，工程上传入口可用。见[恢复用例](../../rust-frontend/tests/fe13/reliability-attachments.test.mjs)和[状态测试](../../rust-frontend/tests/session-list-store.mjs)。 |
| FE13-I033 · P1 · W22-115，W24-141、144 | 设置 GET、PUT 或保存失败读回途中重连，旧回复可能提前放行另一端已静音的会话。 | `c4ed0b24` 补一次新读取，核对前维持通知抑制，同号另一目标可通知。对应三例与 I032 状态用例在旧实现共 4 例失败，238 例通过。修复后会话列表 242/242、运行时 54/54，三核合成专项每核 10/10。没有实际系统通知投递结论。 |
| FE13-I034 · P2 · W09-109、110 | 历史独立挂载缺少新版父组件提供的拖动信号。 | `c2a0663e` 仅在需要时补充挂载参数。[原触摸用例](../web-feature-inventory/tests/auto-row-drag.test.mjs)三核均通过。350 毫秒、长按前移动 6/7 像素和防误点断言不变。 |
| FE13-I035 · P2 · W08-121 | 旧清单及[历史用例](../web-feature-inventory/tests/early-catalog.test.mjs)要求超时无提示。新版按 [FE12 R52](frontend-fe12.md)显示提示。 | 保留原失败，交主线核订。[新用例](../../rust-frontend/tests/fe13/reliability-catalog.test.mjs)保留 12 秒定时器，延后已成功的页响应，核对原目录、相同游标、显式重试、唯一新行、清除提示和零业务写入。 |
| FE13-I036 · P2 · W18-715 | [历史用例](../web-feature-inventory/tests/decisions-cards.test.mjs)第 655 行要求内嵌确认触发手动关闭事件。新版主动区分手动收起和自动退场。旧断言中止的后续两种等待态不能计入该次执行。 | [独立结果断言](../../rust-frontend/tests/fe13/interaction-revision.test.mjs)分别给出直接确认、等待确认、提交中回执。未决时输入与关闭禁用，按操作号确认后整组退出。同键新修订重新可用，旧答案未沿用，仅一次提交。保留旧断言失败。 |
| FE13-I023 · 截图门禁 | 冻结 B 的 `test:baseline-ui` 三核均在 `workspace-baseline.mjs:86` 超时，未产出完整报告。 | 已有编辑器时对应 W18-584、590，查不到编辑器时 W18-587 另有回落规则。见[视口实测](frontend-fe13-coverage.md)。无修改截图预期。 |

`3cfe44a2` 两个测试文件配冻结产品资源，Chromium、Firefox、WebKit 每核各 9/9。初写内嵌夹具时错将输入框定位成多行文本，另两例过早改变待查询的操作状态。核对实际元素并等到客户端发起指定操作号读取后才释放结果，再运行全组。保留原历史事件和静默断言。

## Python 对照与证据边界

- 先运行双客户端。A、B 每组在三核的桌面和模拟窄屏各 6/6，分别 90 个观察点，7 个不同的直接 W 号。验证同一运行中的会话、两设备订阅、待交互重现和处理后同步。对应 W18-272、631、647、660、764、765、768。服务为隔离 Python，目标与请求来自合成夹具。
- 第一批历史回放每组 106 个场景。`43f2790e` 下 A 96、B 102 符合原归档。B 的三个 `catalog_denied_pair` 早期超时停在第 133 行的三次 HTTP 响应计数，尚未验证界面，另有一例成员管理未完成。`c2a0663e` 同批 A 95、B 106 符合原归档。A 的差异在账号链接、管理目录、外观及附件。首次结果不被替换。
- 冻结候选[撤权回放](../../scripts/frontend_acceptance/catalog_denied_pair.mjs)三核双视口 A、B 均 6/6。H052、H080、H070 分别先后拒绝，前三台撤下行、输入、定位及待办，第四台同号会话仍保留原稿。未写消息。早期超时缺逐请求日志，无法断定实际原因。
- Python 并发测试 `test_lock_600ms_allows_heartbeat_and_second_target_read` 在容器 A、B 分别观测 1.72 秒和 1.20 秒，超过当轮阈值 0.45 秒。A 的 `test_known_account_offline_unknown_cannot_be_reviewed` 一次缺少 `state` 字段。相同 Python 工作副本单列复测，A 两例各 5/5、B 并发用例 5/5。原因尚未确认。安装离线包后依赖审计仍需外部服务，A 的两次审计未拿到 JSON。保留原记录和原检查要求。

## 复现入口

只在前端分支进行。命令使用仓库根目录的开发环境，两个 `--lab` 路径必须是全新私有目录。准备脚本从 Git 导出安装、构建和预算检查的独立副本，原版使用冻结主线。历史矩阵按原快照核验。

```bash
candidate=c2a0663ed9b0a75517e4cadc01eaa92529438158
probe=scripts/frontend_acceptance/fe13_lab.py
mkdir -p .local
for group in A B
do
  variant=origin
  if [ "$group" = B ]; then variant=rust; fi
  lab=".local/check-$group"
  .venv/bin/python -B "$probe" --lab "$lab" prepare --commit "$candidate" --frontend "$variant"
  .venv/bin/python -B "$probe" --lab "$lab" services --suite clients --jobs 1
  .venv/bin/python -B "$probe" --lab "$lab" verify
done
PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B "$probe" --lab .local/check-B plans --case timeout --narrow
.venv/bin/python -B scripts/frontend_acceptance/fe13_replay.py --lab .local/check-B --commit "$candidate" --jobs 1 --shard 1/24
.venv/bin/python -B scripts/frontend_acceptance/fe13_mapping.py --check --candidate "$candidate" --results docs/progress/frontend-fe13-results.jsonl
```

- 每个内核分别指定 `PLAYWRIGHT_BROWSER=chromium`、`firefox`、`webkit`。工作计划场景为 `stages`、`limits`、`report`、`timeout`，另有 `menus`、`layout`，均分别运行桌面和 `--narrow`。浏览器历史使用 `browser --suite history --conditions --cases --jobs 1`，本轮按完整文件名使用 `--match` 分批。复验子集单列，首批次仍参与失败统计。
- [浏览器核验](../../scripts/frontend_acceptance/fe13_coverage.py)、[历史归档核验](../../scripts/frontend_acceptance/fe13_replay_audit.py)和[服务核验](../../scripts/frontend_acceptance/fe13_services_audit.py)按提交、来源、运行环境、断言与输出比对。[汇总脚本](../../scripts/frontend_acceptance/fe13_evidence.py)只生成观察索引，服务端反例、触发、派生证据和成功观察不互换。原始运行目录含临时环境细节，保留在私有目录。
- C、D 由独立联调会话按[联调方案](frontend-fe13-integration.md)执行。Rust 自报完成的条目不能计入本轮实测。
