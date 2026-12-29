# 001 · Rust 历史任务失败复查

[四组计划](../../../progress/frontend-fe13-integration.md#issue-loop) · [固定版本](../../../../integration/batches/001.json) · [取证步骤](../../../../integration/README.md#rust-历史任务) · [复查工具](../../../../integration/archive_triage.py)

C 使用原版 Web，D 使用新版 Web，两组运行同一来源的 Rust 服务。这里要分清某个输入是否符合历史断言、新版是否达到产品要求。两个结论分别记录。**历史断言吻合、复跑吻合、相邻场景通过均不能关闭业务问题。**

## 输入和边界

- 先由 `rust_archive_results.py` 核对每组的原始运行、素材、服务和任务摘要。仅将该工具导出的 `summary.json` 及 `jobs.jsonl` 作为归档输入。试跑目录与正式首轮分开，`pilots` 不参与计算。
- 另读 [四组构建](../../../acceptance/001/matrix.json)、同批已核对的浏览器场景及[对照表](../README.md)。按组核对提交、运行号、资产和服务摘要、归档工具、顺序、初次状态、末次状态及复跑记录。复跑必须跟在同一任务的失败之后。要引用同一页面的 Python 对照，需同时提供完整的 A、B 归档。
- 只读前端固定提交 `05ab68e4` 中的十份 FE10 记录，按原有顺序保留每个输入和内核最近一次期望。复核 [W 归属规则](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/pair_evidence.py#L265) 和失败记录中的关联号。302 个入口、761 个输入分别对应三个内核，共 2,283 个历史任务，涉及 1,896 个不同 W。其中 470 个任务没有历史 W 标签，也须保留失败。同类现行用例索引覆盖 468 个历史任务。以上均为输入统计。

## 复算

从联调仓库根目录运行。沿用[隔离工作区](../../../../integration/README.md#还原已有批次)的变量。每轮选用两个不存在的新目录。下面的 `initial-C` 和 `initial-D` 应已由取证步骤完整生成。

```bash
pins=integration/batches/001.json
book=docs/acceptance/001
python3 -EsB integration/archive_triage.py "$pins" "$book" \
  "$space/initial-C" "$space/initial-D" "$space/triage-first" \
  --retry-dir "$space/triage-first-jobs"
```

按需选取一份非空任务清单交给[历史重放程序](../../../../integration/README.md#rust-历史任务)。清单是私有选择文件，每行只写一个完整任务名。建议先查 `divergent`，再处理共同失败，或直接采用已去重的 `retry`。同一轮不应重复执行交叠集合。

| 私有文件，G 为 C 或 D | 选择条件 |
| --- | --- |
| `all-G.txt` | 所有末次仍失败的任务，含已复跑仍失败者。与完整归档的待复核列表一致 |
| `divergent-G.txt` | 尚未复跑，另一组同名任务或本组同输入其他内核有吻合记录，或失败特征有差别 |
| `missing-G.txt` | 尚未复跑，且报告缺失、无效、无法核实或进程超时。可能与其他集合相交 |
| `sample-G.txt` | 对其余共同失败按入口和末次失败特征分组，每类按任务名排序选一条。已复跑仍有相同失败或已有差异样本的类，以及明确旧能力断言，保留在总表，跳过重复抽样 |
| `retry-G.txt` | `divergent` 和 `sample` 的并集，供首批复查。缺证据且表现一致的任务也按类抽样，未经复跑的其他输入仍未验证 |

复跑后，向 `rust_archive_results.py` 按顺序传入首轮及全部后续目录。保留旧输出。四组最终归档均已完成时，使用以下命令核对 Python 对照。各档案须对应同一批次。

```bash
python3 -EsB integration/archive_triage.py "$pins" "$book" \
  "$book/archive-C" "$book/archive-D" "$space/triage-final" \
  --retry-dir "$space/triage-final-jobs" --with-python
```

需要调试时，两个输入都应是 `--partial` 导出的私有试验，并给复查命令加上 `--partial`。部分试验禁止输出到仓库。命令退出 0 只表示复算完成。清单为空时不向重放程序传入该文件，也不省略任务选择后直接启动全量重放。

## 逐条读表

`failures.tsv` 的单位为组和完整任务名。每个首轮失败保留一行，包括后续复跑吻合者。多条记录用竖线分隔。首轮、末次、跨组和内核对照均可通过以下规则定位。

1. 历史位置在固定前端提交的 `docs/progress/` 下。历史关联 W 是该输入期望涉及的范围。历史条件列只列出含占位、拒绝、不支持等线索的历史标签，或 `pair_probe` 的两项旧状态码。
2. 本组记录、另一组记录、本组其他内核以及同页面 Python 指向对应归档的 `jobs.jsonl` **物理行号**。例如 `17/capture/timeout/login/74` 表示第 17 行、采集失败、等待超时、最近标签为 login、报告中的候选行号为 74。单个短横线表示该字段缺失。`19/吻合` 表示该行吻合归档期望。跨内核记录另有内核名称前缀。C 对应 A，D 对应 B，Python 在同一输入和内核下按后端名替换后精确查找。
3. 对照使用各自末次记录。先比较另一组同名任务，再看本组相同参数的另外两个内核。失败特征包含采集原因、错误类型、最近标签和候选行号。四条特征一致只说明这些字段相同，可能都缺少报告。
4. 相邻实测仅列本组、同内核、同名义视口的相关现行场景。定位格式为场景名、`docs/acceptance/001/` 下的文件与行号、该次结果。部分账号场景在脚本内自行切换视口。控件、等待条件和原生断言仍需逐项对照。多次运行的通过和失败都保留。
5. `summary.json` 包含各组首轮失败数、首次与末次分类、对照情况、相邻用例结果、输入及输出摘要。相邻用例有多次实测时单列混合结果，未关联不等同于失败。每组末次失败总数加复跑吻合数必须等于本组首轮失败数。

## 归因限制

- **旧能力断言**要求确认为断言失败、行号命中[公共检查函数](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/registry_fixture.mjs#L32)、历史标签与模块一致，并已逐项核对固定脚本中的旧条件。复合断言可能在其他子条件上失败。例如旧 [W09-034](https://github.com/wanguo99/codex-rc/blob/05ab68e4d84c279560b83102500e9aedc8f54a3a/scripts/frontend_acceptance/catalog_search_pair.mjs#L408) 要求占位响应，需同时看新版 `search` 场景对真实搜索和原生回执的检查。
- **候选旧分支**仅表示脚本内存在与报告行号相符的旧条件。异步等待失败时，最近标签可能仍是登录或上一条成功检查。行号也可能来自共用函数。**负例标签待核**只表示命中历史拒绝等文字线索，两类都要复查实际失败位置。
- **历史记录差异**包括更早的期望吻合或已知期望均不吻合。**执行或夹具异常**及**证据不足**需要独立恢复可验证的报告。等待超时、断言待查、执行异常继续保留为待调查项。分组差异和复跑抽样只用于排查顺序，不替代产品判定、修复提交与原输入复验。

[原版和新版 Web 的归档复核](web.md)另按同一 Python 后端和同内核对照 A/B。历史脚本的最后标签、实际报错行、不同手势、要求变化和多次复现独立保留。
