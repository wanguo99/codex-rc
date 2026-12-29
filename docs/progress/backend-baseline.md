# Rust 后端开发基线升级

本专项从 BASE-01 单独计数。原 [84 阶段记录](backend.md)、[P6 报告](backend-p6.md)及逐项台账按原来源解释。开发验收使用原版 Web，A 为 Python，C 为 Rust。新版 Web、正式发布、真实库切换及维护部署不在本次验收内。

## BASE-01 固定输入

原始后端 `dc3b2d55a05ae1e7d5e245beead5f465daf20618` 为升级前回退点，主线 `e31dde2249a107a20e47bc8c76e585458bb7c596` 为本轮固定输入。共同祖先 `96bfb982`，后端和主线分别独有 228、60 次提交。上次功能参考 `9b68fa97` 之后新增 45 次提交，后端、Web 业务源码和 v2 契约未变。两版源码树、契约、依赖锁和台账摘要见[固定输入](backend-baseline.json)。复核程序 `29c05be7`。

```bash
python3 -IB scripts/rust_baseline.py
python3 -B scripts/test_rust_baseline.py
```

旧版审计命令在升级前检出运行。摘要、全部任务及 `--audit-through P6` 均核对，942 项中 937 已实现、5 部分实现，1,075 条更新和 2,913 个定位有效。按功能表的 41 项变化和 62 条变更交互反查，队列内 27 项定义变化，另有 F12-021、F18-018、F18-019、F18-081。新旧验收结果需分版核对。原 5 项缺少实机证据。

- 基线验证脚本的 Ruff、格式、来源校验和 3 项测试通过。验证输入文件、Git 父提交顺序以及合并后受保护目录。
- 框架基础镜像为 `sha256:73d4dbfbeb93e5ddac3dfc0d0e3eebb5c961f9a1c02000da265c019569884b42`，匹配的 Rust 层为 `sha256:990c389a2b730d53a54132f6466fedbe46bdc77c034bc60d5c0afe5a51af6f44`。Rust 独立工具仍使用 `sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4`。
- 在私有预演副本复用 npm、Chromium、五个打包 wheel。仅准备公共依赖时将四份 Python 清单交给单独的下载容器，未挂源码或状态。60 个 wheel 在基础镜像断网安装，pip check 和 Ruff 0.17.6 通过。依赖安装结果不代替可信审计回执。
- 预演副本无推送远端。第 7 阶段前只在预演副本中提交主线和适配结果，保留原开发工作树及其构建缓存。

## BASE-02 单向合并预演

预演提交 `767bfc8a`。第一父提交 `454b23ad` 在原始回退点之上只增加 BASE-01 的四个文件。第二父提交为主线 `e31dde22`。共同编辑的五个文件均自动合并。Rust 子树仍为 `ba1a43f5ff3ddf4ba480c6acb8c97eb14b205a25`，原 1,442 条台账相同。Python、Web、测试、主线工具、清单和 v2 契约逐项比对主线。使用以下命令复查 Git 对象。

```bash
python3 -IB scripts/rust_baseline.py --merge 767bfc8a187102256857da8024b1d94e0085a838 454b23adcb4c1746d7da67f17fe7fc5c3026b6c3
python3 -IB scripts/test_rust_devtool_profile.py
```

`61d83585` 引入分支 C 配置，选择现有 `rust/` 和主线 `frontend/`，保持 A 的参数。固定多来源试验的配置模板和目录独立。Devtool 0.35.13 文件摘要、C 的构建工具镜像、Cargo 清单、锁和离线依赖校验通过。新配置独立单测 4/4，开发快照的 `test-framework` 在 A 和 C 各 73/73，显式运行 A 后本地默认仍为 C。

两组在 `61d83585` 的干净检出运行 `test-contract`。C 编译原版 Web，A 复用时重新核对摘要，均为 `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a`。OpenAPI、事件、生成类型和兼容检查通过，C 另验 Rust schema。两组使用断网容器和本批私有目录。此处没有执行正式候选构建。

**适配前的实测失败**　旧质量套件 22 项中 1 项读取已删除的 `container-job.sh` 出错。前版选择 7 项中 1 项期望旧工作流的默认值，后续还会读取已删除的 `container-build.sh`。保留原结果，分开记录适配复验。

## BASE-03 构建与容器适配

实现 `f0cba27e`。旧入口已删除。改为按 Devtool 的实际任务依赖、主线 Web 测试入口和服务产物核对。构建输入按 A、C 独立导出。前版 Web、源码导出和 Linux 私有演练共用七条固定映射和事件规则。使用 `push` 加未固定的 `refs/tags/v0.0.6` 作合成输入，未给前版时明确失败，未生成包、标签或引用。

- 普通用户通过本机 Docker 套接字执行。新入口只允许框架只读断网作业使用独立映射。SSH 夹具固定路径挂载到本次私有目录，原生 CLI 单独挂载其固定 Socket 子目录。宿主临时目录在 `/builder/RAN` 下。
- 全部 654 份 Python 源的 Ruff 与格式、六个修改脚本的 Bash 语法、容器 schema 和合并输入检查通过。断网质量、前版选择、受检导出、配置共 74 项通过（含 31 项质量测试）。另跑离线适配器 4 项、SSH 11 项和带 Rust 预检的签名链 8 项。含 Linux 门禁和构建闭环的中间组合 112 项通过，与以上用例有重合。
- 开发快照先跑 Rust 格式、Clippy、调试构建，496 项通过、4 项忽略。另跑发布向量 16、日志 5、个人库转换和签名链。原始两项工具失败见 BASE-02。
- 两组开发快照的 `test-integration` 各通过 221 个 HTTPS 资源检查。A 验证双客户端待交互重放、Windows 代理模拟、首次启动及改密重启。C 验证主机密钥拒绝、双 WSS、活跃线程、增量及审批解决。完整验收另用干净提交。此处的构建、容器和单测不产生依赖审计结论。

复查方法见[构建与隔离说明](../rust-rc-server.md#原版-web-与两种后端)。在预演目录执行下列专项。

```bash
.venv/bin/python -B scripts/test_rust_devtool_offline.py
bash scripts/verify-rust-container.sh unit test_rust_quality test_rust_previous_commit test_rust_baseline_source test_rust_devtool_profile
bash scripts/verify-rust-container.sh unit test_ssh_access test_rust_linux_gate test_rust_publish_build
bash scripts/verify-rust-container.sh cargo fmt clippy build all release-vectors release-journal personal-import release-chain
bash scripts/verify-rust-container.sh schema
```

## BASE-04 新旧清单分版

实现 `1b731026`。默认核对 `e31dde22` 实际提交的产品、统一清单、主线验证脚本及契约。`baseline.json.main` 指向清单最初全量调查，保留 `ee625a36`。历史入口在 Git 对象中读取 `96bfb982` 的清单、`dc3b2d55` 的进度和批次锚点。两版的分支 Rust 原始定位仍从导入版本读取。当前主线测试定位以新提交为准。旧补证只能补原有记录，新证据绑定合并后的实现提交及主线快照。

| 本批核对 | 实测 |
| --- | --- |
| 历史复查 | 942 项，937 已实现、5 部分实现。83 批、1,075 项队列内更新、2,913 处定位与升级前相同 |
| 统一清单 | 1,442 项定义中 41 项变化，7,152 条活动交互中 62 条变化，5 项验收和 4 项直接测试标记变化 |
| 本次复核队列 | 27 项定义变化加仅受交互影响的 F12-021、F18-018、F18-019、F18-081。P3、P4、P5、P6 各 1、12、2、16 项 |
| 追加新证据之前 | 906 已实现、5 部分实现、31 待复核，严格审计按预期拒绝。原 940 项顺序及两条补充任务保持不变 |
| 矩阵 | 114 条 HTTP 映射、响应成功码及各阶段归属单独校验。混用前版目录、候选、重复或无效采集均拒绝。实测 collaboration、first_mode 两组调试程序采集及 P4 分期汇总 |

```bash
.venv/bin/python -B scripts/rust_inventory.py --baseline p6-10 --audit-through P6
.venv/bin/python -B scripts/rust_inventory.py --delta
.venv/bin/python -B scripts/rust_inventory.py --tasks
.venv/bin/python -B scripts/rust_inventory.py --p0
.venv/bin/python -B scripts/rust_inventory.py --audit-through P6
.venv/bin/python -B scripts/rust_inventory.py --audit-through P6 --require-reviewed
PYTHONPATH=backend:tests:scripts .venv/bin/python -B -m unittest test_rust_inventory test_rust_inventory_delta test_rust_matrix test_rust_acceptance_coverage
```

以上四个套件共 54 项通过，覆盖汇总在断网容器另跑 23 项。主线计划与偏好 50 项通过，调试程序对照两端计划进度、历史、偏好并发、额度、方案审阅、取消、工具和采用通过。双 Chromium 上下文验证 Rust 的上报、重复确认、无效清单和换轮通过。Python 在 `waiting for report` 处失败，保留 `repeat` 断言和历史结果。

另用 `f0cba27e` 干净提交跑 C 的 `test-backend`。Rust 496 通过、4 忽略，质量专项 31 通过，Python 1,011 项含 10 跳过。Python 和 npm 回执均为 `incomplete`，任务返回 2。旧版资源检查 6 项中 1 项失败，首次断言 `15850 != 14900`。该差异交 BASE-05 对应主线预算处理。

## BASE-05 候选、升级与回退

实现 `1db7ead5a9a0f446aca6c9978cb9ad3fdaec82d8`。A、C 各自使用同一提交的原版 0.0.5 Web。Rust 0.0.4 的版本、源代码和数据库版本不变。开发候选仅供断网演练，没有生成正式发布。

### 来源与受测程序

| 位置 | SHA-256 | 验证 |
| --- | --- | --- |
| Devtool 输入 | `81f3773d5fb2de0883f2d8f9de9ab1adad9e60a7827be9cf037a374aa8522478` | 两个独立作业分别核对 Git 归档、来源树、A 的 6 份及 C 的 8 份依赖输入和各自测试回执 |
| 干净 Web | `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a` | 两端各验证 221 份静态文件及压缩协商 |
| A | `31c3f32dd639d819c1503aab195a193341b2b0136f08587d4882b24c5f94d2ba` | 作业 `20261229T160851Z-cfefbd19e6274a62bf071ab8e8f07d94`。原生双客户端待交互重放、Windows 代理模拟、首次运行、改密重启 |
| C 与独立 build | `0c201a01c739cc6da7227170e7f2c2647391c97d8783d097923cdec347d184e8` | C 作业 `20261229T160851Z-0654fe0d4263498db30a9181bc535a7c`。错误主机公钥拒绝、双 WSS、活跃线程、实时增量、审批解决。独立构建与 C 程序及包信息逐字节一致 |
| 独立 update | `f23af8b159d53903a161f75ba200f0027d493caaebef7d05ed76dfb4298347e0` | 绑定已标记旧程序 `9dd9113e` 及可信旧构建记录。新归档 `14abf905aa259224230fd6decda86a729debf4ee62152e46cd27d600d07a132f` |
| 两条固定引用的独立 package | `70cc434c68cfca88dc50b5ffe39ad96c2fdda17b647c77d3277748c0d1deb487` | `push` 配合 `refs/tags/v0.0.5` 和 `refs/tags/v0.0.5-rc.2` 作本地输入。未在项目仓库创建 Git 标签。两次指定不同兜底，均固定选择 `91a7096a` |

A 与 C 必须来自同一个干净快照。单独将任一端换成 `8f9af837` 产物时，尽管原版 Web 完全相同、A 程序也相同，配对均拒绝。当前两端重新核对通过。脏工作树被打包预检拒绝，干净 A、C 预检通过。独立和 Devtool 前版的覆盖输出、已暂存及未暂存改动、错误元数据与不同程序拒绝测试通过。

普通候选有 348 个组件。两个构建环境分别使用 libc6 `2.35-0ubuntu3.19`（独立）和 `2.35-0ubuntu3.20`（Devtool），后者另记 `webCommit`。逐字段比对确认组件及声明清单差异限于上述字段。各自核验原始回执，不交换清单。更新候选有 430 个组件、469 个资源文件，保留 87 项、共用 53 项、缺失编码 0。两类清单均保留人工复核标志及 5 份标准许可文本，未作许可结论。

### 隔离演练

- 使用 A 作备份提供方，C 作替换程序。合成库 25 同版不生成备份，24 走 `prepare-upgrade`，旧程序和 Rust 各生成一份独立主库备份，个人库另行复制，23、22、21 用 `stage-restore`，验证放行和原始副本字节未变。C 独立移交的发送端 6 项、接收端 16 项通过。
- 用每版自己的原始 Web 重建 P4 v3（`ef5b9f3b`）和 P5 v7（`225e0802`）。程序摘要分别为 `1c7d08e865ddf5d3560e5cf590804090378e463785463a24949c79fbcf2cab35` 和 `c3fcf18ec464edee1f7da314c9d20748e0315a4991be5051f4b58ad8d137f606`。旧程序没有提交自证，由 Git 输入及独立构建记录核对。用 `8f9af837` 的 C 分别升至 v8，拒绝直接降级，恢复旧快照后重新校验相应首页、登录页和身份。故意传入新版页面时两次均被拒绝。v3 的 H114 单端及跨端排序均复现真实 405 与界面回滚。
- 主程序前版 `9dd9113e` 的二进制摘要 `63e095ecdeb01e81842151ec7f23d46a103580b51d0d6c79930c512fae949f42`，独立可信构建记录摘要 `2c33b608767e8de8199a577305342225bc5dab6d0f449fe072df4ba54ab7e177`。一次性合成密钥签署、验签，实际旧版运行、升级、回退、全新安装通过。前后首页都读两次且按对应构建标记核对。打包前首页分别为 `5d6993ae740a407c48076cff3ea2b5f6be11377cf6a01c8b0a2d293928370a79` 和 `504dd87d263f3f2e2a4a2d075f94aed8a68a634f721f0032c20a1ac31576087f`。
- rc.1 的 Vite 7.3.7、Terser 5.44.1 与原锁一致，211 项资源摘要 `2d382e6e641937feb67503248862616576234c709f9d0dab502754798ef1a685`。公开与维护前版交叉输入被拒。rc.1 → `9dd9113e` → 新 update 的 Chromium 冷加载分别验证真实 Rust HTTPS/WSS 和原版 portable 夹具。旧设置菜单、压缩响应、Service Worker、重连、原草稿及新版本页面通过。两次固定引用程序、包信息、组件及声明清单相同。两个九成员归档逐项比对，仅 `build-evidence.json` 和 `SHA256SUMS` 不同，构建记录中仅引用不同。
- 原资源预算首次 `15850 != 14900` 见 BASE-04。主线现在有独立偏好分包，新旧版按各自锁定检查脚本核对 38 和 36 项。多代 Node 夹具首次缺少 `sessionPreferences` 分包，补齐后 7/7。第一次旧版预算任务少挂主线打包脚本，使用配套归档后 7/7。容器专项 81 项通过。固定程序另跑 schema 和候选、升级、回执、构建、来源及门禁 359 项，含重复用例。
- 断网容器 `test_rust_switch.py --case all` 26/26。使用隔离进程控制夹具，涵盖撤权、在途请求、候选替换、备份异常、回退失败、手动恢复、自动安装与日志。未触碰宿主服务。私钥仅在签名和复核流程中存在，随后删除。

### 复现

在上述实现提交的干净副本执行。预先按[构建说明](../rust-rc-server.md#原版-web-与两种后端)准备离线缓存及私有临时目录。先完成配对再执行其他任务，同一配置的后续运行可能替换当前输出。各次任务都以实际退出状态为准。

```bash
app=1db7ead5a9a0f446aca6c9978cb9ad3fdaec82d8
test "$(git rev-parse HEAD)" = "$app"
for profile in A C; do
  .venv/bin/python -IB scripts/rust_devtool_offline.py "$profile" check-package
  .venv/bin/python -IB scripts/rust_devtool_offline.py "$profile" test-integration --jobs 3
done
.venv/bin/python -IB scripts/rust_devtool_pair.py "$app"
a="$PWD/output/config-origin-backend-origin-frontend/target/backend/codex-rc"
c="$PWD/output/config-rust-backend-origin-frontend/target/backend/codex-rc"
OUT="$scratch/candidate" bash scripts/container-build-rust.sh build
cmp "$c" "$scratch/candidate/codex-rc"
cmp "$(dirname "$c")/package-info.json" "$scratch/candidate/package-info.json"
run_rust_fixture scripts/rust_upgrade_rehearsal.py --replacement "$c" --previous "$a"
bash scripts/verify-rust-transfer.sh "$c" "$app"
```

`run_rust_fixture` 和 `scratch` 见 [P6 复现](backend-p6.md#复现)。沿用该报告的签名、切换及 rc.1 冷加载命令，用当前 app 和对应干净源码目录。旧程序及其 Web 均从前版构建输出取用。以下变量分别指向可信旧程序、该程序打包前的干净 dist、本轮 update 目录和本轮干净 dist。

```bash
bash scripts/verify-rust-previous-index.sh "$PREVIOUS_EXE" "$PREVIOUS_DIST" "$out" \
  "$scratch/signed" "$scratch/local.pub" "$app" "$DIST"
```

重建 P4、v7 后，两个回退命令均另传 `--previous-dist` 指向相应历史输出的 `dist/`。P6-09 两次 package 循环显式传 `RUST_WEB_EVENT=push`，清除程序前版变量，只使用本地输入。开发构建和签名演练不替代正式门禁。

## BASE-06 双后端验收

2026-12-30。在保留 Git 历史的隔离副本中，程序固定在 BASE-05 的 `1db7ead5`。脚本复核另用同历史的干净检出。两处的 Rust、Web、Python、主线测试、主线构建实现、产品清单和契约逐一核对无差异。程序、包信息及原版 Web 摘要见[来源与受测程序](#来源与受测程序)。普通 Rust 程序和 Devtool C 的程序逐字节相同。以下切换、更新和交叉构建另记摘要。

### 批次与定位

[BASE-06 台账](backend.md#base-06)追加 34 条、180 处源码定位。保留旧评审和原始证据。首次盘点使用旧清单，当前核对采取新清单，两个入口各自读取匹配的 Git 对象。

| 核对 | 功能编号 | 实际内容 |
| --- | --- | --- |
| P3 的 1 项 | F12-021 | 消息重试绑定轮次、设置和原请求种类 |
| P4 的 12 项 | F18-012～016、018、019、060、061、081、112、113 | 上报、无效清单保留、持久化、换轮、采用、讨论、模式及两种确认状态 |
| P5 的 2 项 | F21-021、022 | 首屏和偏好恢复、配额分离、等待与排队、慢读及取消 |
| P6 的 16 项 | F24-074、076、094、097～104、107、133、153、154、161 | 双后端来源、框架、资源、归档、签署、安装、前版、迁移、质量及浏览器 |
| 关联专项 3 项 | F01-027、F21-116、136 | HTTP 限制、已读去重与计划排序 |

`--baseline p6-10 --audit-through P6` 重现 83 批、1,075 条更新、2,913 个定位。新入口为 84 批、1,109 条更新、3,093 个定位，31 项变化无待复核项。分期 P4、P5、P6 的严格核对通过，分别 670、820、942 项。累计 937 已实现，部分实现仍是 F01-010、049、050、051 和 F05-033。队列包含原始 940 项和 F21-140、141，按原序保留。

### 运行结果及原始失败

**首轮矩阵与串行补测**。同一个 Linux x64 程序运行 235 组，232 组首次通过。初次汇总退出 1。用新目录仅重跑原始失败的三组，各通过一次。严格汇总 `passed_after_rerun`，退出 3。两个目录分别保存转录、各组退出码及成功采集，汇总时核对程序摘要，测试结束清理临时材料。未用独立调试结果覆盖首轮。

| 组 | 原始失败 | 保留的要求和复测 |
| --- | --- | --- |
| `order_seen` | Python 的 `saved` 在 `read-twice` 失败。已读函数从 SessionWorkspace 移至 sessionPreferences | `02c1cb1d` 按对应干净构建核对脚本地址、HTTPS 响应及摘要，分别统计两次已读调用。三项资源识别测试、双端四种回执和旧版已保存场景通过 |
| `http` | 读完状态行就关闭 TLS，出现 `APPLICATION_DATA_AFTER_CLOSE_NOTIFY` | `02c1cb1d` 在原 6 秒限时内读完响应。原状态、请求长度和禁止额外写入的断言保留。两端单独复验三轮 |
| `appearance_browser` | Python 面板在计划排序步骤未到达 `rollover`。旧定位会同时匹配列表和每条阶段的详情 | `bacdd43d` 限定唯一的列表外层，检查初始展开及排序前后收起，核对原始编号、仅上次阶段、跨页和重置。Python 与 Rust 的面板、弹窗通过，P6-10 程序和对应旧 Web 另验通过 |

**HTTP**。P0～P6 两端成功模型为 45/45、25/25、16/16、26/26、24/24、14/14、8/8。重复引用只计一次，去重后 112 项。加上 H042 和 H043 的提示词读写，两端分别为 114/114。提示词并发、前台目录刷新、审批认领及断线详情的补充双端测试通过。初次和补测后逐项状态码及来源均与 [P6 的 114 行历史表](backend-p6.md)一致。48 行两端状态集合不同，其中 37 行只来自 `v2_contract`。只统计明确归属的一侧，混合采样单列。覆盖成功模型不表示负例行为完全一致。

- 独立 `rust_diff.py` 退出 0。匿名 114 项两端均无偏离预期或占位，其中 47 项 Python 422、Rust 401。H016 原版完整面板两端均只写一次，修订 0→1，WSS 正常。H114 单目标和跨目标均为 200，修订推进分别为 [1]、[1, 1]。历史 422、405 保留。
- H029 同代次交叠读取已登录、未登录及 API Key 模式。较新核对失败时 Python 仍可能返回旧待办数，Rust 隐藏。H054 正常批次均为 200。替换批次和成员指纹后 Python 仍返回 200 与原成员，Rust 返回 404。两项仅比较状态码全集无法判断差异。
- H080 更换专用凭据时观察到 Python 403、Rust 409。H091 无法确认待办归属时观察到 Python 404、Rust 503。两端均隐藏正文和键、阻止原回答、恢复核验后才重新展示。详细条件见 [P6 总验收](backend-p6.md)。
- 计划与偏好使用实际原版 Web 和独立协议夹具。双 Chromium 上下文连接 Rust，核验本轮等待、重复报告、无效清单和换轮。Python 单独保留 `waiting for report` 失败，未进入 `repeat`。原版工作台的模拟测试与真实服务端用例分开计算。

### 安装、备份、回退和客户端

- 复用 [BASE-05 演练](#隔离演练)的固定程序。当前 A 和按历史 `ee625a36` 独立打包的 Python 程序（`be41e64f16ad555b5fb9448df3cc30f148a596cc9ed635dd413184f93385ccd4`）分别作前驱。两组均核对合成库 21～25、备份、授权对账、显式放行与源副本未写入。矩阵另验离线导入、隔离恢复、多进程放行和撤权。未改变 Rust 的正常启动路径。
- 两代旧 Rust 程序各用对应原始 Web，重新用本批 `0c201a01` 分别将个人库 3 和 7 升至 8。拒绝直接降级，恢复旧快照后核对登录和首页。故意配错前版 Web 时两次都拒绝。
- Devtool C 私有前版从 `8f9af837` 的 `5c57cd1da85a72af9355937a60dc24694f4d1862fa25aff790fa9b68a83108f9` 升到独立更新程序 `55dc6b2466d78910be6992aa96e9302ca7e8d5cc9c4f2bf7646972aa104400ff`。初次签署及新增单测均报 `Build evidence mismatch`。Devtool 的 `profile` 指配置，`buildProfile` 指构建模式。`02c1cb1d` 分别核对来源、干净状态、大小及原始构建记录。只允许作私有演练前版。一次性密钥签署、验签、安装、回退通过，原 `9dd9113e` 前版的签名包仍可验。未用正式密钥。
- 首版 A/C 校验对四份更改过的回执副本未报错，分别为后端构建镜像输入、基础镜像任务状态、集成任务镜像及整数 0 代替布尔值。`551983a6` 从 Git 归档重算镜像输入并核验集成报告。四种副本均拒绝。真实 `8f9af837` 和 `1db7ead5` 各自配对通过，交叉替换 A 或 C 均拒绝。
- 第二轮查到 A 的帮助和维护探针值为假、整数 1 代替维护探针真值时，配对仍可通过。`a7ac0644` 复核原始探针并要求本轮 A/C 使用同一个基础镜像。C 的 Rust 编译层单独核对。三个副本均拒绝，两组真实输出仍与原记录一致。旧 C 的构建记录摘要为 `58fb1232c7f9bd36f2c27d3d24990cf91030543aca35a49e817145db7f840f9d`，单独核对。普通 C 前版没有独立历史包所需的报告摘要，本次签名未包含该前版回执的完整历史链。
- 在断网容器内用 CLI 0.180.0 的一次性身份与官方控制通道、回环方式分别核对原生双客户端。两个客户端接入同一线程，重连 202 后等操作、代次和在线核实，再验问题重放、解决同步、撤销、单次 start 和 steer、文本增量及 SSH 释放。历史仅显式恢复，无额外 turn。只读模式无操作。审批解决另由 C 集成、双 WSS 及审批认领专项验证。
- 三项历史非零结果保留。旧服务冒烟要求错误公钥 403，实得 409 `HTTP_409`。旧原生探针问题重放和解决已通过，重连 202 后立即读为 409 `TARGET_OFFLINE`。保持空闲 HTTPS 的停机测试中 Python 4.48 秒，认证次数从 [1,1,2,0,0] 到 [1,2,2,0,0]，Rust 0.01 秒且计数不变，原断言 `retry during shutdown` 失败。常规关停与等待就绪的正向测试另计。

### 质量与平台范围

- 主线 A 及 C 运行框架测试各 73 项，契约重新生成和原始字节比对、兼容检查、后端集成、Rust schema 通过。A 的 `test` 在前端实时审计返回 2，单跑 A 的 `test-backend` 在 Python 实时审计返回 2。C 的独立 `test-backend` 完成 Python 1,011 项含 10 跳过、Rust 496 项和 31 项质量检查，缺少独立可信审计回执，返回 2。
- Rust 独立 `dev` 和固定 `build` 通过。格式、严格 Clippy、调试构建、496 项通过、4 项默认忽略。专用命令另验签名与下载互通 16 项、服务日志 5 项、Python 个人库转换及签名链 8 项。首次扩展的脚本组合未挂载 Devtool，377 项中 1 项报错。补只读挂载后原组合 377 项通过。再扩充配对检查，最终组合 380 项通过。659 份 Python 文件的 Ruff 检查和格式、三个修改过的浏览器脚本的语法和 Prettier 通过。
- 原版 Web 类型、构建、预算和预压缩检查通过。领域 57、会话列表 74、授权协调器 8、资源 8、夹具资源 3、运维 58、浏览器回执 6。授权静态预算为 17 处共 19 次调用或引用，Chromium 固定性能夹具通过。登录共享、交互延迟、无障碍与工作台 406 项及浏览器全流程的原始运行轮次单列如下。
- 独立质量命令首轮完成 34 组，工作台 406/406 与浏览器全流程通过。唯一失败在 Python `test_goal_start.GoalStartTests.test_same_mode_settings_changed_during_wait_do_not_inherit_activation`，期望 200，实际 503。1,011 项中 1 失败、10 跳过，退出 1。该模块单独 17/17 通过。第二轮完整 Python 测试通过，含 10 跳过，工作台 406/406。浏览器 `frontend/tests/tab-sessions.mjs:267` 读到的颜色模式为 light，期望 dark，34 组中仅此组失败，退出 1。随后在隔离环境单跑原版 `tab-sessions.mjs` 三次均通过。
- C 更新任务使用 `73ec75f6` 和原始程序摘要 `74829cb31f9a8d85f8e2bc6d37d86d540aeedf976afbd405a12bdd26b0795731`。三作业首轮在 `accessible-controls.mjs:83` 的 Space 检查超时 8 秒，退出 1。完整无障碍专项另跑通过。单作业第二轮已经通过无障碍，在 `session-selection.mjs:210` 触屏置顶排序等待 5 秒超时，工作台 405/406，退出 1。保持原始时限，单独运行相同触屏测试三次均通过。未修改任何主线测试。
- Windows x64 GNU 主程序与测试程序已交叉链接为 PE，Apple arm64 使用 Zig 补充链接为 macOS 13 Mach-O。保留缺少 `xcrun` 的警告。未使用官方 macOS SDK 或在相应设备上运行。矩阵中的平台和稳定性夹具只核对短时行为。24 小时基准与 72 小时长稳均未运行。
- 本次没有可信的 Python 及 npm 生产依赖审计回执，未执行在线审计。缺证返回 2 与测试错误返回 1 分开记录。许可文本中的 5 项标准文本替代待人工核对。仅作离线开发验收，没有打标签、部署、发布或切换真实服务。

| 交叉目标 | 主程序 SHA-256 | 测试程序 SHA-256 |
| --- | --- | --- |
| x86_64-pc-windows-gnu | `b90cc73a966c2c67f17831742486a5e6c605b7c49132f9cc8dbb21c2ba46acdd` | `faa319f68c89bc73d5caa581a57d6a91895bf9752231c56ac22d2d62758f2692` |
| aarch64-apple-darwin | `96f082bca0e38d35af6d2cd50c93e5836a6ccb204bfe8793845641e9a8f0cc74` | `7c5390e18f9875b4ece0c6e4b315ea0a083aaec3f70bcb834d694deff5c0ee28` |
