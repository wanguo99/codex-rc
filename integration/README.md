# 联调批次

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

在仓库根目录运行 `python3 -EsB -m unittest discover -s integration` 检查联调工具。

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
