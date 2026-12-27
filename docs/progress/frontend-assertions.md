# FE0.5 断言迁移与 FE0.9 基线复验

[分支进度](frontend.md) · [验收矩阵](frontend-matrix.md) · [逐项断言](frontend-baseline.jsonl) · [44 条增量](frontend-delta.jsonl) · [七项人工复核](frontend-review.md) · [配对专项](frontend-dual-client.md)

2026-12-28（北京时间）在 Linux x86_64 使用 Node 22.23.5、Playwright 1.65.0、Chromium 158.0.8127.18、Python 3.13.5。源码及静态产物取自 `bfc1b09c` 的独立构建，入口 HTML 的 SHA-256 为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79`。仅用临时回环服务、合成数据和浏览器模拟输入。

## 当前证据

| 核对入口 | 结果 | 限制 |
|---|---:|---|
| 主线既有断言 | 6,978 条 W 命中 | 一个断言可能只证明定义中的一个结果。旧 Plan 控件的六处替代断言另标 `replacement` |
| 原先只有条件的交互 | 130 条 W 均有新增断言 | [结果检查](../../scripts/frontend_acceptance/condition-probes.mjs)在操作后比较实际状态，按调用行和当前 W 分开记录 |
| 本轮增量 | 42 条 W 命中浏览器断言 | 另 2 条是旧客户端省略字段的请求，见 W24-788 和 W24-794 的 [Python 专项](frontend-dual-client.md) |
| 仅指向历史目录 | 4,762 条 W 均命中 | 与以上各行重合 |
| 首批高优先级 | 248 条命中 JS 断言，2 条有 Python 回读 | 取并集为 250 条。Rust 缺口及原有缺陷仍保留 |

7,152 条中 7,150 条有本轮 JS 结果断言，2 条单列 Python 证据。上述数字只代表迁移起点。新实现、真实设备、完整权限组合及服务端副作用仍需分阶段独立核验。W18-299 和 W20-212 在组件夹具中验证，W24-357 和 W24-392 使用隔离 Service Worker 环境，W23-069 使用合成终端就绪帧。W07-044 检查 160 ms 配置和复位，没有测量实际耗时。

### 运行范围

历史测试先在未调整选择器的副本上跑了 1,455 项，其中 1,397 通过、58 失败。两次中间复测分别失败 10 项和 4 项，包含控件定位、等待竞争、计划动作与滚动位置不匹配。独立完整复跑 215 文件 **1,455/1,455 通过**，用时 434.057 秒。另在 37 文件专项通过 264 项，覆盖 125 条原条件交互。34 个工作台测试文件共 397 项全部通过，另跑完整工作台浏览器流程。两批分别补充其余 4 条和 1 条结果。重叠用例不累加为一次运行。

领域 57、目录及草稿 69、身份协调 8、静态资源 8、商业操作 58、增量 12 项通过。另通过身份固定夹具、时间线、完整历史窗口、横屏、无障碍、回环 HTTPS 登录和 Python 回执 6 项。回执的私有副本首次缺少 `fixture_tls.py`，修正复制清单后整批重跑。增量独立专项在 Chromium、Firefox、WebKit 各 12/12 通过。三内核人工复核见[复核表](frontend-review.md)。上述结果不包括真实手机、SSH 终端或长稳。

随后在同一源码和构建下，另带结果检查完整复跑 215 个文件，1,456/1,456 通过，用时 698.513 秒。新增一项为 W23-069 合成终端目录回退。该次独立复测未替换原有批次或累加到原有总数。

### 定位方法

- [主线位置对照](../product-inventory/evidence/runtime/anchors.jsonl)的 `actual` 是原运行副本，`source` 是固定源码。历史目录使用 [baseline.json](../product-inventory/baseline.json) 的 `frontendAccepted` 即 `c8322a9f`，前端自有测试采用本批运行基础 `30ef79d1`。25 个断言引用的两端行号存在差异。
- [隔离入口](../../scripts/frontend_acceptance/run_browser.py)复制待测源码、构建和测试。原历史目录与主线表不变。[控件调整](../../scripts/frontend_acceptance/fixtures.py)保留原行号，显式选择旧菜单手势、补全计划排序和插槽，用键盘验证长计划非零阅读位置恢复。新增结果检查只插入[已登记的语句](../../scripts/frontend_acceptance/condition_assertions.py)后。
- [断言核对](../../scripts/frontend_acceptance/hits.py)限制在退出码为零且各摘要一致的批次。相同行内容按原位置、唯一行或前后唯一连续块核对。V1622、V1628 核对当前按钮标题。V2916 至 V2919 分别核对无控制、未知模式、未核实及只读状态，旧复选框语义不继承。点击、驱动和等待不会自行产生通过记录。
- [分支快照](frontend-baseline.jsonl)首行是实现和构建摘要，随后是各套件的独立记录。每条 W 的 `checks` 依次索引原断言或新增检查、运行批次、文件与实测行号。用 `id` 关联[进度](frontend.jsonl)和矩阵的 F、触发、权限、异常、范围及实现。运行原文和临时凭据不入库。

## 复验方法

在有完整 Git 历史和锁定依赖的仓库根目录执行。首次安装按仓库测试指南准备浏览器和 Python 依赖。每次命令首行给出私有目录。可用 `--frontend` 指向单独准备的固定版本，默认使用当前构建。勿混合不同版本、失败批次或未结束的目录。

```bash
npm --prefix frontend run build
npm --prefix frontend run test:matrix
python3 -B scripts/frontend_acceptance/run_browser.py --conditions --jobs 3
python3 -B scripts/frontend_acceptance/run_browser.py --suite workspace --conditions --jobs 3
python3 -B scripts/frontend_acceptance/run_browser.py --suite browser --conditions
for suite in domain session-list auth-coordinator assets auth-baseline timeline history-window landscape operations accessibility delta login receipts
do
  python3 -B scripts/frontend_acceptance/run_browser.py --suite "$suite" || break
done
npm --prefix frontend run test:review
```

将同一源码和产物的成功目录作为下列命令的位置参数传入。导出前先提交本轮实现，确认源码对应指定版本。定向运行可在历史测试和工作台入口使用 `--owner FE1`、`--priority` 或 `--match`。定向重跑不能替代完整套件。

```bash
python3 -B scripts/frontend_acceptance/hits.py --priority --jsonl "$@"
python3 -B scripts/frontend_acceptance/archive.py --commit HEAD "$@" > .local/frontend-assertions.jsonl
```
