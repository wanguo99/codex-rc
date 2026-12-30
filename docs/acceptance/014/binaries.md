# 013 和 014 的 D 组单文件对照

[013 构建](../013/increment.json) · [014 构建](increment.json) · [四份静态记录](binaries.json) · [复核程序](../../../integration/increment_build_compare.py)

**保留跨批摘要差异，按各批实际产物验收。** 013、014 的页面资源相同，Rust 服务源码也相同，但两个版本的前端提交号不同，构建时会编入服务。同批两次独立装配的 D 单文件逐字节一致。所查 [Devtool 说明](../../tools/devtool.md)与[构建约定](../../build-framework.md#开发输入与验收依据)要求按本轮输入、来源、任务回执和产物核验，未见要求不同前端提交必须生成相同程序。仅凭本次差异不能判定构建框架故障，本项不单独立缺陷。

## 证据范围

固定联调 `da235a10` 已发布的 013 和 014 增量矩阵，另对照各自独立工程目录的首次构建。核对四轮输入、已完成的集成任务回执、快照、产物及清单。工程其他测试可能仍未完成或失败，以下仅说明单文件身份，不判断套件状态。时间为构建运行号的 UTC 前缀，完整运行号和摘要见 [binaries.json](binaries.json)。

| 批次与来源 | 前端 | 运行号前缀 | 整体输入快照 | Web 缓存 | 程序 SHA-256 | 包身份文件 SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| 013 矩阵 | `2a380d0d` | `20261230T044622Z` | `cc7cb0a7f657` | 命中 | `a750b9ea2bd6` | `cfd5eb982698` |
| 013 工程 | `2a380d0d` | `20261230T044927Z` | `867b29d63148` | 未命中 | `a750b9ea2bd6` | `cfd5eb982698` |
| 014 矩阵 | `c7f0c646` | `20261230T051701Z` | `45c3da2cdfa2` | 命中 | `b9910e88bf2a` | `7129c190ee89` |
| 014 工程 | `c7f0c646` | `20261230T051448Z` | `8c308fc807b4` | 未命中 | `b9910e88bf2a` | `7129c190ee89` |

- 013 两份输入各 4,508 文件，014 各 4,565 文件。同批逐文件核对摘要和执行位后仅 `versions.json` 变化，其中仅 `batch`、`preparedAt` 不同。每份冻结目录均通过完整快照复核。缓存标志只对应 Web，未据此判定 Rust 依赖缓存状态。
- 跨批按文件并集有 73 个路径新增、删除或改变，包括 `docs` 下 48 个、`integration` 下 21 个、`versions.json` 和 `rust-frontend/tests/fe13` 下三个验收文件。与前端分支单独的 21 文件差量口径不同。Rust 输入固定 `cae2643a`，来源树和实际摘要均相同。构建工具、配置、所选镜像、锁文件及契约未见变化。
- 四轮 Web 均为 281 文件，内容摘要前缀 `f1866f7019f7`，`assets-manifest.json` 文件摘要前缀 `bf7b8cfc5e`。已按[框架检查](../../../tests/build/verify_matrix.py#L31-L61)核对内嵌资源清单。同批前后端构建回执中的运行号、快照和 Web 缓存标志可不同。
- 013、014 的 `package-info.json` 仅 `webCommit` 不同。`component-inventory.json` 和 `notice-review.json` 各仅 `webCommit`、`packageSha256` 不同。相关组件内容和文本记录没有变化，未新增许可或发布结论。

## 差异能解释到哪一步

[构建脚本](../../../scripts/build/rust.py#L38-L47)把所选前端提交作为 `CODEX_RC_WEB_COMMIT` 交给 Rust。[固定后端源码](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/web/assets.rs#L41-L76)在编译期读取该值并写入服务的包身份。框架会[检查包身份和资源](../../../scripts/build/rust.py#L63-L96)，已有[候选检查](../../../scripts/build/rust_candidate_inventory.py#L303-L307)也按前端提交核对只读数据节。

两份矩阵程序各 30,873,592 字节，29 个含文件数据的命名 ELF 节中仅以下三节不同。按原位置逐字节比较全文件，差异总数 839，与分节合计一致。

| 节 | 不同字节 | 可确认的范围 |
| --- | ---: | --- |
| `.rodata` | 114 | 两个已知 40 字符前端提交号在各自只读数据中均出现 3 次，三个起始位置逐一一致，每处 38 字节不同，正好占满本节差异。 |
| `.text` | 705 | 仅确认代码节字节有差异。未做反汇编、逆向或行为等价推断。 |
| `.note.gnu.build-id` | 20 | 构建标识节发生变化，未追溯各字节生成过程。 |

已确认版本标识改变及其在只读数据中的具体影响。其余 725 个字节保留未归因。没有把所有变化归因给提交号，也未由此证明跨批程序具有相同行为。四份原件均只读，未执行程序、构建、更新或替换文件。

## 如何复核

仓库内可直接核对固定版本、公开矩阵、来源、同批记录间关系、分节计数及由各自提交号重建的包身份摘要。未持有原件时不能重算 ELF 字节差异。

```bash
python3 -EsB integration/increment_build_compare.py --check docs/acceptance/014/binaries.json
python3 -EsB -m unittest discover -s integration -p 'test_increment_build_compare*.py'
```

持有四个完整原构建目录时按下列顺序复算。`M013`、`M014` 为矩阵根，`E013`、`E014` 为首次独立工程根。入口会重新核对源码、构建档案、Web、包清单和单文件分节，再逐字节比较生成的 JSON。另存到新文件可指定 `--write`。

```bash
GIT_OPTIONAL_LOCKS=0 python3 -EsB integration/increment_build_compare.py \
  --roots "$M013" "$E013" "$M014" "$E014"
```

如需对照后续公开的两份首次工程回执，传入 `--engineering "$R013" "$R014"`。按工程批号、矩阵批号、快照、运行号、镜像和产物检查。不得传入不同运行号的后续重试。
