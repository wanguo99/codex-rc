# 功能条目维护约定

以固定的 main 和 Rust 提交为证据。每个领域在 `domains/Fxx.psv`，UTF-8，每个独立验收行为一行，14 列用半角竖线分隔，不含表头、空行或说明行。标题与描述用中文，不写个人路径、凭据和测试数据。分支点、平台、实际未验证项和失败语义需可辨识。编号从 001 开始，新增只追加，后续不重排。

```text
编号|功能名|触发与实际流程|条件与适用范围|前端|Python|接口协议|数据依赖|失败与保护|Rust状态|Rust位置|Rust结论及差距|测试|验收条件
```

- 编号如 `F12-001`。Rust 状态严格选 `已实现`、`部分实现`、`占位实现`、`未实现`、`前端直接复用`、`不适用`、`待核实`。纯浏览器功能才可直接复用。未实现与不适用给出核查依据。
- 前端、Python、Rust 位置列默认分别相对 `frontend/src/`、`backend/codex_rc/`、`rust/src/`。需要引用其他文件时用前缀 `^` 表示从仓库根目录开始。测试列始终相对仓库根目录，包括 `tests/`、`frontend/tests/`、`scripts/` 或 `rust/src/`。
- 每个位置形如 `workspace/chatFullscreen.ts:25` 或 `server/web.py:389`。必须指向实现或对应测试的准确行，工具从该行定位上下文。多位置用半角分号分隔。无对应实现或无直接测试统一填 `-`。对照优先定位同一行为的前端入口、Python 处理、Rust 处理或明确占位及直接测试。不要用仅同域的测试冒充验证。
- 接口协议列多个项目用半角分号分隔。HTTP 用主线 OpenAPI 的完整方法和路径如 `GET /api/v2/targets/{target_id}`，WS 用 `WS /api/v2/events` 或 `WS /api/v2/terminal` 并另列消息名，原生操作用 `RPC thread/list` 等。纯本地、脚本、内部流程写具体机制。每列都必须有内容。
- 同一操作的成功、部分支持、不可用、条件门槛和替代路径根据独立验收需要拆分。不要从按钮或成功响应推断 Rust 行为。模拟、实机、源码推断分开；本清单记录测试定义位置，运行证据另外绑定。

## 数据与产物

行为说明、Rust 状态、测试位置和验收条件只在 `domains/Fxx.psv` 维护。按功能判断和按代码行核销是两个方向，反查时可以增加关联位置，不能偷偷改变实现结论。以下文件提供支撑证据。

| 文件 | 需要维护的内容 |
| --- | --- |
| [baseline.json](baseline.json) 和 [domains.json](domains.json) | 两个完整 Git 提交号、主线受控文件和 HTTP 基数、功能域名称 |
| [scope.psv](scope.psv) | 每个路径一行，列为路径、类别、主审领域和说明。主审领域不限制跨域引用 |
| [bindings/](bindings/) | 每行用 `仓库相对路径\|首行-末行\|编号,编号` 记录闭区间，交叉区间合并编号。包含测试定义的区间也会参与证据反查 |
| [exclusions.psv](exclusions.psv) 和 [helpers.psv](helpers.psv) | 逐段说明历史结构、技术排除和测试专用路径。单列没有独立行为断言的共用测试辅助用途 |
| [channels.psv](channels.psv)、[protocol.psv](protocol.psv)、[migrations.psv](migrations.psv) | 通道与方向、原生方法或标记、按版本审核的数据结构。显式说明生成的触发器和外部 SQL 定义 |
| [findings.psv](findings.psv)、[pending.psv](pending.psv)、[priorities.psv](priorities.psv) | 交叉核查分歧、运行环境或证据缺口、建议迁移依赖。待核实场景可关联多项，不改写实现状态 |
| [evidence-scope.psv](evidence-scope.psv) | 每行按测试声明首行（脚本为引用行）、编号组、范围、理由登记。“间接关联”降低该功能对此用例的证据等级，“局部覆盖”保留执行结果并限定断言范围，两者均保留原始用例结果 |
| [runs.psv](runs.psv)、[results.json](results.json) | 本轮环境与执行摘要、测试定义摘要、跳过位置、参数化运行次数和去敏统计。只在取得新验证结果后更新 |
| [本轮主线增量底稿](updates/d2af81d9/)和[增量说明](updates/d2af81d9.md) | 按提交、变更路径和稳定编号复核两版差异，逐项说明功能变化、Rust 影响及限制 |

其他表格、压缩明细、统计 JSON、网页和本目录的 README、覆盖、差距、交叉核查报告都是生成物。不要单独改动。压缩表的每行以文件和起止行为定位依据，单元序号不跨版本复用。原始表达式、真实请求、正文、私有配置和完整日志不进入报告。

## 在本地重新生成

从仓库根目录执行。本轮使用 Git、Python 3.13、Node.js 22。工具仅依赖 Python 标准库、Git 和前端锁文件已有的 TypeScript、Vue 编译器及 PostCSS。没有前端依赖时先在该工作树执行 `npm --prefix frontend ci`。浏览器自检另需本机已有的 Playwright 浏览器。

需要保留本轮和上轮的 Git 历史。当前两棵产品树是主线 `d2af81d9` 和后端合并提交 `f4d78516`。增量核查还会读取第一父提交 `7632e888` 上的清单、上轮两棵产品树和区间内的主线提交。只有最新文件的源码包无法复算。

```bash
for ref in d2af81d9 f4d78516 7632e888 7fa96714 2b241cbf; do
  git cat-file -e "$ref^{commit}" || exit 1
done
python3 -B scripts/feature-inventory/build.py --check
python3 -B scripts/feature-inventory/build.py --expand
```

- 新工作树自动从两棵固定 Git 树提取快照，缓存放在 `.local/feature-inventory/`。逐个文件重算 Git blob，发现已修改的快照就停止。扫描器或缓存变动会重建索引。`--rescan` 可强制重新扫描。`--expand` 额外展开 `.local/feature-inventory/code-units.csv`，便于用 Excel 查看。
- 正常更新报告执行 `python3 -B scripts/feature-inventory/build.py`。`--check` 只校验交付文件与重新计算的内容逐字节相同。两种模式不会重新运行产品测试。
- `python3 -B scripts/feature-inventory/ledger.py` 核销独立入口和所有单元，`python3 -B scripts/feature-inventory/bindings.py --verify` 只检查前端显式入口。要在本机对比同一受信任 Rust 构建的 `--list-stubs`，运行 `python3 -B scripts/feature-inventory/routes.py --binary "$RC_BIN"`。变量指向基线对应的本地二进制。
- `python3 -B scripts/feature-inventory/evidence.py --verify-logs` 仅用于保留原始私有记录的验证工作树。普通读者可用封存摘要复算测试定义、展开数和关联，不会由此获得独立重跑证明。换基线后摘要不匹配会报错。核对 [evidence.py](../../scripts/feature-inventory/evidence.py) 的用例集、测试数量、运行标记和平台限制，按 [验证记录](crosscheck.md) 在独立环境取得新证据后更新。缺失证据应标记未运行，不得将旧记录换个提交号沿用。
- 私有记录按后端完整提交号存放在 `.local/feature-inventory/runs/<提交号>/` 下，包含 `logs/` 和同级的 `asgi-slow.json`。额外的[外观验证](../../scripts/feature-inventory/probe_appearance.py)在临时目录以新测试账号启动含原版工作台的 Rust 构建。安装项目 Python 依赖、前端依赖和 Chromium 后，可执行 `PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_appearance.py "$RC_BIN"`。它对照主线模型、原版请求和删减字段的请求，核对返回码、写入版本与冲突结果。该观察单独登记，不计入产品测试通过数。
- 本轮 `d2af81d9` 的测试日志与先前 `3e168c4a` 的触摸排序波动分别保存在后端快照 `f4d78516`、`7632e888` 对应目录。新批次以按文件执行的 374 个工作台用例为统计口径。串行和定向补测只复核行为。旧批次的 `workspace`、`touch`、`touch-series`、`wsui-repeat` 单独读取，不作为新提交通过的依据。
- [前版首页比对](../../scripts/feature-inventory/probe_predecessor.py)需要 `427337c0`、`7fa96714` 和 `d2af81d9` 三个版本各自在干净前端目录通过 `npm ci` 与 `npm run build` 得到的公开 `dist`。在与主线 `d2af81d9` 产品文件一致且包含本轮清单的后端分支根目录运行 `PYTHONPATH=backend .venv/bin/python -B scripts/feature-inventory/probe_predecessor.py "$INITIAL_DIST" "$PREVIOUS_DIST" "$CURRENT_DIST"`。脚本及解释器若来自另一工作树，使用其绝对路径。三个输入不能是已加构建标记的发行包。校验在临时副本完成，程序不访问更新源。
- [独立反查](../../scripts/feature-inventory/reverse_check.py) 只用标准库和本地 Git 对象，重新比对导出物、固定基线和当前工作树的产品差异。应在与本次基线一致的后端工作树运行。
- [离线网页自检](../../scripts/feature-inventory/check-page.mjs) 默认使用 Chromium、WebKit 和 Firefox。命令后可追加指定引擎名，如 `chromium`。直接打开本地文件，检查导航、精确查找、筛选、证据限制和下载表格，使用 Python 逐格比较导出结果。Chromium 另用 axe-core 做自动检查。

## 跨项目方案对照

[评审报告](comparison/README.md)和原功能清单共用编号。评审只说明现在的取舍、建议和待做的验证，不能用它更改既有实现状态或测试结论。下面五类手写记录沿用 UTF-8、无表头、半角竖线分列的格式。

| 位置 | 逐列内容 |
| --- | --- |
| [projects.psv](comparison/projects.psv) | 项目键、GitHub 所有者及仓库、完整提交号、项目名、适用范围。项目键同时是本地目录名 |
| [evidence/](comparison/evidence/) | 证据编号、项目键、以半角分号分隔的 `路径:首行-末行`、标题、可查事实、适用限制。引用测试时只描述其断言 |
| [reviews/](comparison/reviews/) | 功能编号、建议、对照关系、证据编号、现有取舍、推荐方案、验证方法。与原领域文件逐行一一对应。多条证据按半角逗号分隔，独立判断填 `-` |
| [focus.psv](comparison/focus.psv) | 阅读阶段、标题、功能编号组、证据编号组、现象、建议、验证场景。只能引用该组功能使用的证据 |
| [examples.psv](comparison/examples.psv) | 项目键、功能编号、证据编号、值得借鉴的做法、适用 RC 的取舍。每个项目选一个已经关联该项目证据的功能 |

建议类别和对照关系的含义见[评审报告](comparison/README.md)。当参考项目只有相似组件时，写清能借用的具体机制和限制。没有贴合的外部实现就登记独立判断。每项写出能推翻结论或验证改动的具体输入及预期结果。

日常构建不下载外部代码。`build.py --check` 使用 [source-lock.json](comparison/source-lock.json) 复核产品基线、逐行功能摘要、外部项目与引用位置、已登记文件及其行数。锁定清单不含外部源码。要核对源码原文，可在本地分别准备包含对应提交的 Git 仓库，无需切换分支、安装依赖或运行参考项目。以下示例从仓库根目录执行，下载只涉及表中公开仓库的 Git 对象。

```bash
refs=.local/codex-review/refs
while IFS='|' read -r project repo sha name scope; do
  target="$refs/$project"
  if [ ! -d "$target/.git" ]; then
    git init -q "$target" || exit 1
  fi
  if ! git -C "$target" cat-file -e "$sha^{commit}" 2>/dev/null; then
    git -C "$target" fetch --no-tags --depth=1 "https://github.com/$repo.git" "$sha" || exit 1
  fi
done < docs/feature-inventory/comparison/projects.psv
python3 -B scripts/feature-inventory/comparison.py --verify-sources --refs "$refs"
```

核对工具只读指定提交的常规文件，逐一检查 Git 对象、行数及非空区间。默认使用示例中的目录，另可用 `--refs` 指定其他父目录。只有在基线、功能或引用位置变化并人工重新读过相关实现后才执行 `python3 -B scripts/feature-inventory/comparison.py --record-sources`，检查锁定清单的差异。重新登记只记录当时的对象与位置，无法判断文字结论是否正确。

最后按常规步骤重新生成并反查。对照目录中的 README、分域 Markdown、两份 CSV 和统计 JSON 都是生成物。离线页从同一份数据导出建议表，浏览器检查覆盖项目与建议组合筛选、原编号跳转、固定版本链接和离线下载。[合成样本回归](../../scripts/feature-inventory/check_comparison.py) 在临时 Git 仓库核验重复编号、缺项、引用错配、文件变化和行号越界等情况。

## 主线同步与稳定编号

先比较再移动任何基线。下面以本地已有的 `main`、`feature/rust-rc-backend` 和上次包含清单的 `HEAD` 为例。若上一版清单已在其他提交，`--previous` 指向那次提交。对比只读取本地 Git 对象和当前的结构化清单，不切换分支。

```bash
python3 -B scripts/feature-inventory/diff.py \
  --main-ref main --rust-ref feature/rust-rc-backend \
  --previous HEAD --strict-ids
```

1. 未指定的侧按固定提交处理。首次盘点前的提交没有清单，此时省略 `--previous` 与 `--strict-ids`。默认报告为 `.local/feature-inventory/diff.json`，可用 `--output review-delta.json` 另存。候选源码按已提交的树比较，重命名保守地报为删除加新增。
2. 阅读两侧的 `files`，其中 `hunks.old` 和 `hunks.new` 是起始行及行数。`affected_ids` 为命中旧区间的编号，`candidate_ids` 为相邻或外围候选，`relocate_ids` 提醒旧行号可能漂移。复查 `exclusions`、`relocate_exclusions` 和新增文件。仅增量工具与清单目录单列在 `inventory_paths`，文档导航仍按受控文件报告。
3. `catalog` 给出新增、删除、变更列、疑似复用、换号、逆序和非追加编号。`--strict-ids` 在发现未复核的疑似复用、删除、换号、逆序或非追加编号时返回 1。新增文件和新代码不会自动生成功能。内容调整保持原功能编号，新增行为追加新号。退役行为保留说明与依据，禁止将旧号分给另一个行为。
4. 更新固定提交与基数，重建扫描，复核新增交互、后台入口、路由、通道、原生协议、迁移、测试和例外。主线与 Rust 两树须保持原工作台、Python 和契约的一致性。若日后改变此范围，先明确新对照方法，再调整核销规则和验收检查。
5. 按新证据重建报告并复核 Git 差异。完整核销后还应从导出物、契约和受控文件反向独立检查，不能只验证生成脚本能运行。

### 复核本轮增量

后端先在 `8c19b611` 合入 `8906252a`，再在 `7632e888` 合入 `3e168c4a`，最后在 `f4d78516` 合入 `d2af81d9`。中间合并没有更新清单，所以最终合并的第一父提交仍保留上次 `652722d3` 的清单。按上次发布的主线基线 `7fa96714` 统计这三次合入的总增量。[历史增量](updates/7fa96714.md)及其三份 CSV 保留原值，历史页面中通向动态筛选的链接始终打开当前清单。

合并方向为 `main` → `feature/rust-rc-backend`。[生成工具](../../scripts/feature-inventory/upgrade.py)从后端合并提交的第一父提交读取上版清单，并检查第二父提交是否等于固定主线。按主线短提交号建立 `updates/d2af81d9/` 和同名 Markdown 说明，人工复核下列三组数据。

- [提交表](updates/d2af81d9/commits.psv)依 `git rev-list --reverse --topo-order 7fa96714..d2af81d9` 排列，六列依次为短提交号、类别、摘要、变化、功能编号组和限制。
- [后端](updates/d2af81d9/backend.psv)、[前端](updates/d2af81d9/frontend.psv)、[测试](updates/d2af81d9/tests.psv)、[文档](updates/d2af81d9/docs.psv)共登记 76 个变动路径，每个路径只出现一次。四列依次为路径、功能编号组、变化、核对结论及边界。工具按 Git 对象检查遗漏、重复和归属提交。
- [编号复核表](updates/d2af81d9/numbering.psv)依次登记编号、前后两行的 SHA-256 和人工判断理由。先核对行为连续性，再用 [row_pair_digest](../../scripts/feature-inventory/diff.py) 计算旧行与新行顺序拼接的摘要。每行沿用竖线分列，末尾各有一个 LF，整体以 UTF-8 编码。`possible_reuse` 保留全部提示。只有新旧两行分别与复核时的内容完全相同，工具才沿用原结论。任一行变化须重审，删除、换号、逆序或非追加编号始终阻止通过。

构建会生成[逐提交](updates/d2af81d9-commits.csv)、[逐文件](updates/d2af81d9-files.csv)、[逐功能](updates/d2af81d9-features.csv)三份增量表。[支撑文件表](support-files.csv)单列后端合并提交里相对主线新增的旧清单和盘点工具，避免把它们重复计入产品功能。用下面的命令核对本轮两个固定提交与上版编号。

```bash
python3 -B scripts/feature-inventory/diff.py \
  --main-ref d2af81d9 --rust-ref f4d78516 --previous 7632e888 --strict-ids
python3 -B scripts/feature-inventory/check_diff.py -v
python3 -B scripts/feature-inventory/check_comparison.py -v
python3 -B scripts/feature-inventory/build.py --check
python3 -B scripts/feature-inventory/reverse_check.py
node scripts/feature-inventory/check-page.mjs
git diff --exit-code d2af81d9 HEAD -- backend frontend tests docs/api-v2.json docs/events-v2.json
git diff --exit-code 652722d3 HEAD -- rust
git diff --check
```

## 额外隔离探针

在后端分支根目录操作。`RC_BIN` 指向从固定后端合并提交构建的可信本机可执行文件，内嵌同版工作台。沿用项目开发依赖与本地 Chromium。使用临时目录、合成数据和独立连接。原版冒烟保留真实退出码，补测独立登记。下列命令按场景分别运行，原版冒烟中断后可单独复核其他脚本。

```bash
PYTHONPATH=backend:tests .venv/bin/python -B scripts/test-rust-server.py "$RC_BIN" --browser --native --proxies
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_routes.py "$RC_BIN" --native --proxies
PYTHONPATH=backend:scripts .venv/bin/python -B scripts/feature-inventory/probe_order.py "$RC_BIN"
PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_order_timeout.py
npm --prefix frontend run build
PLAYWRIGHT_BROWSER=chromium node scripts/feature-inventory/probe-touch-order.mjs
PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_order_limits.py
PYTHONPATH=backend:tests .venv/bin/python -B scripts/feature-inventory/probe_upgrade.py
```

- [原版冒烟](../../scripts/test-rust-server.py)目前在匿名访问排序路由时失败。[补测入口](../../scripts/feature-inventory/probe_routes.py)读取原版注册表并比对全部方法，另外调用可独立运行的夹具。二者分开统计。
- [排序探针](../../scripts/feature-inventory/probe_order.py)运行[两种输入方式](../../scripts/feature-inventory/probe-order.mjs)，以主线模型验证请求，核对单目标和双目标的状态码、重新读取次数与最终偏好。
- [历史分页与触摸排序对照](../../scripts/feature-inventory/probe-touch-order.mjs)只使用已构建的原版工作台和合成 HTTP 夹具。两个场景分别保留首屏和先滚动到第二页，单独核对可见总数、置顶次序和重载。原版用例与对照结果分开保存。
- [超时和名额](../../scripts/feature-inventory/probe_order_timeout.py)、[排序边界](../../scripts/feature-inventory/probe_order_limits.py)和[离线准备](../../scripts/feature-inventory/probe_upgrade.py)只运行主线合成场景。使用测试夹具的主库、个人库和可控账号观测。未激活升级副本。
- 这些探针属于清单工具。`results.json` 的 `supplementary` 保存已核对的结果，产品快照自身的用例注册总数保持独立。若后端补齐接口，需要重新取得证据并同步更新 `routes.py` 的缺失集合、`evidence.py`、判定表及反查，不能把已知失败默认为成功。
