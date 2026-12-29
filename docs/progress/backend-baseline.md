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
