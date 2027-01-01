# 联调批次

[隔离复验、证据与故障定位](REPLAY.md) · [分支交接与增量复验](INCREMENTAL.md) · [023 额度读取与回执判定](../docs/acceptance/023/quota-rule.md) · [在途登录失效与成品对照](../docs/acceptance/023/quota-service.md)

在联调分支的完整检出中运行。先阅读[联调方案](../docs/progress/frontend-fe13-integration.md)和[实际进度](../docs/progress/integration.md)。需要 Git、Python 3.11+ 和与[构建指南](../docs/build-framework.md)一致的 Linux x64 开发环境。Git 对象必须齐全，复验旧批次也需要保留对应提交。所有执行目录使用私有空间。

## 还原已有批次

```bash
set -eu
umask 077
pins=integration/batches/001.json
space=$(mktemp -d "${TMPDIR:?请先设置私有临时目录}/matrix.XXXXXXXX")
matrix="$space/build"
python3 -EsB integration/batch.py prepare "$pins" "$matrix"
(
  cd "$matrix"
  sha256sum -c devtool.sha256
  ./devtool --version
  for combo in origin-backend-origin-frontend origin-backend-rust-frontend rust-backend-origin-frontend rust-backend-rust-frontend
  do
    ./devtool build test-integration -b "config-$combo" --jobs 4
  done
)
python3 -EsB integration/batch.py verify "$pins" "$matrix" > "$space/verified.json"
```

`prepare` 只读取已固定的本地 Git 对象。在临时目录检出清单里的联调提交，再调用那一版主线矩阵脚本。每次生成独立批次号和时间。复验时用对应批次自己的清单、源码和回执。对照四份源码子树、执行位、锁文件、正式定义、资源和选用的服务。旧的批次号和时间不能移植到新目录。新增报告不会改变旧批次的构建工具。

每个严格批次恰好各跑一次 A、B、C、D。缺组、重试、额外构建、来源错配均应拒绝。失败时保留记录，另建目录再跑。专项测试、工程测试和增量复测也另用目录。原始产物随私有工作区保存，提交到联调分支的仅为清单、去敏记录和测试工具。普通联调装配有未跟踪的产品源码，不能据此声称正式候选包或更新通过。

## 取下一批

在批次开始和结束时检查一次，P0/P1 修复可单开优先复测。以下命令只在自己的联调检出执行。

```bash
git fetch --atomic --no-tags origin \
  refs/heads/main:refs/remotes/origin/main \
  refs/heads/feature/rust-rc-frontend:refs/remotes/origin/feature/rust-rc-frontend \
  refs/heads/feature/rust-rc-backend:refs/remotes/origin/feature/rust-rc-backend \
  refs/heads/feature/rust-rc-integration:refs/remotes/origin/feature/rust-rc-integration
python3 -EsB integration/batch.py changes integration/batches/001.json
```

检查输出中的文件和建议复测组。主线有新提交时先在干净联调分支核对差异，单向合入主线、复核并推送联调提交。前后端只更新来源，不整支合并。冲突、历史改写、目录变化或构建布局不完整时保留上批，复核受影响的映射。已启动的测试不换输入。

```bash
python3 -EsB integration/batch.py pin integration/batches/002.json --previous integration/batches/001.json
python3 -EsB integration/batch.py changes integration/batches/001.json --next integration/batches/002.json
```

`pin` 使用本轮获取的四条远端跟踪引用，拒绝覆盖清单。联调来源为已推送的工具提交，记录该批的提交随后产生，避免自引用。仅记录进度的文档变更无需重建，若文档也作为测试输入，须重跑相应专项。主线定义、API、事件或公共工具变化要重新核对全部组合。增量只提供定位证据，最终收录仍需同批四组完整验证。

在仓库根目录检查联调工具。全量单测中的历史归档会拒绝把私有重试输入和试验日志放在仓库内。若当前 TMPDIR 指向仓库或用户安装目录，请单独为此命令建立仓库外的私有临时目录。先核对空间和文件节点，勿清理共享缓存。[022 故障与复测](../docs/acceptance/022/tools.md)保留了两轮记录。

```sh
scratch=$(mktemp -d /tmp/rc-check.XXXXXXXX) || exit 1
TMPDIR="$scratch" python3 -EsB -m unittest discover -s integration -v
```

核对既有配对证据时可用 `python3 -EsB integration/replay_evidence.py "$pins" "$matrix" "$published" "$attempt1" "$attempt2" --check`，将目录列表换为原轮次和顺序。该模式不写入公开结果，按每项输入回读程序、资源及私有记录，旧文件只允许对象字段顺序或空白有差异。

## 附加验证

```bash
python3 -EsB integration/evidence.py "$pins" "$matrix" A B C D
```

按组检查归档回执和二进制、缓存、资源摘要。包含 A 与 B 或 D 时在独立临时目录把 A 的资源与另一组的真实清单配对，要求拒绝。增量可指定组别。仅完整批次可以使用上面的 `batch.py verify` 评估四组之间的关系。

FE13 专项在前端固定提交的独立干净检出中执行，保留该提交自己的证据文档。使用与主线相同的锁定 Python 依赖和独立虚拟环境。

```bash
PYTHONPATH=backend:tests:scripts:scripts/frontend_acceptance python -B -W error -m unittest discover -v -s scripts/frontend_acceptance -p 'test_fe13*.py'
```

## 双客户端和业务专项

从联调仓库执行。使用上面的虚拟环境、Node.js 与已安装 Playwright 对应版本的浏览器。仅用回环服务、临时 SSH 主机、合成用户和隔离目录。原始日志保存在每轮私有目录中，勿提交。先核对测试提交及其依赖，再运行。

```bash
python -EsB integration/paired.py "$pins" "$matrix" "$space/clients" \
  --groups A B C D --engines chromium firefox webkit --views desktop touch
python -EsB integration/paired.py "$pins" "$matrix" "$space/business" \
  --groups A B C D --cases focus order appearance menus stages report limits revision queue delivery \
  coalesced history search batch selection detached uploads receipts prompts plan-order timeout
```

每组从双端接入开始。浏览器测试加载该组已核验的 dist。A/B 使用固定的主线 Python 源码，C/D 运行核验过的对应 Rust 单文件。前端提交提供专项脚本与测试夹具，不导入它的旧后端。浏览器真实加载并复核静态资源，Python 源码测试和单文件测试分开记。三内核桌面与模拟触摸使用各自的全新状态。当前双端契约采用 `fe11_clients_pair.py`，要求同键修订后拒绝旧答案。历史 FE13 的续页与发送预检仅允许 Python，`current_pairs.py` 为 Rust 独立选择相同的浏览器断言、原生检查和次数要求，不改上游脚本。

每个选择组合只能出现一次。非零退出、缺少有效报告、服务或资源不符均不会通过。每次失败保留独立的检查列表，报告中的失败标签有时指向最后一次检查，需要结合原始脚本定位。重跑请换新目录。

## 校验实测回执

`rollup.py` 从私有目录重新读取原始运行结果，重算开发工具输出目录中原始文件和压缩件的路径、字节摘要。检查组别、服务、浏览器、双客户端视口、检查项、退出状态、批次和运行号。缺项、重复、被改写的观察或混用其他构建一律拒绝。导出成功只表示记录齐全。业务结果读每条记录的 `passed`，同名复验另存新文件。

```bash
python -EsB integration/rollup.py "$pins" "$matrix" "$space/clients.jsonl" "$space/clients"
python -EsB integration/paired.py "$pins" "$matrix" "$space/competition" \
  --groups D A B C --cases competition prompts-current --views desktop touch
python -EsB integration/rollup.py "$pins" "$matrix" "$space/competition.jsonl" "$space/competition" \
  --cases competition prompts-current --engines chromium
```

`competition` 复用固定前端提供的两个独立登录和合成原生端。两端对同一审批各点一次拒绝。先分别核对上下文版本、代次和操作号，拦住两个真实 POST 后同时放行。要求一个有效回执、另一个明确拒绝或冲突，两端撤卡，原生端在屏障及结束时均恰好一次拒绝。无自动选择或模拟 HTTP 回执。`prompts-current` 对 Rust 采用现行四项消息时间查询，保留禁止写入、预览与会话归属检查。旧 `prompts` 的结果保留。

## 原版基准与前端增量

`web_lab.py` 使用独立源码和只读资源，每个套件都在仅回环的网络命名空间内运行。启用 Python 3.13 的锁定开发虚拟环境，用安装了 Playwright 引擎的普通账号执行。脚本依赖 Linux、Bubblewrap、可用的用户命名空间和可离线安装的构建缓存。各命令分开执行并保留退出状态。

```bash
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/a-events" A --jobs events receipts --engines chromium
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/a-other" A \
  --jobs receipts operations browser workspace --engines firefox webkit
python -EsB integration/web_lab.py integration/batches/002.json "$matrix002" "$space/interaction" B \
  --jobs pending --engines chromium firefox webkit
```

完整工程测试需在每组独立的 `batch.py prepare` 目录中对相应的构建配置执行 `./devtool build test -b 配置名 --jobs 3`。保留构建工具独立的阶段回执和第一次失败，不往严格矩阵目录添加运行记录。浏览器工程测试含本地模拟和 Python 探针，不能独自证明 Rust 行为。

## A/B 历史任务

另外准备一份完整、分离 HEAD 的前端私有检出。前端版本必须能核对主线基线，前端工具的历史索引和归档均须通过固定版本的校验。下例使用本地 Git 对象，不需要向源分支写入。每组只有一种 Web，Python 与正式定义来自校验过的主线。FE13 工具检查完整投影，直接装入对应批次的已构建 Web，在独立网络中启动合成服务。A、B 各 2,556 个任务，结果与失败日志均在各自的私有目录。

```bash
commit=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["feature/rust-rc-frontend"])' "$pins")
repo="$space/fe"
git clone --no-hardlinks --no-checkout . "$repo"
git -C "$repo" fetch --no-tags "$PWD" "$commit"
git -C "$repo" checkout -q --detach "$commit"
for g in A B
do
  python -EsB integration/archive_lab.py "$pins" "$matrix" "$repo" "$g" --prepare
  python -EsB integration/archive_lab.py "$pins" "$matrix" "$repo" "$g" --jobs 2 || echo "核对 $g 退出原因和失败记录"
done
```

保留 `fe13-replay-*` 各次输出顺序，按该检出的 `scripts/frontend_acceptance/fe13_replay_audit.py --require-all` 复核。对不上历史预期要逐项检查。旧版的缺口、限权断言、浏览器模拟和条件未到不能换算成现行产品通过率。

## 归档工程回执和增量

工程测试与严格的四组矩阵在不同目录运行，各自有独立的批次号、运行号和包含时间戳的快照。归档时逐一核对各自的冻结记录，要求两个版本清单除批次号和生成时间外完全一致。另核对源码、实际资源摘要、工程各阶段回执、当前与归档文件，保留实际程序摘要及其是否与基准一致。测试退出成功时仍单列跳过项。每个公开输出路径只能创建一次。

```bash
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/mux" A --jobs terminal --engines chromium
cp -n "$matrix/versions.json" "$space/versions.json"
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" A "$space/engineering-A.json" \
  --engineering "$engineeringA" --web "$space/a-events" "$space/mux"
```

这里 `engineeringA` 是按相同版本清单单独装配、跑过完整 `build test` 的目录。`verified.json` 须与原矩阵 `versions.json` 同目录，将 `$matrix/versions.json` 复制到 `$space/versions.json` 后再核验。仅运行独立浏览器时可省略 `--engineering`。套件名中的 `events`、`terminal` 只使用 Python，不把环境中的引擎参数计入浏览器覆盖。

前端增量只重建 B、D。使用同一批次的两个独立服务、同一 Web 和一次缓存复用。后端增量只重建 C、D，两套 Web 各自编译。两种情况均检查是否另有重试。下面以 002 为例，`matrix002` 是完成 B 和 D 两次 `test-integration` 的新目录。

```bash
p2=integration/batches/002.json
python3 -EsB integration/increment.py "$p2" "$matrix002" "$space/002" BD
python3 -EsB integration/engineering.py "$p2" "$space/002/increment.json" B \
  "$space/002/interaction-tests.json" --web "$space/interaction"
python -EsB integration/paired.py "$p2" "$matrix002" "$space/pending" --groups B D \
  --cases focus revision coalesced queue delivery denied --views desktop touch
python3 -EsB integration/rollup.py "$p2" "$matrix002" "$space/002/pending.jsonl" "$space/pending" \
  --groups B D --cases focus revision coalesced queue delivery denied --engines chromium
python -EsB integration/paired.py "$p2" "$matrix002" "$space/delivery" --groups B D \
  --cases delivery --engines chromium firefox webkit --views touch
```

重放与导出使用同样的 `--groups`、`--cases`、`--engines` 和 `--views`。重放默认 Chromium 桌面，导出默认四组三内核双视口。重放返回非零时先留存原记录，输出齐全仍可导出。另批次已补充 `web_lab.py --jobs stream pending preview`，用于连续更新、滞后索引、交互资格和未发送消息的展示边界。

## 拆分失败

```bash
python -EsB integration/paired.py "$pins" "$matrix" "$space/gap" --groups A --cases early-end --views desktop touch
python -EsB integration/paired.py "$pins" "$matrix" "$space/spec" --groups A C B D --cases history-spec
python -EsB integration/paired.py "$pins" "$matrix" "$space/detail" --groups A C \
  --cases prompts-current detached history-spec coalesced --explain
```

`early-end` 只观察原版在同一活跃轮提前解锁的错误。观察脚本成功且证实错误时，业务状态保持失败。`history` 按 FE13 R52 检查显示超时提示，`history-spec` 按正式 W08-121 检查无额外提示。两次各自保留原有时间限制、游标、503、重试和原生核对，按步比较。`--explain` 仅在脚本摘要一致的隔离副本给每个布尔表达式加上失败标签，保留求值和短路顺序，不增加页面操作。诊断与原始结果分开保存。

```bash
python -EsB integration/paired.py "$pins" "$matrix" "$space/control" --groups B D \
  --cases delivery uploads denied --views touch desktop
python -EsB integration/paired.py "$pins" "$matrix" "$space/prompt-detail" --groups A \
  --cases prompts-current --explain --views desktop touch
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/preview" B --jobs preview --engines chromium firefox webkit
for g in A B
do
  python -EsB integration/web_lab.py "$pins" "$matrix" "$space/attachments-$g" "$g" \
    --jobs attachments --engines firefox webkit chromium
done
```

`paired.py` 的 `VARIANTS` 列出 76 个附加组合，另有只检查取消的 `preflight`。账号场景自选设备，只接受默认视口。至少保留一次独立的 `clients` 先导结果。切勿把缺少实际运行的条目按同类推断为通过。

## 服务对照

001 使用复核过的后端脚本。以下以 C 为例，D 的独立重放见后文。使用同一套 Python 3.13 虚拟环境、Node 和 Playwright 缓存。需要 Linux 非特权账号、Bubblewrap、隔离容器构建条件和位于 `/tmp` 外的新私有目录。入口无实际账号、服务地址或外部状态路径选项。短程套件在独立环境执行，禁用长时 `soak`。Windows、macOS 为夹具。先确认隔离环境具备该批次构建所需的本地镜像。每次尝试均使用新目录，失败后可继续独立组，最后一起核对结果。

```bash
service_lab() {
  name=$1
  shift
  python -EsB integration/service_lab.py "$pins" "$matrix" "$space/$name" "$@"
}
service_lab first --group first --jobs 2
service_lab remaining --group remaining --jobs 3
service_lab socket --group socket --jobs 1
service_lab containers --group containers --jobs 1
```

收集 `captures` 和同级的 `result.log`。四个首次目录必须恰好覆盖 234 项。原记录有四个容器首次找不到浏览器，当前入口预装浏览器。重放时以实际首轮为准，禁止制造同一失败。单项复验可用 `service_lab retry --suite service_exit --jobs 1`，只对实际失败项另行采集。适配模式示例为 `service_lab adapted --adapt --suite appearance_browser`。独立复验与适配记录依次在下列核对命令后增加 `--repeat "$space/retry/captures" "$space/retry/result.log"` 或 `--adapted "$space/adapted/captures" "$space/adapted/result.log"`。调整均受原脚本摘要限制，见[服务明细](../docs/acceptance/001/service.md)。

```bash
python3 -EsB integration/service_results.py "$pins" "$matrix" "$space/service-C.json" \
  --initial "$space/first/captures" "$space/first/result.log" \
  --initial "$space/remaining/captures" "$space/remaining/result.log" \
  --initial "$space/socket/captures" "$space/socket/result.log" \
  --initial "$space/containers/captures" "$space/containers/result.log"
python -EsB integration/exit_lab.py "$pins" "$matrix" "$space/exit-samples.jsonl" --count 20
```

`exit_lab.py` 在测试副本中仅额外输出信号和进程退出码。首个可用标记出现即中断，第二次启动后立即终止。程序集、查询、信号时序、五秒退出检查与停服日志检查不变。每轮使用独立回环网络。

## 触屏与工程中断

以下命令与 001 首轮工程测试分目录运行。B 组前端失败时保留 Devtool 失败标记及每份 TAP，只在另一个按原固定清单装配的目录运行 `./devtool build test-backend -b config-origin-backend-rust-frontend --jobs 3`。示例中的 `engineeringB`、`backendB` 指向这两个独立目录，不能合成一次工程成功。完整通过的工程运行继续使用原入口，无需失败参数。

```bash
core='focus order appearance menus stages report limits revision queue delivery coalesced history search batch selection detached uploads receipts prompts-current plan-order timeout competition denied'
python -EsB integration/paired.py "$pins" "$matrix" "$space/mobile-ac" --groups A C --views touch --cases $core
python -EsB integration/paired.py "$pins" "$matrix" "$space/mobile-db" --groups D B --views touch --cases $core
python -EsB integration/paired.py "$pins" "$matrix" "$space/search" --groups D B \
  --engines chromium firefox webkit --views touch --cases search --explain
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/browser-b" B --jobs browser --engines chromium firefox webkit
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" B "$space/engineering-B.json" \
  --engineering "$engineeringB" --failed-frontend --backend-only "$backendB" --web "$space/browser-b"
```

任一浏览器失败会导致非零退出，归档前检查完整性。003 在对应独立矩阵增加 `--groups B D --views touch desktop --cases delivery competition focus revision coalesced queue denied appearance uploads interaction-popup interaction-inline pending-stack pending-dismissal`。按前文 `rollup.py` 的入口核对各自完整组合。

## 离线适用性复查

`service_lab markers --suite target_requests --legacy-markers --jobs 1` 增加 F01-002 缺路径检查和 F05-062 历史字段检查。原始清单用例仍执行，附加输入只存在于临时副本。生成原版 Web 的 Rust 独立测试目录后，借助本地已核验且无网络的上游测试容器，补跑需要专门入口的 Cargo 测试。该入口使用测试二进制，日志与服务管理均为模拟，不签名或安装发行包。

```bash
service_lab extra --suite python_import --stage-only
(
  cd "$space/extra/lab"
  bash scripts/verify-rust-container.sh cargo personal-import release-journal release-vectors release-chain
) >"$space/filtered.log" 2>&1
```

按 `native_results.py` 的命令行说明提供独立的 Cargo 日志。工具核对脚本、主线参考资料、Rust 源码和用例名称集合。结论见[历史适用范围](../docs/comparison/001/legacy.md)。

## 独立迁移与回退

用 001 的完整四组构建，在私有虚拟环境和新的临时目录运行。每轮建库，使用独立网络、端口和合成目标。不得指定现有服务或状态目录。原始材料只留在私有区。自动恢复在 001 的 C/D 返回 1，保留并核实失败记录，再分别运行主动确认和重启对照。

```bash
recovery_check() {
  python -EsB integration/rollback_lab.py "$pins" "$matrix" "$space/$1" \
    --engines chromium firefox webkit --views desktop touch "${@:2}"
}
recovery_check auto-ac --groups A C
recovery_check auto-bd --groups B D
recovery_check manual-c --groups C --manual
recovery_check manual-d --groups D --manual
recovery_check restart-c --groups C --restart
recovery_check restart-d --groups D --restart
python3 -EsB integration/rollback_results.py "$pins" "$space/verified.json" "$space/recovery-AC.json" AC \
  "$space/auto-ac" "$space/manual-c" "$space/restart-c"
python3 -EsB integration/rollback_results.py "$pins" "$space/verified.json" "$space/recovery-BD.json" BD \
  "$space/auto-bd" "$space/manual-d" "$space/restart-d"
```

请逐条执行并保留退出码。结果核对器只接受完整组合、准确的操作数量、已知失败位置和原始状态。若新的失败位置或版本出现，先单独调查。

## Rust 工程和非成功回执

每次从同一批次清单另建干净目录。C 完整命令为 `./devtool build test -b config-rust-backend-origin-frontend --jobs 3`，独立 C 为 `./devtool build test-backend -b config-rust-backend-origin-frontend --jobs 3`，D 完整命令使用 `config-rust-backend-rust-frontend`。每轮的标准输出和错误输出合并保存到单独私有文件。审计条件见[构建约定](../docs/build-framework.md)。以下参数用于核对 001 已出现的失败。它们要求对应的状态、任务、退出码、锁文件和用例集合。运行结果变化时先审查执行证据。

```bash
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/recheck" A --jobs runtime-events
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" A "$space/module.json" --web "$space/recheck"
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" C "$space/engineering-C.json" \
  --engineering "$engineeringC" --failed-python --backend-only "$backendC" --incomplete-audit
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" D "$space/engineering-D.json" \
  --engineering "$engineeringD" --incomplete-audit
python3 -EsB integration/native_results.py "$pins" "$space/verified.json" "$space/native.json" \
  --lab "$space/extra/lab" --filtered-log "$space/filtered.log" --markers "$space/markers" \
  --cargo-log "$logC" "$logBackendC" "$logD" --engineering "$space/engineering-C.json" "$space/engineering-D.json"
```

## 固定负载与页面检查

使用 001，先准备同一套 Playwright 和虚拟环境。两种页面取 A/B 构建的 dist，使用同一个固定前端提交提供的测试脚本。无外部网络。用各组独立工程日志验证已完成的类型、格式和资源预算。出现失败时逐条执行，保留原始日志和返回码。

```bash
python -EsB integration/load_lab.py "$pins" "$matrix" "$space/pressure" --jobs catalog timeline --samples 3
python -EsB integration/load_lab.py "$pins" "$matrix" "$space/other" --jobs timeline --engines firefox webkit
python -EsB integration/load_lab.py "$pins" "$matrix" "$space/startup" --jobs startup --engines chromium firefox webkit
python -EsB integration/load_lab.py "$pins" "$matrix" "$space/viewport" \
  --jobs breakpoints landscape rail panel motion accessible --engines chromium firefox webkit
python -EsB integration/load_lab.py "$pins" "$matrix" "$space/recheck-focus" --groups A --jobs accessible rail
python3 -EsB integration/load_results.py "$pins" "$space/verified.json" "$space/load.json" \
  --first "$space/pressure" "$space/other" "$space/viewport" --retest "$space/recheck-focus" --startup "$space/startup"
python3 -EsB integration/quality_results.py "$pins" "$space/verified.json" "$space/quality.json" \
  --logs "$logA" "$logB" "$logC" "$logD"
```

`quality_results.py` 需要上述四份 `engineering-组名.json` 与复建的 `verified.json` 在同一目录。原始脚本使用现有的时限和阈值。聚合检查重算中位数、P95、请求上限、读写次数和资源变化，保留各阶段失败，不能替代工程总状态。

## 004 增量

独立装配 004 的 B、D。按 FE13 专项步骤在干净检出保留 Python 原始日志。从联调检出执行下列检查，变量分别为当批清单、新矩阵和增量报告目录。

```bash
python3 -EsB integration/frontend_checks.py "$p4" "$fe4" "$space/python4.log" "$inc4/python.json"
python -EsB integration/web_lab.py "$p4" "$matrix4" "$space/catalog-tests" B \
  --jobs catalog-current stream pending preview session-list --engines chromium firefox webkit
python3 -EsB integration/engineering.py "$p4" "$inc4/increment.json" B "$inc4/catalog-tests.json" --web "$space/catalog-tests"
changed='delivery competition focus revision coalesced queue denied interaction-popup interaction-inline pending-stack pending-dismissal detached receipts catalog-round catalog-recovery catalog-inspection creation-receipts delivery-scope-epoch delivery-scope-permission'
python -EsB integration/paired.py "$p4" "$matrix4" "$space/catalog" --groups B D --views desktop touch --cases $changed
python3 -EsB integration/rollup.py "$p4" "$matrix4" "$inc4/catalog.jsonl" "$space/catalog" \
  --groups B D --cases $changed --engines chromium --views desktop touch
```

## 保留历史任务的首次结果

`archive_results.py` 在只读、断网的前端检出中调用固定版本的 FE13 校验程序，按矩阵核对网页、Python 和输入来源，依次核对每次任务选择、日志摘要、浏览器和历史断言。输入目录按实际时间逐一指定，不能依靠随机目录名排序。首轮要求 2,556 个唯一任务。只读试验可用 `--partial`，不得输出到联调检出。

```bash
g=A
first="${first:?填入 A 的首轮私有输出目录，须含 finished.json}"
mkdir "$space/audit-$g"
python -EsB integration/archive_results.py "$pins" "$matrix" "$repo" "$space/first-$g" "$g" \
  "$first" --retry-dir "$space/audit-$g"
retry="$space/audit-$g/retry-$g.txt"
if test -s "$retry"
then
  python -EsB integration/archive_lab.py "$pins" "$matrix" "$repo" "$g" --jobs 2 --jobs-file "$retry" || echo '保留复验未通过记录'
fi
```

复验归档时换新输出目录和 `--retry-dir`，在首轮目录后顺序追加明确的复验目录。对 B 分别运行。历史程序有过一次失败即保留非零状态，最新仍失败的任务单独列出。失败任务的 `affected` 仅供排查，成功任务的 `labels` 保留原生校验、浏览器断言、模拟条件、间接标签等分类，均不自动判定功能通过。归档排除现场路径、请求、异常、文本和原始日志。

## 历史拒绝与当前设置

保留未变的历史用例，另开目录检查当前服务。后者对每份输入测试脚本校验固定摘要，只在私有夹具选择已经存在的提交成功及重读断言。业务脚本、响应、服务身份和等待时限均保留。以下输出引用各自目录，重放须使用空目录，预计首次有失败。各批次示例均可用相同批次、矩阵和选择参数调用 `rollup.py` 导出。仅首次与复验可分别比较，不相互覆盖。

```bash
old='order-settings appearance-settings'
current='current-archives-pins current-archives-copy current-order-settings current-appearance-settings'
python -EsB integration/paired.py "$pins" "$matrix" "$space/legacy-settings" \
  --groups A B C D --views desktop touch --cases $old || echo '核对旧预期'
python3 -EsB integration/rollup.py "$pins" "$matrix" "$space/settings-legacy.jsonl" "$space/legacy-settings" \
  --groups A B C D --views desktop touch --cases $old --engines chromium
python -EsB integration/paired.py "$pins" "$matrix" "$space/current-settings" \
  --groups C D --views desktop touch --cases $current --engines chromium firefox webkit
python3 -EsB integration/rollup.py "$pins" "$matrix" "$space/settings-current.jsonl" "$space/current-settings" \
  --groups C D --views desktop touch --cases $current --engines chromium firefox webkit
```

## 个人状态、失败保护与中断复验

按 001 固定版本分别运行 C 和 D。传入的根目录必须是新的私有目录。程序无网络，仅对自己创建的临时导入进程模拟中断，原始输出留在临时区。全套共 14 个独立实例，任何退出异常均保留编号与退出码。禁止转用实际用户的数据库。

```bash
python -EsB integration/personal_lab.py "$pins" "$matrix" "$space/personal" "$space/personal.json"
```

## 005 增量

按相同方式准备 005 的 B、D、单独的 FE 检出及其测试日志。下列函数给每组实验各建一份新目录。预期首次草稿和历史原生预期可能非零，仍完整核对每份回执。手工选定的 `current-return-*` 保留配置夹具的零目标查询预期，`current-release-*` 使用 H099/H100 的确切调用序列。脚本按摘要限定在隔离副本，后者给 Python 也增加相同的顺序校验。未调用任何真实环境。

```bash
p5=integration/batches/005.json
matrix5="$space/build5"
inc5="$space/results5"
python3 -EsB integration/frontend_checks.py "$p5" "$fe5" "$space/python5.log" "$inc5/python.json"
run_incremental_pair() {
  local output="$1"
  shift
  python -EsB integration/paired.py "$p5" "$matrix5" "$space/probes-$output" "$@" || echo "保留 $output 非零结果"
  python3 -EsB integration/rollup.py "$p5" "$matrix5" "$inc5/$output.jsonl" "$space/probes-$output" "$@"
}
run_incremental_pair preference --groups B D --views desktop touch --engines chromium \
  --cases preference-timeout draft availability-expired availability-forbidden availability-missing availability-partial availability-hidden
run_incremental_pair preference-other --groups D B --views desktop touch --engines firefox webkit --cases preference-timeout
run_incremental_pair draft-recheck --groups B D --views touch --engines chromium firefox webkit --cases draft
run_incremental_pair return --groups B --views desktop touch --engines chromium --cases return-now return-retry
run_incremental_pair return-strict --groups D --views desktop touch --engines chromium --cases current-return-now current-return-retry
run_incremental_pair return-trace --groups D B --views desktop touch --engines chromium --cases current-release-now current-release-retry
python -EsB integration/portable_web.py "$pins" "$matrix" "$p5" "$matrix5" "$space/portable" "$inc5/portable.json"
```

最后一步从 001 的 A 切到 005 的 B，只更改私有资源副本。前序和当前资源均须核对，主线输入必须相同。只在回环模拟 HTTP 和事件服务里验证旧页面与新页面，不调用发布或部署入口。

## 事件与终端

仍采用 001 的私有目录和锁定依赖。下列命令复用上文的 `service_lab`，目录只用一次。服务程序在合成目标上分别测主线 Python 和指定的 Rust 单文件。D 组使用 `--pair D`，服务归档命令也传 `--pair D`。

```bash
python -EsB integration/paired.py "$pins" "$matrix" "$space/events" --groups A B C D \
  --cases events --engines chromium firefox webkit --views desktop touch
python3 -EsB integration/rollup.py "$pins" "$matrix" "$space/events.jsonl" "$space/events" --groups A B C D \
  --cases events --engines chromium firefox webkit --views desktop touch
for engine in firefox webkit
do
  service_lab "C-$engine" --pair C --engine "$engine" --jobs 1 --suite terminal_browser \
    --suite workspace_presence || echo '保留两项原始结果'
done
```

下例对应本次 C 的失败与复查顺序。重放时只传本次确有的复查项，原样复跑不能改为诊断用例。Firefox 检查构造的输入，WebKit 在保留原等待结果的同时继续观测旧桥接是否关闭。仅允许固定摘要的启动脚本。任何失败组须保留首次记录。

```bash
service_lab C-paste --engine firefox --synthetic-paste --suite terminal_browser --jobs 1
service_lab C-repeat --engine webkit --suite terminal_browser --jobs 1 || echo '保留替换失败'
for i in 1 2
do
  service_lab C-close-$i --engine webkit --observe-close --suite terminal_browser --jobs 1
done
python3 -EsB integration/channel_results.py "$pins" "$matrix" "$space/service-C.json" "$space/channels-C.json" \
  --group C --logs "$space/first/captures" "$space/remaining/captures" \
  --firefox "$space/C-firefox" --webkit "$space/C-webkit" --paste "$space/C-paste" \
  --webkit-repeat "$space/C-repeat" --webkit-close "$space/C-close-1" --webkit-close "$space/C-close-2"
```


## 扩展场景与回环检查

同批 001，定义可复用的场景清单。命令保留原退出码证据。脚本默认增加 clients。部分检查预期失败，汇总仍要求每个组合均有记录。

```bash
expanded='creation-paths creation-targets creation-receipts creation-followup creation-directories
activity-history activity-earlier activity-outputs catalog-round catalog-recovery
catalog-manage catalog-review catalog-inspection panels-context panels-forms
goal-mode goal-lifecycle goal-receipt goal-quiet goal-usage
goal-launch goal-switch goal-adopt-default goal-adopt-paused goal-adopt-start
goal-attachment goal-unbound tool-workspace tool-connection task-views-entries
task-views-navigation task-views-parent task-views-child task-views-follow task-views-start
task-views-steer interaction-mcp interaction-writeStdin interaction-topics interaction-popup
interaction-inline pending-stack pending-dismissal capability-activity capability-children
capability-receipts-distinct registry-account registry-links registry-invitations registry-administration
registry-members registry-recovery registry-deadline registry-invite-delivery registry-recovery-delivery
registry-link-entry delivery-shortcuts-enter delivery-shortcuts-control delivery-shortcuts-meta delivery-shortcuts-alt
delivery-echo-before delivery-echo-after delivery-echo-lost delivery-echo-text delivery-echo-many
delivery-echo-other delivery-echo-unknown delivery-retry-pointer delivery-retry-enter delivery-retry-replaced
delivery-retry-updated delivery-scope-revision delivery-scope-binding delivery-scope-permission delivery-scope-session
delivery-scope-epoch preflight'
run_matrix_probe() {
  local label="$1"
  shift
  python -EsB integration/paired.py "$pins" "$matrix" "$space/$label" "$@" || echo "保留 $label 原始结果"
  python3 -EsB integration/rollup.py "$pins" "$matrix" "$space/$label.jsonl" "$space/$label" "$@"
}
run_matrix_probe extended --groups A D B C --cases $expanded --engines chromium --views desktop
run_matrix_probe cycles-ui --groups A B C D --cases trace-activity-history trace-activity-earlier \
  --engines chromium --views desktop touch
```

回环诊断只在固定摘要的测试副本中为旧断言增加可见行数、按钮和错误提示观察，不改游标或服务响应。不能与原用例在同一测试目录混合运行。

### 同批专项与复验

在运行目录外保存每次结果。下列命令复用 `run_matrix_probe`，按各自新目录调用。原版文字检查锁定三个用例的源摘要，只在 A、C 的单独目录启用。Chrome 内核的条件诊断对原有布尔表达式逐项定位，不改变等待时间。

```bash
core_others='focus order appearance menus stages report
limits revision queue delivery coalesced history
search batch selection detached uploads receipts
prompts-current plan-order timeout competition denied'
run_matrix_probe other --groups A B C D --cases $core_others --engines firefox webkit --views desktop touch
run_matrix_probe cycles --groups C B D A --cases creation-paths activity-history activity-earlier interaction-popup \
  --engines chromium firefox webkit --views desktop touch
run_matrix_probe retention --groups A B C D --cases retention archives-pins archives-copy \
  --engines chromium firefox webkit --views desktop touch
run_matrix_probe registry-other --groups A B C D --cases registry-account registry-links registry-invitations registry-administration registry-members registry-recovery registry-deadline registry-invite-delivery registry-recovery-delivery registry-link-entry \
  --engines firefox webkit --views desktop
run_matrix_probe auth-reference --groups A C --cases registry-reference-invitations registry-reference-recovery registry-reference-deadline \
  --engines chromium firefox webkit --views desktop
detail='goal-usage task-views-start pending-dismissal'
python -EsB integration/paired.py "$pins" "$matrix" "$space/goal-clauses" --groups A C B D --cases $detail \
  --engines chromium --views desktop --explain || echo '保留首次未满足条件'
python3 -EsB integration/rollup.py "$pins" "$matrix" "$space/goal-clauses.jsonl" "$space/goal-clauses" \
  --groups A C B D --cases $detail --engines chromium --views desktop
run_matrix_probe recheck-resize --groups A --cases uploads --engines webkit --views desktop touch
run_matrix_probe recheck-retention --groups A --cases retention --engines webkit --views touch
run_matrix_probe recheck-pins --groups B --cases archives-pins --engines firefox webkit --views touch
run_matrix_probe recheck-forms --groups C --cases panels-forms --engines chromium --views desktop
run_matrix_probe recheck-catalog --groups D --cases catalog-round --engines firefox --views touch
```

## 主线原版独立构建

在具备构建依赖的环境中，仅使用单独干净的主线检出。此处输出只留本地。原版测试前版使用主线文档中已知可打包的祖先提交。首次下载构建依赖和依赖审计需要可用的普通构建环境，服务演练在隔离环境执行。

```bash
original="$space/original"
revision=$(python3 -EsB -c 'import json,sys;print(json.load(open(sys.argv[1]))["main"])' "$pins")
previous=91a7096a5f8d24a3277621ad53b84c1f2bfaa533
git clone --no-hardlinks --no-checkout . "$original"
(
  cd "$original"
  git checkout --detach "$revision"
  sha256sum -c devtool.sha256
  ./devtool config set -b config-origin-backend-origin-frontend
  OUT=.local/exports/candidate-01 PORTABLE_BASELINE="$previous" RC_ONLINE_AUDIT=1 ./devtool build package --jobs 3
  git archive --format=tar.gz --prefix="codex-rc-$revision/" -o "$space/original.tar.gz" "$revision"
)
python3 -EsB integration/original_release.py "$pins" "$original" "$original/.local/exports/candidate-01" \
  "$previous" "$space/original.tar.gz" "$space/original-package.json"
```

## Rust 历史任务

沿用 001 的独立、干净、分离 HEAD 的前端副本 `repo` 和锁定 Python 环境。浏览器独立工程与四组真实应用测试分开记录。

```bash
python -EsB integration/web_lab.py "$pins" "$matrix" "$space/b-other" B --jobs operations workspace --engines firefox webkit
python3 -EsB integration/engineering.py "$pins" "$space/verified.json" B "$space/other-B.json" --web "$space/b-other"
for g in C D
do
  python -EsB integration/rust_archive.py "$pins" "$matrix" "$repo" "$g" --prepare
  python -EsB integration/rust_archive.py "$pins" "$matrix" "$repo" "$g" --jobs 2 || echo "保留 $g 全部原始结果"
done
```

固定的 302 个测试入口合计 761 种 Rust 输入，分别运行三个内核。Rust 单文件与相应 Web 构建绑定。工具内部按 A、B 选择网页源码，实际服务均为固定 Rust 单文件，运行身份由 C、D 回执确定。任务列表取历史归档，不能传入额外脚本、服务或运行地址。服务、临时用户和模拟目标在隔离的回环环境运行。仅在独立临时目录保存原始输出。

```bash
g=C
first="${first:?选择本次输出的 rust-replay-C- 目录，内有 finished.json}"
python -EsB integration/rust_archive_results.py "$pins" "$matrix" "$repo" "$space/initial-$g" "$g" \
  "$first" --retry-dir "$space/pending"
```

完整首轮须含 2,283 个唯一任务。另行复验可以将首轮未通过的明确任务名逐行列在私有目录，向 `rust_archive.py` 传入 `--jobs-file`，核对时在首轮目录后按时间追加新目录，并另选输出和待复查目录。D 组同理。仅限私有试验的 `--partial` 不得输出到联调仓库。初次试跑可用重复的 `--pilot` 单独保存在摘要，不能覆盖或补足全量首轮。

旧脚本有些断言服务不具备某项能力。吻合最新历史断言仅记为观察完成。历史上的拒绝、占位和模拟成功不能用来证明新版业务通过。失败用例保留关联范围，未执行到的断言不计入覆盖。

## 提示词及匿名状态补查

沿用前述 `run_matrix_probe`。每条命令各建一个私有目录。仅在摘要匹配的临时验收脚本内添加观察，保持原页面与服务。每次只带一种观察和自动添加的双端接入检查。

```bash
run_matrix_probe prompt-reopen --groups A B C D --cases prompt-reopen --engines chromium --views desktop touch
for scenario in prompt-review prompt-both
do
  run_matrix_probe "$scenario" --groups A C --cases "$scenario" --engines chromium --views desktop touch
done
run_matrix_probe prompt-again --groups A --cases prompt-both --engines chromium --views touch
run_matrix_probe prompt-initial --groups A --cases prompt-initial --engines chromium firefox webkit --views desktop touch
run_matrix_probe prompt-server --groups A B C D --cases prompt-server --engines chromium --views touch
run_matrix_probe auth-unavailable --groups A B C D --cases registry-links-unavailable --engines chromium --views desktop
```

`prompt-initial` 于首个 GET 响应出现时立刻读取并核对正文。`prompt-server` 在首次 GET 原样递交之前记录实际服务回复，检查修订 0 和空库，不重试、不跟随重定向，不修改 PUT 或冲突后的读取。两种时序分开记录。`registry-links-unavailable` 先核对真实匿名响应，再给页面首读返回 429。原先的必需字段省略场景仍单独运行。

## 核对 Python 用例

```bash
python3 -EsB integration/unit_index.py "$pins" docs/acceptance/001 "$space/unit-index"
python -EsB integration/reference_cases.py "$pins" "$matrix" "$space/reference-Y" "$space/reference-Y.json"
```

第一步核对 104 个模块各自的执行和跳过列表摘要，独立索引历史 U、Y 和主线变更。第二步在隔离依赖环境取锁定的前端独立脚本，逐条点名 Y001～019，分别搭配 A、B 两组已验证的网页。输出保留每条状态、日志摘要和构建编号，正文只在私有目录。

## 独立维护与队列

```bash
python -EsB integration/maintenance.py "$pins" "$matrix" "$space/local-cli" "$space/maintenance.json"
```

使用同一锁定环境。复核四组程序和输出参数，逐组使用全新的空目录。另以独立进程重放主线 `PlanHistory`、`Notifications` 的短队列检查，禁止外部网络，受控替换写入和通知投递。日志留在私有区。

## 空白会话

```bash
run_matrix_probe blank-001 --groups A D B C --cases blank-immediate blank-rendered --engines chromium --views desktop touch
run_matrix_probe blank-other-001 --groups C B D A --cases blank-immediate blank-rendered --engines firefox webkit --views desktop touch
run_matrix_probe blank-B-original --groups B --cases blank-immediate blank-rendered --engines webkit --views desktop touch
run_matrix_probe blank-ACD-repeat --groups A C D --cases blank-immediate blank-rendered --engines webkit --views desktop touch
(
  pins=integration/batches/005.json
  matrix="$space/matrix-005"
  run_matrix_probe blank-current --groups B D --cases blank-immediate blank-rendered --engines webkit --views desktop touch
)
```

页面分别在确认首条写入或另外确认首条消息已显示后刷新。前端原始脚本仅提供 Python 启动。C、D 只在锁定摘要的测试副本中要求指定 Rust 单文件并核实服务身份，保留原生观察顺序、数量、内容、前端行为和失败条件。回执按页面与原生检查分别核对，禁止用任一半替代另一半。

## 计划写入器的 Rust 方法测试

```bash
python3 -EsB integration/queue_lab.py "$pins" "$matrix" "$space/queue-lab" "$space/queue-lab.json"
```

要求本机已有指定摘要的禁网 Rust 构建镜像。独立测试目录从固定提交读取三段连续源码，生成一个单独的 Cargo 测试目标，使用原分支的容器验证入口。锁定原始文件、容器脚本及镜像，记录测试夹具、源码片段及本次日志摘要。原产品目录、工作树和四组单文件不参与写入。

## 触摸补测及增量复查

沿用前文的 `expanded` 和 `run_matrix_probe`。排除已按三内核运行的场景、账号自选视口场景，共剩 63 个输入。

```bash
more_cases=$(printf '%s\n' $expanded | grep -Ev '^(creation-paths|activity-history|activity-earlier|interaction-popup|registry-.*)$')
run_matrix_probe ext-touch --groups C B D A --cases $more_cases --engines chromium --views touch
for engine in firefox webkit
do
  run_matrix_probe "ext-$engine" --groups A B C D --cases $more_cases --engines "$engine" --views desktop touch
done
run_matrix_probe ext-firefox-recheck --groups D --cases catalog-round --engines firefox --views touch
run_matrix_probe touch-reread-D --groups D --cases creation-receipts catalog-round --engines chromium firefox webkit --views touch
pins=integration/batches/005.json
matrix="$space/matrix-005"
run_matrix_probe current-reread-BD --groups D B --cases creation-receipts catalog-round --engines chromium firefox webkit --views desktop touch
```

后面的独立初版测试应切回各自的固定版本和路径。

## 各组按编号的证据索引

四组独立生成。须在本批的场景回执和对应组的完整归档输出已经核对之后执行。例中先输出到新的私有目录。

```bash
pins=integration/batches/001.json
for g in A B C D
do
  python3 -EsB integration/observations.py "$pins" docs/acceptance/001 docs/comparison/001 "$space/observations-$g" "$g"
done
```

- `results.json` 记录提交、构建、所有输入和表格摘要。不同批次另行登记。正式轮读取相应组的 `archive-组名/summary.json` 和 `jobs.jsonl`，检查首轮齐全、重放来自前一次失败、逐次记录及最终未通过清单一致。
- `interactions.tsv` 的“联调观察”“联调中止标签”指同目录 `scenarios.tsv` 的物理行，表头为第一行。后者只能定位，脚本可能停在上一条已通过的检查标签处。`scenarios.tsv` 再指向联调回执文件和原行号。只有通过该整场检查且有对应标识时才列入联调观察。
- “归档检查”“条件或负例”“归档间接”“归档首轮失败关联”“归档末轮失败关联”指对应组 `jobs.jsonl` 的物理行。按任务取末次观测。末次完成后重查真实断言、原生检查或 Python 检查标签，另列含受控条件、触发或负面文字的同类标签。派生、调度和仅负例标题等只作间接关联。两列失败只列历史预期涉及的编号，停止时未必执行到该步骤。原始失败即使复验完成仍单列。
- `features.tsv` 保留全部 F，包括没有直接 W 的项目。按唯一生效 W 统计，跨域不能相加。“Python参考”“Python跳过”“历史标识”指 [Python 用例表](../docs/comparison/001/units/python.tsv)的物理行。C/D 仍须独立核对 Rust 证据。
- “浏览器依据”仅描述索引内是否有局部观测。“部分验证”表示现行场景或归档断言提供了一部分可追查证据。“未测试”表示这些字段内没有这样的证据，可能已有间接标签、独立服务用例或未走完的失败输入。另查问题单和分组结果判断实际差距。没有自动判为产品已通过的规则。
- `--partial --archive` 只用于私有目录的小样本验证，不能在仓库内生成正式结果。

## 服务方法与模型目录

在锁定的 Python 3.13 隔离环境中运行。保留两个输出及退出状态。每个程序分别输出同一批次的结构化计数。测试条件未达到时返回非零，夹具不完整时拒绝发布完整报告。

```bash
pins=integration/batches/001.json
matrix="$space/build"
python -EsB integration/reference_lab.py "$pins" "$matrix" "$space/direct" "$space/direct.json" || echo "核对 17 项主线结果"
python -EsB integration/models_lab.py "$pins" "$matrix" "$space/models" "$space/models.json" || echo "核对四组模型目录"
```

主线方法和 ASGI 检查从固定提交提取 backend 与 tests。模型目录检查从已核对的四组各取一个单文件，每个输入独立使用只读程序、临时目录、回环服务与合成目标。两类检查均在隔离进程和网络空间运行。原始回执不得对外提交。

## 001 浏览器历史断言

使用上面 [A/B 历史任务](#ab-历史任务)的分离检出、锁定前端版本和四组构建。需要安装好浏览器、Node 和 bwrap 的无特权 Linux 环境。从当前私有虚拟环境启动。测试目录单独准备，不与服务归档混用。每轮的来源、构建资源及 FE13 历史清单摘要都要相符。215 个测试文件按包含关系分 20 组，文件名互为子串的保留在同一组。每组仅一个作业，在独立网络及只读输入上按原条件和追加断言运行，页面使用本地模拟。

```bash
for g in A B
do
  python -EsB integration/history_lab.py "$pins" "$matrix" "$repo" "$g" --prepare
  for browser in chromium firefox webkit
  do
    for pass in first repeat units
    do
      python -EsB integration/history_lab.py "$pins" "$matrix" "$repo" "$g" \
        --engine "$browser" --label "$pass" || echo "核对 $g $browser $pass 首个失败位置和完整性"
    done
  done
  python -EsB integration/history_results.py "$pins" "$matrix" "$repo" "$space/ui-$g" "$g" --through units
done
```

- `first` 运行全部文件。对非零退出组，`repeat` 按相同输入完整重跑，`units` 再拆到独立文件或互相包含的小组，包含首轮组内的所有文件。首轮完整后按其退出码固定后两轮的范围。启动或回执错误应先核实原因再运行下一轮。不可把重跑、分拆的断言加到首轮的通过数中。
- `history_results.py` 调用固定检出的 FE13 核验工具重读整套证据，复核测试来源、选中文件、TAP 计数、断言落点、重放配对和最终资源。正式输出必须包含已生成的所有轮次。单独审核在途记录加 `--partial`，只允许输出至仓库外。
- 007 的同名命令使用 007 的清单、矩阵、前端检出和新输出目录。先按本批运行号、资源摘要和主线来源核验，再用 001 的同版 W 与替换终点确定 7,152 条生效编号。跨批复用限于定义。三种浏览器和 Node 各生成一份逐项观察，均只读取本批私有回执。`summary.json` 的 `mapping` 记录定义的来源。
- `attempts.jsonl` 的物理行号是测试组引用，`parent` 指首轮。仅提交计数、来源摘要、受限的断言位置与结果，保留跳过及失败。仅整组完成且有可用计数的回执进入有效组。`interactions.tsv` 按 7,152 条生效 W 及三内核和 Node 分列。直接组是有效组的子集。间接命中、只有失败或跳过组的命中、只有接口触发都不能代替直接证据。浏览器中运行的模拟场景与真实后端运行分开判读。

## 计划等待、排序与写入回执

沿用 001 虚拟环境、四组产物和全新私有目录。下列每个命令单独保存结果，原脚本遇到旧预期或报错时仍保留。按[回执校验](#校验实测回执)传同一批组别、场景、内核及视口给 `rollup.py`，分内核启动时把目录一并传入。客户端先导由驱动自动加入。

```bash
run_isolated_pair() {
  local output="$1"
  shift
  python -EsB integration/paired.py "$pins" "$matrix" "$space/$output" "$@"
}
pairs=(--groups A B C D --engines chromium firefox webkit --views desktop touch)
run_isolated_pair initial-wait "${pairs[@]}" --cases initial-wait
run_isolated_pair ranks "${pairs[@]}" --cases ranks-slots ranks-session ranks-receipt ranks-seen ranks-temporary
run_isolated_pair ranks-c-recheck --groups C --engines chromium firefox webkit --views desktop touch --cases ranks-session ranks-receipt
run_isolated_pair ranks-explain "${pairs[@]}" --explain --cases ranks-session ranks-receipt
run_isolated_pair ranks-retired --groups C D --engines chromium firefox webkit --views desktop touch --cases ranks-retired
for probe in ranks-gesture ranks-point ranks-live ranks-sync ranks-confirm
do
  run_isolated_pair "$probe" --groups A B C D --engines chromium --views touch --cases "$probe"
done
run_isolated_pair ranks-reads --groups A B C D --engines chromium firefox --views desktop --cases ranks-reads
run_isolated_pair writes "${pairs[@]}" --cases writes-button writes-enter writes-malformed writes-batch
run_isolated_pair upload-serial "${pairs[@]}" --cases writes-serial-button writes-serial-enter
```

- `initial-wait` 使用同版的方案生成、修订与转普通模式请求，在尚未返回首次阶段清单时真实等待 60 秒。核实同一轮设备 GET、计划标识、三次原生发送和迟到清单。原有追加、结束和乱序场景分别保留。
- `current_order.py` 只在临时副本选取成功提交、相同回读、未重放和原生读取断言。临时目标切换分为同连接代次获得正式偏好、旧代次失效两次独立试验。后者额外核对目标错误码及未消失的另一目标顺序。旧断言、诊断、核对当前坐标及按请求配对的回读均独立存证。
- `--explain` 只为现有布尔表达式标记首个未满足条件。`ranks-gesture` 记录预期、发出和保存的相对排列。`ranks-point` 在长按后量取行框，仍用旧落点。`ranks-live` 使用新行框中的同一比例。`ranks-sync` 增加各目标的请求数、响应数和修订号。`ranks-confirm` 只接受实际排序提交之后发起的请求对应的响应，原相等检查和时限不变。该观测使用自己的标签。`ranks-reads` 记录页面收到异常副本后各目标的偏好请求数和比较结果。
- `current_receipts.py` 保留 H053 后的五笔原生归档及六次 H054 检查，另校验 H101 成功上传后的字节、浏览器错误回执和消息发送。串行变体先要求 H086 正常附加、可串行发送并提供输入版本，再检查 H096。服务端身份、原生调用和文件检查沿用同一套夹具。

## 新版服务及协议复核

沿用[服务对照](#服务对照)的环境及 `service_lab` 函数，切换到独立的 D 组产物。按实测决定是否需要复验，不能人为制造本轮的失败。每轮使用新目录。以下 Bash 命令复述首轮和本次实际复验的组合。

```bash
for part in first socket containers remaining
do
  service_lab "d-$part" --pair D --group "$part" --jobs 1 || echo "核对 D $part 逐项记录"
done
service_lab D-late-recheck --pair D --suite late --jobs 1
service_lab D-appearance-recheck --pair D --suite appearance_browser --jobs 1 || echo '保留选择器失败'
service_lab D-appearance-adapt --pair D --suite appearance_browser --jobs 1 --adapt
service_lab D-info-adapt --pair D --suite package_info --jobs 1 --adapt
service_lab d-package-demo --pair D --suite platform_package --jobs 1 --adapt
python3 -EsB integration/service_results.py integration/batches/001.json "$matrix" "$space/service-D.json" --pair D \
  --initial "$space/d-first/captures" "$space/d-first/result.log" \
  --initial "$space/d-socket/captures" "$space/d-socket/result.log" \
  --initial "$space/d-containers/captures" "$space/d-containers/result.log" \
  --initial "$space/d-remaining/captures" "$space/d-remaining/result.log" \
  --repeat "$space/D-late-recheck/captures" "$space/D-late-recheck/result.log" \
  --repeat "$space/D-appearance-recheck/captures" "$space/D-appearance-recheck/result.log" \
  --adapted "$space/d-package-demo/captures" "$space/d-package-demo/result.log" \
  --adapted "$space/D-appearance-adapt/captures" "$space/D-appearance-adapt/result.log" \
  --adapted "$space/D-info-adapt/captures" "$space/D-info-adapt/result.log"
for engine in firefox webkit
do
  service_lab "D-$engine" --pair D --engine "$engine" --jobs 1 --suite terminal_browser \
    --suite workspace_presence || echo '保留首次失败'
done
service_lab D-paste --pair D --engine firefox --synthetic-paste --suite terminal_browser --jobs 1
python3 -EsB integration/channel_results.py "$pins" "$matrix" "$space/service-D.json" "$space/channels-D.json" \
  --group D --logs "$space/d-remaining/captures" "$space/d-first/captures" \
  --firefox "$space/D-firefox" --webkit "$space/D-webkit" --paste "$space/D-paste"
```

下列命令只读本次已经公开的 001 结果，输出到新目录。重放产生的新构建号须另做全套同批核验，不能混入 001 的文件。

```bash
python3 -EsB integration/protocols.py "$pins" docs/acceptance/001 docs/comparison/001 "$space/protocols"
```

## 006 后端增量

使用[006 固定清单](batches/006.json)。先按同一主线的装配方法准备空目录和已核对的依赖缓存，分别运行两个配置。在联调仓库根目录执行，`space` 为新的私有目录。

```bash
pins=$PWD/integration/batches/006.json
matrix=$space/matrix-006
python3 -EsB integration/batch.py prepare "$pins" "$matrix"
(
  cd "$matrix"
  sha256sum -c devtool.sha256
  ./devtool --version
  ./devtool build test-integration -b config-rust-backend-origin-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-rust-frontend --jobs 4
)
python3 -EsB integration/increment.py "$pins" "$matrix" "$space/increment-006" CD
```

服务短测沿用[独立服务流程](#服务对照)并传入此处的两个变量。分别传入 `--pair C`、`--pair D`，各组依次选择 `--group first`、`socket`、`containers`、`remaining`，每次新目录，`--jobs 1`。常规重放直接携带同版基线证明，不人为复现首轮缺失。BASE-07 新增采集输入的审核仅供本服务短测，其他工具仍各自锁定原始版本。原生使用更新后的设置、排序及 HTTP 断言。只有两种明确限定的包来源检查允许在独立重试中验证分离的 Web 和后端提交，不能放宽发布单源约束。

## 目标编辑与目录发现复查

用[成对重放命令](#计划等待排序与写入回执)定义的 `run_isolated_pair`，每次独立输出目录。与[回执校验](#校验实测回执)使用同批次的固定来源、同组别、同内核和同视口。传给 `rollup.py` 的分片合计必须恰好覆盖所指定的输入，每个分片都自动带双端先导。以下 Bash 命令为 001 的组合。006 只使用 C、D 及明确标注的复验子集。

```bash
views=(--views desktop touch)
engines=(--engines chromium firefox webkit)
all_pairs=(--groups A B C D)
run_isolated_pair goals "${all_pairs[@]}" "${engines[@]}" "${views[@]}" \
  --cases goalcheck-manual goalcheck-proposal goalcheck-preflight goalcheck-permission
run_isolated_pair goals-recheck --groups D --engines chromium "${views[@]}" --cases goalcheck-preflight
run_isolated_pair goals-trace "${all_pairs[@]}" --engines chromium --views desktop --cases goalcheck-trace
run_isolated_pair goals-transport --groups C D --engines chromium "${views[@]}" --cases goalcheck-transport
run_isolated_pair goals-dismiss --groups B D "${engines[@]}" "${views[@]}" --cases goalcheck-dismissed
run_isolated_pair discovery "${all_pairs[@]}" --engines chromium "${views[@]}" --cases catalog-watch catalog-backoff
```

- [目标限制](current_goals.py)核对真实的 H088、控制、操作和设备响应，以及原生调用和事件顺序。编辑与预检各自只允许一次、三次原生目标读取。管理资格在浏览器中变化与模式修订缺失分开。新版关闭观察仅验证自身标签，不替换 W19-274。预检诊断只在原等待报错后记数，继续抛出原错误。前八个计数按路由选中、服务响应码、完成交付调用、控制响应、同一请求响应、操作响应、设备响应和按钮操作排列。传输诊断另列控制失败数、匹配请求失败数、其中取消数、退出 Plan 提示是否可见及目标意图编号数。
- [目录发现](current_catalog.py)把当前断言写入独立的临时入口。保留旧副本、真实等待和原生调用核对。旧入口在 006 用 `--groups C D --engines chromium --views desktop --cases legacy-discovery-watch legacy-discovery-backoff`。新入口 006 各内核两种视口，目录退避场景有六次受控异常和两次手动刷新。新入口不把连接还在、首次离线或缩短原生序列算作通过。

```bash
python3 -EsB -m unittest discover -s integration -p 'test_current_*.py'
```

### C、D 增量的工程回执

按原有 [Devtool 完整工程与独立重试](#校验实测回执)流程，保存每组独立的原始工程目录及命令输出。主机缺少可独立核定的审计材料时，限于已到达审计步骤且仅缺该材料的情况使用 `--incomplete-audit`。此前中断的用例必须按实际情况附带原失败类型和后端续测目录。以下示例假设两个完整工程均直接到达审计。

```bash
pair="$space/increment-006"
for group in C D
do
  python3 -EsB integration/engineering.py "$pins" "$pair/increment.json" "$group" \
    "$pair/engineering-$group.json" --engineering "$space/engineering-$group" --incomplete-audit
done
python3 -EsB integration/quality_results.py "$pins" "$pair/increment.json" "$pair/quality.json" \
  --logs "$space/engineering-C.log" "$space/engineering-D.log" \
  --rust-pair "$space/engineering-C.log" "$space/engineering-D.log"
```

`--logs` 按 C、D 各提供一份完整工程日志。`--rust-pair` 按同一顺序提供包含 Cargo 结果的日志，每个独立后端续测日志紧随对应完整工程日志。校验构建号、产物、预算、测试名集合与显式忽略项。报告保留 `incremental`，仅覆盖已到达的步骤。默认四组命令仍要求 A/B/C/D 齐全。

## 按浏览器输入对照各组

在已有逐场结果的基础上，将一个批次的每个来源文件分别按场景、内核和视口排列。输出目录应尚未存在。每批只读自己的矩阵和回执。四组和增量的列定义一致。在联调仓库根目录执行以下命令。

```bash
batch=001
python3 -EsB integration/browser_matrix.py "integration/batches/$batch.json" \
  "docs/acceptance/$batch" "$space/pairs-$batch"
```

[001 读表示例](../docs/comparison/001/pairs/README.md)。只读目录顶层已导出的浏览器 JSONL，排除非浏览器信号样本。每个来源的组、场景、内核和视口不允许重复。按真实运行号核对，缺组单列。保留先导、诊断、复验和首测的来源。旧预期可能与正式清单不一致，不将通过次数作为完整功能的验收结论。

## 目标详情、重接与冲突稿

原历史入口在 Rust 上仍有“无目标能力”或“无方案”的旧预期。联调用 [goal_flows.py](goal_flows.py) 在单次测试的临时副本选取已有的完整目标能力断言，保留原后端身份、页面、真实回执、响应顺序、读写范围和原生计数。按哈希核对历史驱动和公共依赖，发现变化先审核输入。只使用合成操作，不能指向外部服务。以下三类任务各开独立目录，沿用[运行函数](#计划等待排序与写入回执)。

```bash
flows="goalflow-events goalflow-manual goalflow-proposal goalflow-review goalflow-status goalflow-uncertain goalflow-reentry goalflow-early goalflow-synced goalflow-recovery goalflow-unchanged"
groups=(--groups A B C D)
for engine in chromium firefox webkit
do
  run_isolated_pair "flows-$engine" "${groups[@]}" --engines "$engine" --views desktop touch --cases $flows
done
run_isolated_pair guard "${groups[@]}" --engines chromium --views desktop \
  --cases goalinspect-early goalinspect-synced
run_isolated_pair retain "${groups[@]}" --engines chromium --views desktop \
  --cases goalretain-early goalretain-synced
```

- `goalflow` 经过 H088 的计划、目标两次核验，保留原 W 断言、明确操作、末尾设备和原生校验。重接时 `early` 表示目录未返回，`synced` 等到目录已反映接入后再继续。每个场景有独立合成实例。
- `goalinspect` 在 W19-282.reentry 原断言之后增加计数。按顺序记录目标详情读取数、冲突提示是否可见、输入框数、是否仍为改写值、提交按钮数、提交是否禁用、操作数、先前草稿入口数、目标窗口是否可见、原条件是否通过。原失败仍返回失败。
- `goalretain` 核对手工输入与原方案、重接前内容均不相同。若意外自动刷新并失去编辑，则确认新目标、旧稿入口和写入数，放行延后目录确认同一代次接入后再次核对。命中 `INT.goal.draft.gap` 即使所有夹具及原生数量符合复现要求也计入未通过。其余路径仍需主动刷新并核对只读冲突稿。
- 使用 `rollup.py` 分别按同一组合、引擎、视口与场景名导出。001 的 Chromium 首轮按 A/B 与 C/D 分目录，两组各自的触摸另起，因此每个组别、内核和视口在同一次聚合中只有一个先导。不同批次永远分别记录。

## 007 同批浏览器复验

[来源](../docs/acceptance/007/README.md)经 `batch.py verify` 核验后，使用 [joint.py](joint.py) 的 43 组固定输入。每个 `paired.py` 场景名只归入一组，184 种输入加每个适用页面组合的双设备先导。按适用范围预计 3,674 条主体或诊断、576 条先导。旧预期和诊断均保留，不能用输入数推算功能完成率。使用前文的 Linux 私有临时区及隔离虚拟环境。下面以先复查两处草稿丢失为例。

```bash
umask 077
pins=integration/batches/007.json
matrix="$space/matrix-007"
raw="$space/joint-007"
python3 -EsB integration/batch.py verify "$pins" "$matrix" > "$space/verified-007.json"
for group in A B C D
do
    code=0
    python -EsB integration/joint.py "$matrix" "$raw" draft-loss goal-input --group "$group" || code=$?
    printf '%s %s\n' "$group" "$code"
done
mkdir "$space/joint-reports"
python -EsB integration/joint.py "$matrix" "$raw" draft-loss goal-input --publish "$space/joint-reports"
```

每个目录只写一次。一次命令可指定多个适用的输入组，失败的业务断言不会停止独立检查，最后返回非零。若遇到来源或程序错误，先核对缺失的回执。汇总只接受对应批次和运行编号，复核原始报告、资源、范围及完整性，拒绝缺组、重复和改写。输入对应的四组、内核及视口由 `SUITES` 指定。加测另建目录。原始输出、浏览器状态和日志仅留在私有临时区。

H020 与 E00 订阅、H075 主动重连、服务退出分别使用 `restore_triggers_lab.py 007`、上文的 `rollback_lab.py` 及 `exit_lab.py`。007 的订阅检查另核对完整四组的 `docs/acceptance/007/matrix.json`。对 006 连接资料的历史回执按 `93f80fb9` 的验证器校验，新重放还绑定当前验证器和探针的摘要。

## 007 归档与独立交互覆盖

复用 [001 的 A/B 复核步骤](../docs/comparison/001/triage/web.md)和 [C/D 复核步骤](../docs/comparison/001/triage/README.md)。改用 `integration/batches/007.json`、`docs/acceptance/007` 和 007 私有输入。只使用同一批对应组的构建、日志、浏览器回执和原始任务。007 的交互脚本使用新断言位置。首轮缺少同类输入时，即使相邻诊断成功也保留原失败。

- 在 43 套首轮浏览器结果未齐时，`archive_triage.py` 和 `web_triage.py` 可用 `--partial-controls` 将复测筛选写入私有目录。此选项不放宽归档总数核对。`--partial` 专供私有试验归档。正式输出均不带这两个选项。
- 正式逐组核对先确认归档首轮 A/B 各 2,556 个、C/D 各 2,283 个唯一任务。复跑须能回指上一轮未通过的同名输入。三内核浏览器的 43 套首轮范围由 `joint.py` 固定，含双端先导的 A/B/C/D 输入分别为 1,069、1,045、1,072、1,064。附加回执进入 `additional.tsv`，不会补足首轮或更改统计。
- 下列命令[复用 001 定义列](../docs/comparison/007/README.md)，逐项检查两批主线、清单提交和目录树一致。007 不读取 001 的 Python 测试结论。单独的服务、迁移和 H100 专项仍另查实测报告。归档断言、条件命中、间接关联及未通过分别保留。

```bash
for g in A B C D
do
  python3 -EsB integration/observations.py integration/batches/007.json \
    docs/acceptance/007 docs/comparison/001 "$space/observations-007-$g" "$g"
done
```

## A 组按领域复核

[baseline_scope.py](baseline_scope.py) 从各批已经核验的公开回执重建 A 的浏览器与归档索引、Python 测试关联。与已提交的表、版本和摘要比对后，另读该批 A 三内核及 Node 的历史测试。检查每条直接关联是否来自本环境的有效组。要求已经发布同批 `runtime/A`、`ui/A` 和 `units`，不接收进行中的数据。

```bash
python3 -EsB integration/baseline_scope.py 001 --out "$space/scope-A-001"
python3 -EsB integration/baseline_scope.py 007 --lookup W19-282
python3 -EsB integration/baseline_scope.py 001 --lookup F21-044
```

- W 合计只取生效编号。按顺序先归入“联调或归档检查”，再按“归入条件或负例”“归入模拟直接”“归入Python参考”“无上述依据”归类，五列互斥。归档检查含有效的原生或 Python 检查标签。模拟直接含任一浏览器或 Node 的直接断言。失败输入、联调中止、模拟触发和间接标记均不算入这四类依据。其他各列可重叠，首败及末败列按关联编号去重。
- F 单列明确观察、关联 W 和参考 Python 用例。某项关联有观察不代表 F 全部条件满足。两张表中“无上述依据”均仅指这些索引，还应另查专项报告。两张表的同号领域含义可能不同。
- `--lookup` 的 `runtime` 引用分指本批 `runtime/A/scenarios.tsv`、`archive-A/jobs.jsonl`，`ui` 指本批 `ui/A/attempts.jsonl`，Python 参考指按本批工程重新核算且与 [001 表](../docs/comparison/001/units/python.tsv)摘要相同的行。旧 W 先查后继。命中数量不作产品通过率。

## A 组在途交互

[a_browser.py](a_browser.py) 为独立场景建立私有检出，核对 A 的来源、构建和 HTTPS 原件及编码副本。使用同批原版资源、Python 源码及合成 SSH 目标，在无外网的回环环境中运行。批号取 `001` 或 `007`，输出目录必须全新。默认 Chromium 桌面与模拟触摸。按下面示例扩展到三内核，复测按原始输入选择。

```bash
batch=001
python -EsB integration/upload_switch.py "$batch" "$space/matrix-$batch" "$space/upload-switch-$batch" \
  --engines chromium firefox webkit
python -EsB integration/upload_switch.py "$batch" "$space/matrix-$batch" "$space/upload-repeat-$batch" \
  --engines webkit --views touch
```

[上传切换](../docs/acceptance/001/upload-switch.md)每次使用新服务、目录及浏览器上下文。任何输入失败时命令退出非零，保留原始日志和去敏 `results.json`。同一 `case`、`engine` 和 `view` 的独立复验另存，不替换首轮。

[异步题未知结果](../docs/acceptance/001/answer-uncertain.md)需要两个浏览器上下文和合成原生目标。首次拒绝由合成目标产生。驱动单独检查同号重复和核对前的第二个操作，原版 HTTP 服务自行判定结果。

```bash
python -EsB integration/answer_uncertain.py "$batch" "$space/matrix-$batch" "$space/answer-$batch" \
  --engines chromium firefox webkit
```

[切换同号会话](../docs/acceptance/001/delivery-switch.md)分开检查写入前、服务已确认而页面待收时的切换。默认跑六个输入。单独复验可加 `--cases start-before steer-after interrupt-after`，用 `--views desktop` 或 `--views touch` 限制视口。每个选中组合独立创建两台合成目标。

```bash
python -EsB integration/delivery_switch.py "$batch" "$space/matrix-$batch" "$space/delivery-$batch" \
  --engines chromium firefox webkit
```

## 010 候选四组运行

按[同批四组](../docs/acceptance/010/README.md)从干净目录构建。使用 010 的四个完整提交和独立前端检出，私有浏览器环境与 007 相同。`candidate_series.py` 只登记已核对的完整矩阵和文件摘要。对照清单只复用未变化的主线定义，008、009 没有完整四组，不允许代入。

```bash
pins=integration/batches/010.json
matrix="$space/matrix-010"
repo="$space/fe010"
raw="$space/joint-010"
python3 -EsB integration/evidence.py "$pins" "$matrix" A B C D
for group in A B C D
do
    code=0
    python -EsB integration/joint.py "$matrix" "$raw" draft-loss goal-input --number 010 --group "$group" || code=$?
    printf '%s %s\n' "$group" "$code"
done
mkdir "$space/paired-010"
python -EsB integration/joint.py "$matrix" "$raw" draft-loss goal-input --number 010 --publish "$space/paired-010"
```

以上两个套件仅展示双端操作。正式回归遍历 `joint.SUITES` 的 43 套输入，按各自适用组合传参。缺组、漏输入或串用旧回执均不能发布。历史服务用原 `archive_lab.py` 和 `rust_archive.py`，每组准备一次后启动首轮。失败再用互不重复的选择清单重放。A、B 的工作台按原 `history_lab.py` 三轮执行。C、D 按以下形式核对首轮和所有复测，保留每次失败。

```bash
python -EsB integration/candidate_rust_archive.py audit "$pins" "$matrix" "$repo" "$out" "$group" \
  "$first" "${retests[@]}" --retry-dir "$retry"
python -EsB integration/candidate_rust_archive.py compare "$pins" "$evidence" "$dest" \
  --retry-dir "$retry" --with-python
```

`group` 为 C 或 D，`out` 为各自的空输出位置，`first` 与 `retests` 指向本组私有首测和各次重放。对比时使用含同批四组归档的 `evidence`，`dest` 为新目录。无障碍分版检查另用 `candidate_accessibility.py run`，两组完成后执行 `archive` 并提供同批 `--load`，保留通用负载与各自页面断言。

## 上传工作台控制读取

[INT-056](../docs/issues/INT-056.md)采用 B 组原成品、选定前端提交中的原始十个用例。观察器只写新建的隔离测试副本，原版 A/C 不使用该套断言。先准备 010 的工程 B 首轮 FE13 TAP。对 010、011 分别指定 `n`、`matrix` 与新的私有 `space`。每轮用已准备好的非特权虚拟环境。

```bash
python -EsB integration/upload_controls.py "$n" "$matrix" "$tap010" "$space/original"
python -EsB integration/upload_callers.py "$n" "$matrix" "$space/network"
python -EsB integration/upload_async_callers.py "$n" "$matrix" "$space/async"
python -EsB integration/upload_async_callers.py "$n" "$matrix" "$space/again"
python -EsB integration/upload_stack.py "$n" "$matrix" "$space/stack"
python -EsB integration/upload_callers_review.py "$n" "$matrix" "$space/network" "$space/async" "$space/again" "$space/stack" "$space/result.json"
```

逐条执行。原版断言失败会使 `upload_controls.py` 退出 1，记录保留。调用观察命令只负责取得完整数据，是否满足断言读各轮 TAP。历史首轮用 `upload_controls_review.py` 独立复算，固定旧版采集摘要和 011 中断记录，重新运行只做新增证据。

### 重放入口追溯

`replay.py` 的 `tools` 记录当前联调目录内的 Python 命令入口及直接传入回调的定义文件。用 `bound` 适配既有函数时核对两者，额外夹具和间接导入的资源由各诊断驱动单独绑定。禁止用最新脚本替旧运行补签。缺少入口的历史对照见 [018 C 登录重放](../docs/acceptance/023/login-origin.md)。
