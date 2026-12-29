# Codex RC 构建框架四组合试验

本记录对应[构建框架专项](build-framework.md)的 BUILD-15。2026-12-29 的首批试验在同一份隔离源码中分别构建 A、B、C、D 四个 Linux x86_64 单文件。四组均通过 `test-integration`，两套 Web 各编译一次。验收对象为构建、装配与隔离服务联调。完整 FE13 产品验收、长稳、安装升级、合并和发布仍须分别记录。

## 当前准备脚本的默认来源

新批次采用 FE13.5 和 P6-04。主线与联调方案保持首批固定提交。FE13.5 包含计划核对与子智能体返回位置修复，P6-04 涉及隔离恢复、凭据轮换和更新调度。新批次须重新构建并验收四组，首批数据仅对应下文所列提交。

| 来源 | 提交 | 导入子树 |
| --- | --- | --- |
| feature/rust-rc-frontend | `99fd38f2f90c1b44c221c111d4226b2396a065aa` | `rust-frontend` 为 `8a30d0e6f74cf48190f6b50ba36dbdb20eb1a64d` |
| feature/rust-rc-backend | `fef1c5b30a72c48c1f9bdd9f977fe927942c9746` | `rust` 为 `9bc12bafd9fbfe067565dfbc278327073b9c3938` |

后端专用夹具位于 `integration/sources/backend/`。新旧来源均保留 `scripts/container-job.sh` 的历史任务清单，以及 `scripts/verify-rust-quality.sh`、`scripts/rust_scratch.sh` 的前置拒绝检查，供 `test_rust_quality.py` 使用。日常构建仍由 Devtool 直接执行。新版本另带入 `scripts/rust_linux_candidate.py`、`scripts/test_rust_release_probe.py`、`docs/rust-rc-linux.md` 和 `examples/rust-rc.service`。审计脚本、更新公钥及 LICENSE 经 Git 对象比对后取自主线。

新旧来源均通过准备和源码树核对。单独运行合成测试时，首次手工容器缺少 `PYTHONPATH`，导致 3 项报错。使用框架的 `PYTHONPATH=/work/src/backend` 和源码外私有临时目录后，新旧质量测试各 22 项通过。新后端原有的 `test_rust_linux_candidate.py` 另有 14 项合成测试通过。该测试仅在隔离测试区临时取用。旧候选脚本假设前后端提交相同，跨分支候选装配需要独立验证。

## 如何执行新批次

在包含验收脚本和本文所列固定提交的完整本地仓库中，使用普通 Linux x86_64 账号、Python 3.11 或更高版本和 Docker。准备脚本只读取当前已提交的框架与指定 Git 对象，在全新目录检出独立副本。私有分支引用保留在副本的 `refs/matrix/` 下。原工作区的未提交补丁、旧产物、缓存和 Git 远端配置均不导入。以下命令允许按构建配置准备依赖。若要离线复验，先准备匹配镜像与经核对的下载缓存，在副本中设置 `OFFLINE=1`、`RC_BUILDER_IMAGE`、`RUST_BUILDER_IMAGE`。

```bash
set -eu
umask 077
python3 -EsB tests/build/prepare_matrix.py .local/matrix-trial
(
  cd .local/matrix-trial
  sha256sum -c devtool.sha256
  ./devtool --version
  ./devtool build test-integration -b config-origin-backend-origin-frontend --jobs 4
  ./devtool build test-integration -b config-origin-backend-rust-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-origin-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-rust-frontend --jobs 4
)
python3 -EsB tests/build/verify_matrix.py .local/matrix-trial
```

- 每批使用新目录和空 Web 缓存。四条命令可顺序执行。复验脚本只读比对当前组别与各自归档回执、源码快照、依赖锁、镜像、资源、预算、单文件和联调记录。每套 Web 必须恰有一次编译和一次复用。重复执行某一组会改变最新运行编号和缓存状态，应另开一批。
- `versions.json` 固定来源提交、根树、目录及子树、测试夹具、契约、清单、各组配置和锁摘要。准备与复验都按 Git 对象逐项比对文件和执行位。仅从前端分支带入独立验收脚本和必要夹具，从后端分支带入 Rust 示例、契约、夹具及质量检查文件。B、C、D 只在副本内启用。输出保存在 `output/<配置>/target/`，原始回执保存在 `.local/acceptance/<运行编号>/<配置>/`，批次标识和快照摘要保存在 `.local/matrix/freeze.json`。
- `--initial` 仅用于重建 BUILD-01 的旧映射。旧前端从 `013b64c1:frontend` 取用，旧后端从 `881b6415:rust` 取用。旧版仅准备当时已有的夹具。

## 2026-12-29 首批实测与来源

批次 `8864255f91164974b5313391745af8f5` 的私有快照须使用原验收克隆提交 `367b6471159cb6707d4ee7dc519908cccddda457` 中的校验工具复核。`7d6ab39e` 更新了缓存键算法，后续脚本也更新了源码和夹具清单。

| 来源 | 提交 | 路径与 Git 树 |
| --- | --- | --- |
| 框架 | `6dff044532c0fb6ea864c6a13747f37e89ca1c10` | 根 `6826060c8ca6fc3a7c2152dffedaac973032022c` |
| main | `9b68fa976d734ff71ae3ac42d74d9a41b14510c9` | `frontend` 为 `abbd30c607426232d7fecca6b6380eed758032f3`，`backend` 为 `9d6cf600fe3771035e6b68b950d2ee3e986f7b24` |
| feature/rust-rc-frontend | `d2502aa184005535ac44f1953d2b685b39609155` | `rust-frontend` 为 `749182634bba9aba9fe0c3ff8e979ea19c24c0b4` |
| feature/rust-rc-backend | `925c568ce54df50bdf6b407a993cb876096635ff` | `rust` 为 `ccf594f2fdc95d8f76d3e0c5644865863470495c`，导入 `rust-backend` |
| feature/rust-rc-integration | `7453d0999a579c863c1e6adebfe634b8da41f6d1` | 联调方案 `docs/progress/frontend-fe13-integration.md` 对象 `b8aa196e08289a46371049d9d43a83c336d2c9a0` |

框架的测试修订与 main 有差异。本次严格复现 main 的两棵完整子树，包含原版的 `accessible-controls.mjs`。W18-565 的浏览器回归须看框架分支自身的前端验证记录。组合目录在检出后装配，四份快照均如实标为 `dirty=true`。

| 输入 | 标识 |
| --- | --- |
| 批次 | `8864255f91164974b5313391745af8f5` |
| 全部输入快照 | `3779db95cd57e001c1252665a6bf80ee87dbe3df602037ec1339457fafd9da86` |
| versions.json SHA-256 | `2babab158e2093fb8229bea3a9321760e816985834188bfe4b2899f58e403fb7` |
| 复验脚本输出 SHA-256 | `d966004358ba6f1e4f03491d5833cf5f62f263ecc3001e5efdbcbdcf25d6aa79` |
| Devtool 0.35.13 SHA-256 | `65a778f01c9627ab369b6325611b504f725024040dba5c978ac83b027a89b4c4` |
| 通用镜像 | `sha256:08da7a7dbc1d23dc71e03e50d3e77ac94c5eeca4c2b924dd5af8ec3178c95466` |
| Rust 镜像 | `sha256:4e13716af0ef4ada0d42085221e84cac98aa0bcf5f3b16c22073bb771a85fe93` |

## 首批结果与边界

本批从 09:49:31 UTC 开始，约 8 分 28 秒完成四条命令。全程离线执行，依赖下载已预热，Cargo 复用同镜像和相同清单的依赖，每次清理并重新编译根包。两路分别按 A → C、B → D 顺序执行，Rust 目标缓存加锁串行使用。表中总秒数按各命令墙钟计，分项秒数取归档回执，包含各自的等待时间。原版 BUILD-02 测的是单独构建，比较缓存收益应关注同套 Web 的两次前端任务。

| 组合 | 后端 | Web | 总秒数 | 前端秒数 | 后端秒数 | 联调秒数 | 单文件字节 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | Python | 原版编译 | 163 | 42.777 | 71.749 | 41.406 | 48878776 |
| B | Python | FE13 编译 | 183 | 58.154 | 70.983 | 45.650 | 48930864 |
| C | Rust | 原版复用 | 178 | 0.083 | 145.912 | 23.312 | 29841272 |
| D | Rust | FE13 复用 | 321 | 0.085 | 285.898 | 23.220 | 29887224 |

| 组合 | 运行编号 | 单文件 SHA-256 |
| --- | --- | --- |
| A | `20261229T094936Z-7faca96353fa41dabbb2b154f7ef6af5` | `65809be44acf19eacb1dac33a4800508cd5b6814b3d065502cf54e58d4d9ab82` |
| B | `20261229T094940Z-76bd871753c049fb8e9ee27ad8a1b8e4` | `f3d0b63eb21cc753033f559907f71e98f13246f559433de5c2807d32ffffdddb` |
| C | `20261229T095219Z-0bcb9ac1ec8d47a183ba3cabea1945cc` | `ccdaefe68c8774df47386308f868812115be64a35abb1f52a647d56abbd4f94a` |
| D | `20261229T095244Z-a43f7a49c874485d9ef9d10d12128fec` | `223f305d7efe996b18f7a54dd42589d27789420becc8e8935d3fa7f9255b4859` |

- 原版 Web 有 221 项，A 与 C 的资源树 SHA-256 均为 `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a`。
- FE13 Web 有 275 项，B 与 D 的资源树 SHA-256 均为 `92b31ed2b124541f5292680111c3caa67b63b273f27afa290a138a30693cf4f2`。
- 分别启动四个实际二进制，按清单逐项比对 HTTPS 响应，共 992 次，通过了 gzip、Brotli 协商检查。A、B 各通过临时服务首次启动、HTTPS/WSS、改密、重启。另用 Python 源码测试 Linux 与 Windows 代理双客户端待交互重放、解决和断连。
- C、D 对照单文件内嵌清单和组件清单，核对不同后端与 Web 提交。隔离 SSH 夹具确认错误主机公钥在认证前被拒绝。两条 WSS 同时订阅同一活跃 Thread，核验增量、待交互重放及远端解决后的同步。每组列出 348 个组件和 5 份标准许可文本，仍须人工审查。
- `tests/build/test_matrix.py` 在合成数据上核对目录迁移，拒绝非预期文件、链接、路径越界、丢组、重复编号、混用镜像和错误缓存命中。实际联调尚未结束时，复验脚本也拒绝了不完整的批次。
- 全程使用临时配置、合成目标和回环服务。未操作真实用户、维护服务或共享 Daemon。原始日志、缓存、程序和运行状态仅保留在私有区。
