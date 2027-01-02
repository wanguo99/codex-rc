# FE13 前端目录、来源和构建核对

[开发计划](frontend-fe13.md) · [进度](frontend.md) · [前端架构](frontend-architecture.md) · [联调交接](frontend-fe13-integration.md)

> 本文记录 FE13.1～3 的原始做法。下文旧脚本及 Makefile 命令仅限相应历史提交。FE13.14b 起使用 [Devtool 双前端配置](frontend-fe13-build16.md)。

## FE13.1　2026-12-29 分离目录

开始时 `feature/rust-rc-frontend` 与远端同为 `013b64c14359afa1ff67cc3f2345e66a95a7ade4`，受控与未跟踪改动为空。旧工作台目录仅另有已忽略的依赖与构建缓存。主线 `9b68fa976d734ff71ae3ac42d74d9a41b14510c9`，Rust 只读参照 `881b641535ea74a2ae56984523a57f6215a8bd6a`，已比计划基线增加 P6-02。联调分支的计划提交为 `7453d099`。

`539f609e72e65d46df1319c05300ba4623e93d87` 只做目录移动、原版恢复和忽略规则。与来源逐树比较，含文件模式及锁文件。后续测试脚本和功能改动另行提交，不能拿修改后的新版树去验证原样迁移。

| 目录 | 从何处取 | 迁移提交中的 Git 树 |
| --- | --- | --- |
| `frontend/` · 333 文件 | 主线 `frontend/` | `abbd30c607426232d7fecca6b6380eed758032f3` |
| `rust-frontend/` · 649 文件 | 前端 `013b64c1:frontend` | `83f6ba5847ded62b11c2603f244ca57a44b94903` |
| `backend/` | 主线 Python | `9d6cf600fe3771035e6b68b950d2ee3e986f7b24` |
| `docs/product-inventory/` | 主线清单 | `d73e40869623939a7471bf6794d63bc7ce0b801a` |

```bash
test "$(git rev-parse 539f609e:rust-frontend)" = "$(git rev-parse 013b64c1:frontend)"
git diff --exit-code 9b68fa97 539f609e -- frontend backend docs/product-inventory docs/api-v2.json docs/events-v2.json
git diff --exit-code 9b68fa97 HEAD -- frontend backend docs/product-inventory docs/api-v2.json docs/events-v2.json
```

### 构建与页面

Node 22.23.5、npm 10.9.9。分别导出源提交和迁移提交，各自运行 `npm ci --no-audit --no-fund`、`npm run build`、`npm run quality:budget`。未设置 `VITE_CODEX_RC_BUILD`，按下列命令在各自的前端目录核对全部文件，含压缩包。两次同组清单逐行相等。打包时会注入不同的构建号，应另外核验。

```bash
(cd dist && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) | sha256sum
sha256sum package-lock.json
```

| 数据 | A 原版 | B 新版 |
| --- | --- | --- |
| 锁文件 SHA-256 | `4ef7392044e768613e687427022c658b3706a6d12358720e3fc9c1341c38a42d` | `b3a3a66c6fb7ebc66e94da8c53206f93501e657d2579002ac05a1eaf503488e7` |
| 资源清单 SHA-256 | `2841845455771d6cb731796ef5b8fb692662bbc6de35e2aea0bae2d2d895c211` | `88dbb2e00e4f38677fe05b6de5967e89bfb568cb67d11945db6a488cecc36bdc` |
| 文件数 / 预算统计字节 | 221 / 3,334,716 | 275 / 3,346,789 |
| 工作台 / 含控制器字节 | 188,981 / 200,322 | 178,898 / 190,518 |

两套前端各执行 `npm run test:session-list`、`node tests/workspace-read.mjs`、`node tests/logout.mjs` 和下列 Chromium 专项。原版没有独立的 W18 焦点用例，保留两边各自的测试集合。迁移前后两次均有 74/238 项会话检查、95/134 项专项通过。工作台合成旅程覆盖列表、登录、切换、聊天、个人设置、审批、生命周期、恢复、设备和登记。

```bash
(cd frontend && node --test --test-concurrency=1 tests/workspace/{session-selection,session-scope,plan-mode}.mjs)
(cd rust-frontend && node --test --test-concurrency=1 tests/workspace/{session-selection,session-scope,plan-mode,interaction-focus}.mjs)
```

### 验证入口

`16ca740bbf75e83414ec353102d2b530df254b2b` 分开 CI 安装、API 生成、工作台检查和报告。分别在本分支项目根选 `RC_TEST_FRONTEND=frontend` 或 `RC_TEST_FRONTEND=rust-frontend`，已构建的前端目录、浏览器脚本和服务读取路径必须一致。以下测试使用临时私有库、回环 HTTPS、合成 SSH 和原生协议替身。两套均通过并发登录、登出、WSS 终端回显和 6 个回执测试。B 另通过 4 个排序及设置用例，其中两个使用模拟 Rust 行为，不能认定 C/D 通过。

```bash
export PYTHONPATH=backend:tests:scripts PLAYWRIGHT_BROWSER=chromium
for web in frontend rust-frontend; do
  RC_TEST_FRONTEND="$web" .venv/bin/python -B -W error scripts/test-shared-login.py --terminal
  RC_TEST_FRONTEND="$web" .venv/bin/python -B -W error scripts/probe-browser-receipts.py
done
.venv/bin/python -B -W error scripts/frontend_acceptance/pair_probe.py --frontend rust-frontend
npm --prefix rust-frontend run quality:architecture
npm --prefix rust-frontend run test:matrix
```

路径预演时，直接从新布局运行旧矩阵有 2 + 6 项错误，涉及旧行号越界、测试缺失及 TypeScript 解析来源。现在 [历史入口](../../scripts/frontend_acceptance/fe13_history.py)在私有临时目录重建 `013b64c1`，核对 TypeScript 版本并执行 33 + 152 项历史检查及 FE12 归档核对，全部通过。保留原 FE12 17 场失败。架构检查 11 项通过，415 个源码文件，适配器外直接请求导入 0。迁移前后 `test:baseline-ui` 在 760×840 对编辑器位置的 4 秒等待均超时，纳入 FE13.11 对照 W18-587，不计成功。

### 已退役试用版

`16dcb47c` 整理了历史代码。前端分支曾带有 `ad33b035` 的早期 Rust 试用程序。其 `rust/`、`examples/rust-rc.toml`、独立构建脚本和数据库导出脚本已退出本分支，历史版本可按 `013b64c1` 重放。当前没有 `rust-backend/`。后端源码由后端会话负责，联调时按来源装配。

`rust_fixture`、`rust_cli`、`rust_contract`、`rust_stubs` 和相关测试保留。模拟 Windows 代理匹配所用的 [探测夹具](../../scripts/fixtures/windows.ps1)与 `013b64c1:rust/src/probes/windows.ps1` 内容相同，原生测试须显式提供隔离可执行文件。`test_obs03*.py` 4 项、`test_rust*.py` 9 项通过，仅核验验收工具。本阶段不执行真实用户操作、实体设备、长稳、部署或跨分支联调。

## FE13.2　选择两套实现

`fc91ed0576c5c55c6499d51dbf1553bfcb6055f4` 接入[参数校验](https://github.com/wanguo99/codex-rc/blob/fc91ed0576c5c55c6499d51dbf1553bfcb6055f4/scripts/build-selection.sh)、[容器入口](https://github.com/wanguo99/codex-rc/blob/fc91ed0576c5c55c6499d51dbf1553bfcb6055f4/scripts/container-build.sh)、[构建任务](https://github.com/wanguo99/codex-rc/blob/fc91ed0576c5c55c6499d51dbf1553bfcb6055f4/scripts/container-job.sh)和[直接核验嵌入资源](https://github.com/wanguo99/codex-rc/blob/fc91ed0576c5c55c6499d51dbf1553bfcb6055f4/scripts/frontend_artifacts.py)。`a83652a8f29ea1e3ab79ad5f0ad86cf42b0e8a86` 增加[隔离 HTTPS 读取](../../scripts/portable-bundle-smoke.py)。原版对应 `origin`，新版对应 `rust`。参数值不表示 Git 远端。

```bash
# 当前工作树需要干净，直接调用要求本机已有约定的 Linux 构建镜像
make build
make build FRONTEND=rust BACKEND=origin
bash scripts/container-build.sh test --frontend=rust
bash scripts/container-build.sh build --frontend=origin --backend=origin
bash scripts/container-build.sh build --frontend=rust --backend=origin
PYTHONPATH=scripts .venv/bin/python -B -W error -m unittest -b scripts/frontend_acceptance/test_fe13_build.py
```

- `test`、`build`、`package`、`update` 共用解析器。两项分别默认 `origin`，本分支只有 A 和 B。C/D 缺源码时在构建前失败，即使存在未接入的同名目录也不能改用 Python。前端分支没有 Rust 服务构建器。
- `make` 先完成选择和来源检查，再准备构建镜像。直接脚本只认显式参数。没有选择参数时产物仍写入 `.local/artifacts/<提交>/<动作>`。有选择参数时写入 `.local/artifacts/<提交>/<前端>-<后端>/<动作>`。`OUT` 可指定新的私有产物目录，目录已有或同名链接时拒绝。测试报告独立写到 `RUNNER_TEMP` 或 `.local/test-reports` 下的 `<提交>/<组合>/test/run.<随机标识>`，CI 读取该组的 `logs` 输出，无参数调用另外保留旧版三个日志入口。
- 构建只取提交对象。每组各自在临时干净副本安装选定锁文件、生成资源。在该组自己的 `frontend/dist` 装配，B 源产物留在 `rust-frontend/dist`。源码仓库的依赖和静态目录不参与切换。正式发布入口仍使用默认 A。`package` 与 `update` 只生成隔离候选，沿用既有基线、前版程序、恢复来源和校验规则。
- `frontend-source.json` 记录提交、目录树、两份依赖锁和封装前文件摘要，`frontend-embedded.json` 记录单文件和实际内嵌文件摘要。打包前后的首页、公共资源与内部清单分开检查。下次同步主线时要同时更新 `frontend_artifacts.ORIGIN` 并检查原版、Python、锁文件、两份契约和清单树，来源不符会中止。
- 8 组选择器和资源测试已通过。覆盖组合、四种动作、Makefile 转交、默认和自定义输出、空值、重复与未知项、缺锁、不可用服务、脏工作树、符号链接、内容替换和损坏压缩件。另有 8 项构建诊断回归通过。

### Linux 普通单文件

对 `fc91ed05` 的两组构建使用同一镜像 `sha256:08da7a7dbc1d23dc71e03e50d3e77ac94c5eeca4c2b924dd5af8ec3178c95466`，依赖从私有缓存离线安装。原版用无参数 `build`，新版显式选择 `rust-origin`。两组的 `trackedSourceModified` 均为 false，封装前后清单相同。这里按相对路径、零字节和原始 SHA-256 串联计算摘要，与 FE13.1 的文本清单算法不同。

| 核验 | A | B |
| --- | --- | --- |
| 可执行文件字节 | 48,880,584 | 48,932,640 |
| 可执行文件 SHA-256 | `035f1406571fff59a5936cdbcad2e086853b9bf577bc2b031d6a25c33a019372` | `14ee6ff07756c81d1bdca95713347b95a90213a65739393fd3fdf2b701d98fe9` |
| 嵌入清单 SHA-256 | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` | `ee78be8cf72fc20a80a19a7153b52996dad05ecba092579ff723ddb54d69c3f3` |
| 隔离 HTTPS 响应 | 221，其中 Brotli / gzip 各 58 | 275，其中 Brotli / gzip 各 81 |

两组均通过临时实例首次运行、HTTPS/WSS、改密及隔离程序重启。互换两份 `frontend-embedded.json` 后均非零退出，A 缺少新版的 AgentDetails 脚本，B 对原版 AttachmentPreview 样式的 gzip 响应摘要不符。再次构建须使用同一轮新生成的对应清单。

```bash
root=.local/artifacts/$(git rev-parse fc91ed05)
for path in "$root/build" "$root/rust-origin/build"; do
  PYTHONPATH=backend .venv/bin/python -B -W error scripts/portable-bundle-smoke.py \
    "$path/codex-rc" --frontend-report "$path/frontend-embedded.json"
done
```

<a id="fe13-lab"></a>

## FE13.3　私有验收副本和历史用例

`78aa63f59dfb36dadcb3e1c11e1db3e5e777f82b` 修正基线截图引用的静态目录。新版入口从测试模块自身定位 `../dist/`，截图报告和浏览器使用同一目录。`interaction-performance` 中的旧提交路径保留，`portable-upgrade` 的前版契约仍从前版工作树读取。

[新入口](../../scripts/frontend_acceptance/fe13_lab.py)只接受完整提交和仓库 `.local/` 下的新目录。从指定提交导出服务、前端、验收脚本、文档及测试。组内只保留所选 Web，映射为旧工具认识的 `frontend/`。验证前后均逐文件比较 Git 对象及执行位，拒绝丢失、链接、更换或增加的源码文件。`fe13-source.json` 保存选择、服务和前端的树、锁文件所在来源及资源摘要。

独立从 `013b64c1` 重放已验证的 7,152 条历史用例目录，核验整体摘要后仅用它选择用例。运行结果来自当前装配副本。历史测试的 `--conditions`、`--cases` 和 `--original-reviews` 保留原语义，诊断运行不能算作全量通过。

```bash
sha=$(git rev-parse 78aa63f5)
tool=scripts/frontend_acceptance/fe13_lab.py
for web in origin rust; do
  lab=".local/fe13-replay-$web-$sha"
  .venv/bin/python -B "$tool" --lab "$lab" prepare --frontend "$web" --commit "$sha"
  .venv/bin/python -B "$tool" --lab "$lab" services --suite clients --engine chromium
  PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B "$tool" --lab "$lab" browser \
    --suite history --jobs 2 --match uploads-attachments.test.mjs,uploads-project.test.mjs
  PLAYWRIGHT_BROWSER=chromium .venv/bin/python -B "$tool" --lab "$lab" browser \
    --suite workspace --match session-selection.mjs
  .venv/bin/python -B "$tool" --lab "$lab" verify
done
```

| 核验 | A 原版 | B 新版 |
| --- | --- | --- |
| FE12 口径的公开原件摘要 | `d69bf4ab4847112776fe89bbef42e2e9cdf04b597ce737ebdea512d8f0c54ac2` | `287a39b13cf325a9ed674729b8fc8daadd496a880d141e7bce461e68ec2a409f` |
| 合成环境、真实 Python 双客户端 | 默认和窄屏各 15 个观察结果 | 默认和窄屏各 15 个观察结果 |
| 历史附件和工程上传用例 | 21/21 | 21/21 |
| 工作台会话选择 | 12/12 | 17/17 |

两次 `services` 检查均核验清单和事件结果。`observed` 保留原观察语义。上表没有把结果数换算成 W 通过数。文件、权限、额外源码、历史摘要及提交格式等负例另见[验收工具测试](../../scripts/frontend_acceptance/test_fe13_lab.py)。

开发目录内遗留 Vite 7.3.7 且缺 `@gfx/zopfli` 的缓存曾导致压缩步骤报错。保留原失败并按两个锁文件重新 `npm ci`，Vite 7.3.8 下构建通过。另有 Chromium 在 `TMPDIR` 含未规整的 `..` 时取消下载，空白页 Blob 最小复现与正常绝对路径对照已核实。验收副本使用已解析的临时路径。均未改动产品逻辑或放宽验收。

### 前置 P0 整改

`621fb575ac032f2be1de966874a033bc235b73e2` 提前处理 FE13.7 的按键误提交。初始 5 个浏览器用例在三个内核各失败 5 次，异常按键触发一次点击、一次合成 POST。原始触发条件包括同意本次的键码 229 回车、组字空格、重复按键拒绝、组字关闭异步提问和组字提交答案。仅在写入按钮防止浏览器默认激活，保留编辑区和选项导航原行为。

新增[按键防护专项](../../rust-frontend/tests/fe13/interaction-focus.test.mjs)另含 2 项已受保护的长按回车。三个内核各 7/7，异常输入 0 次点击和请求，正常按键各提交一次且核对正文或选项。Chromium 原焦点、审批与编辑器用例 60/60，交互状态 92/92，架构和构建预算通过。使用真实浏览器按键配合注入的组字和重复标志，未测设备输入法。`npm --prefix rust-frontend run test:fe13` 在 B 组 CI 运行。

```bash
cd rust-frontend
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" node --test tests/fe13/interaction-focus.test.mjs
done
```

### 打包复验

`a83652a8` 的两组容器各运行 1,015 个 Python 测试（1,005 通过、10 跳过）。两组均通过候选资源和旧资源保留、隔离状态升级、首次启动、HTTPS/WSS、升级与回退、服务更新通知、重启和包内校验。A、B 枚举的 HTTP 响应分别为 320、378 个。首次宿主进程均在保存输出前报脚本末尾引号不匹配。运行过程中工作树的容器入口新增了 `fe13` 失败标记，脚本长度变化。容器使用的提交没有变化。整条命令按失败保留，改用固定版本的宿主脚本复验。

固定宿主入口和容器检出为 `d2502aa184005535ac44f1953d2b685b39609155`，镜像 `sha256:08da7a7dbc1d23dc71e03e50d3e77ac94c5eeca4c2b924dd5af8ec3178c95466`，两条 `package` 完整命令均退出 0。A 保留旧版资源 39 个，B 保留 41 个。逐项 HTTP 验证仍为 320/378。Python 各 1,005 通过，10 跳过。压缩包在容器内和输出目录分别运行 `sha256sum -c SHA256SUMS` 通过。

| 组合 | 压缩包字节 | 压缩包 SHA-256 | 单文件 SHA-256 |
| --- | ---: | --- | --- |
| A | 50,163,880 | `2e827f379217a74758bcdca99b4bbc9549c18c4a5487ae72956658a1805b1c0e` | `f4f42125fe36a038264ef1e24908ee7e696c4460dc9cd1382ed99fa5e0db6de8` |
| B | 50,235,534 | `78dbad93a57c5060f58fca0613ed02d1e346c437e85293717f0476153af52987` | `1c702d9cce72794d4ada42ede53b946c15ca191cba1b87981420778b04bf42bd` |

`notice-review.json` 两组均列 122 个组件，`python/http_ece==1.2.1` 缺少许可正文，保留人工审阅要求。上述产物仅为私有隔离验证，未对外发行或部署。

```bash
# 在该次提交的干净副本，已具备离线缓存和构建镜像
for web in origin rust; do
  OFFLINE=1 bash scripts/container-build.sh package --frontend="$web" --backend=origin
  (cd ".local/artifacts/$(git rev-parse HEAD)/$web-origin/package/dist" && sha256sum -c SHA256SUMS)
done
```

另在 `99fd38f2f90c1b44c221c111d4226b2396a065aa` 对两组分别传入上表同组程序进行 `update`。每组独立核验旧资源、包内资源、首次启动与改密、重启、升级、回退和归档 SHA-256。A 保留 39 个旧资源，320 次 HTTP 核对，压缩包 `00792bba10ad3838de8cb223ecc748788957c52c78681c6a03bb5be44cc3f2ec`。B 保留 73 个旧资源，472 次 HTTP 核对，压缩包 `97af788c0525f74c091223f1552f3c07f315692ad23bd59cc421b83f7360f045`。

```bash
prior=d2502aa184005535ac44f1953d2b685b39609155
for web in origin rust; do
  PREVIOUS_EXE="$PWD/.local/artifacts/$prior/$web-origin/package/release-bin/codex-rc-linux-amd64" \
    OFFLINE=1 bash scripts/container-build.sh update --frontend="$web" --backend=origin
done
```
