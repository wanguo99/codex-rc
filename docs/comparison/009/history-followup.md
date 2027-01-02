# 009 后续 · 历史工作台与无障碍验收

从 [009 的前端](../../../integration/batches/009.json) `a0256061` 到 [固定提交 0ccced6b](https://github.com/wanguo99/codex-rc/commit/0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b)，仅改 3 个验收脚本并增加 2 个单测模块。两套 Web、服务、构建、主线定义、前端进度及服务归档驱动未改。本记录按提交固定，独立于 009 的原验收结果。新候选的批次、产物和四组实测另行绑定。

**离线结论**　[复算结果](history-followup.json)中，两个模块的 3 个测试全通过，无跳过。001、007、009 的 A 和 B 各按 Chromium、Firefox、WebKit 生成测试代码，18 份均与各自旧工具一致。009 到新提交的 6 份同源比较里，仅 B 的 3 份挂载助手新增只读预览绑定。未执行浏览器、产品、旧用例或真实请求，未重新判读私有日志。

## 工作台挂载

[生成器选择](https://github.com/wanguo99/codex-rc/blob/0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b/scripts/frontend_acceptance/fixtures.py#L321-L343)取决于 FE13 标记和生成器文件的完整摘要。3 批旧生成器均为 `be54c66c…`，只开启拖动生命周期。新生成器为 `f4b4d4fe…`，在工作台有显式适配器、模块声明预览且实例确实提供该方法时才补齐空缺。已有方法保留。未知 FE13 生成器需复核。

| 输入 | A 原版 | B 新版 |
| --- | --- | --- |
| 001 · `05ab68e4` | 无此绑定 | 无此绑定 |
| 007 · `b302558d`、009 · `a0256061` | 无此绑定 | 工作台初始化时绑定预览，旧挂载未补该方法 |
| `0ccced6b` | 挂载未变 | 工作台源码未变，历史挂载补入预览 |

[工作台初始化](https://github.com/wanguo99/codex-rc/blob/0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b/rust-frontend/src/workspace/SessionWorkspace.vue#L1277-L1292)在显示数据前就会绑定方法。只给部分接口的模拟适配器可能在到达业务断言前停止。判断具体失败原因仍需原报错位置和同条件复验。新工具读取旧挂载时保留旧条件，不能覆盖 001 或 007 的失败、跳过或未到断言。

| 历史测试文件 | 挂载参数行 | 复验要点 | 主线断言所在用例关联的 W |
| --- | ---: | --- | --- |
| `proof-early-batch.test.mjs` | 445 | 只移除目标行，删除时清退草稿、历史、刷新偏好 | W10-082、083、167～170 |
| `proof-mid-editor.test.mjs` | 171 | 删除、账号切换、登录过期与卸载后的活动及暂存草稿 | W10-170，W15-098、108、113、115、116 |
| `proof-mid-read-state.test.mjs` | 13 | 归档、删除区分单会话清理和全局缓存失效 | W10-167、169，W12-200～204 |

表中 16 个不同 W 对应 F10-012、F10-023、F16-061、F21-043、F21-045。范围取主线 `315a1e8b` 的 `checks` 落在直接挂载用例内的记录，详见 `workspaceReferences`。另外两个历史文件只读取组件源码。挂载成功也不能证明发生过请求。[只读预览](https://github.com/wanguo99/codex-rc/blob/0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b/rust-frontend/src/application/interactions/details.ts#L52-L67)关联 H091。是否读取、拒绝写入和原生次数需在既有真实配对专项独立核验，不能据绑定推断 H091 或 H092 的结果。

## 分版验收与共同脚本对照

- [新版核验](https://github.com/wanguo99/codex-rc/blob/0ccced6b9ea7f49d4e9d5ffa6eedbfce181e2d9b/scripts/frontend_acceptance/fe13_coverage_runs.py#L202-L262)按组校验两个驱动摘要、npm 命令、调查顺序与全部控件完成标记。A 有 10 个扫描场景和 8 个控件标记，B 有 13 个场景和 9 个标记。B 多出手机导航抽屉、设置、会话菜单以及 `panelSummaryFocus`。单测用合成回执逐项验证缺失、多余、错序、错误组别和异常字段。
- 另从两套真实脚本提取场景及标记名生成合成文本。旧工具统一要求 9 个标记，会拒收 A 的正确标记集合，B 缺少全部扫描行仍可被接受。新工具拒收两组缺失扫描行的输入。它要求扫描通过数为正整数、违规列表为空，仍接受非空 `incomplete` 列表。人工待查项单列。主线 49 个 W、22 个 F 引用控件文件，`controlFileReferences` 只作同文件线索，不能将原版行号直接套到新版。
- [001](../../acceptance/001/load.json) 和 [007](../../acceptance/007/load.json) 的 [load_lab.py](../../../integration/load_lab.py) 使用 **B 的同一套脚本** 对照两套页面。`publishedCommonDriver` 按各自矩阵、产物及驱动摘要核对公开结果。两批各有 6 项首次和 1 项复验。每批 A 的 Chromium 首次及复验都在 12 个扫描后报 `zoom-save-focus`，其余 5 项首次各完成 13 个扫描。完成的扫描均为 0 违规，每次仍有 49～51 个未定节点计次，不能推断全部无障碍条件满足。
- [INT-020](../../issues/README.md#页面关闭和键盘焦点) 保留。A 自带脚本没有这项 2 倍缩放后保存保焦检查，B 的该步骤只在 Chromium 运行。两个版本的选项可见性检查中 1.25 倍缩放也只在 Chromium 运行。W24-768 原要求的面板外焦点与 Esc 另核，不能把超时归为保存失败。

## 候选复验

1. 冻结实际提交及四组构建。A、B 在各自隔离投影分别用三种内核执行 `run_browser.py --fe13 --suite accessibility`，再由同版 `fe13_coverage.py` 逐组按独立清单核验并保留异常退出和未定项。共同脚本用 [负载和视口命令](../../acceptance/007/performance.md#复算)复核两版页面，保留 A Chromium 的首次及复验。两种证据分别归档。
2. 三种内核优先核对 B 的上述三个文件，A 作对照。完整验收按[历史断言流程](../../../integration/README.md#001-浏览器历史断言)核对 215 个文件、20 个首轮分组和失败分组的原样复验与拆分。若已安排全量，直接核对所列文件和异常位置。单独排查才在另一私有投影使用下列选择参数。正式汇总前需核对 [history_results.py](../../../integration/history_results.py) 和 [observations.py](../../../integration/observations.py) 的批次与矩阵绑定。
3. A、B 模拟组件观测与四组服务归档分开。无需因这 5 个脚本单独重跑旧版服务归档。最终四组同批的服务和浏览器证据按[联调计划](../../progress/frontend-fe13-integration.md#four-pairs)独立采集，不能移用 A、B 观测填 C、D。

```text
--fe13 --suite history --conditions --cases --jobs 1 --match proof-early-batch.test.mjs,proof-mid-editor.test.mjs,proof-mid-read-state.test.mjs
```

## 离线复算

用非特权 Linux、Git、bwrap、Python 3.13.5 和 Node v22.23.5，在联调仓库根运行。只提取固定 Git 文件，核对文件对象后只读挂载，断开网络。脚本从联调 `ec2e8abb` 读取三批清单及 001、007 公开对照。若前端再更新，另核新提交与本次的差异。

```bash
set -eu
umask 077
space=$(mktemp -d)
TMPDIR="$space" python3 -EsB -W error integration/history_delta.py "$space/history-followup.json"
cmp "$space/history-followup.json" docs/comparison/009/history-followup.json
```

[入口](../../../integration/history_delta.py)及[隔离检查](../../../integration/history_delta_probe.py)只重建 `adapt`、条件和用例追加。临时 FE13 标记仅用于选择生成器。分别核对助手、其余测试、工具、Web 测试与追加位置的摘要，再去掉新增片段核对助手一致性。没有装入构建产物、依赖或真实观察器，摘要不能替代完整运行清单。
