# Codex RC 构建框架四组合试验

本记录对应[构建框架专项](build-framework.md)的 BUILD-15。每批试验在同一份隔离源码中分别构建 A、B、C、D 四个 Linux x86_64 单文件。四组均通过 `test-integration`，两套 Web 各编译一次。验收对象为构建、装配与隔离服务联调。完整 FE13 产品验收、长稳、安装升级、合并和发布仍须分别记录。

## 当前准备脚本的默认来源

新批次采用 FE13.5 和 P6-04。主线与联调方案保持首批固定提交。FE13.5 包含计划核对与子智能体返回位置修复，P6-04 涉及隔离恢复、凭据轮换和更新调度。第二批已按这组提交重新构建并验收。每份结论只对应各自批次。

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

批次 `8864255f91164974b5313391745af8f5` 已用 `6dff0445` 的 `scripts/build/` 和 `50de54ef` 的 `tests/build/{prepare_matrix,verify_matrix}.py` 组合复核。与当时保存的结果逐字节相同，摘要为 `d966004358ba6f1e4f03491d5833cf5f62f263ecc3001e5efdbcbdcf25d6aa79`。`7d6ab39e` 更新了缓存键算法，后续脚本也更新了源码和夹具清单。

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

## 2026-12-29 第二批 FE13.5 与 P6-04

框架 `1af07c41f5f6252b5f3e7084bee3963ed872dbf2`，批次 `79568eddf2374d14a0fa64660dca8f5c`。四组使用[上表](#当前准备脚本的默认来源)的同一组输入，沿用首批的基础和 Rust 镜像。A → C、B → D 分两路离线并行，依赖缓存预热，Cargo 目标互斥，计时包括等待。

- `versions.json` 的 SHA-256 为 `ae25654b91d4076868374d4ef697cbcc9040927f6754b290c46ee706aadcb4f6`。
- 工作区快照为 `a627f4478f6d4da9bc29af4774c90e5ffbe437fe5006624b6508afcea57e059c`。
- 四条 `test-integration` 命令均成功。首次汇总因旧调用未向 `cache_files` 传递前端类型而报错。`e581b617` 补齐参数、原版与重构版交叉拒绝和预算图篡改测试。保留原始输入、产物及回执，用修正后的验证器复验两次，结果 SHA-256 均为 `d8bec89283a872177e5ef78d6188f7fe46809165d68ff094a1e9d09c93f880b4`。

| 组合 | 总秒数 | Web 秒数 | 后端秒数 | 联调秒数 | 资源数 | 单文件字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 169 | 42.370 | 70.837 | 41.526 | 221 | 48880216 |
| B | 188 | 62.444 | 67.072 | 43.102 | 275 | 48932704 |
| C | 258 | 0.072 | 213.974 | 27.974 | 221 | 30532472 |
| D | 435 | 0.088 | 389.551 | 25.729 | 275 | 30574328 |

| 组合 | 运行编号 | 单文件 SHA-256 |
| --- | --- | --- |
| A | `20261229T103451Z-5ff6d9c00e844ecaa848769aef38bf9f` | `6dede9fbc19e3b1f14e1714ba7a9979b2142605bad03d9ba292a6dcdfe1e239f` |
| B | `20261229T103455Z-a8daf825419048d6ac9a26e02fb5a67b` | `f15d8d73cfcfdc2956de0fc62f3b908f247adfb5a5790b3fe2f65f7b87abd813` |
| C | `20261229T103745Z-baeeb50054554492b06d5f6c4dbb6f7e` | `5128e42db2ba633d8c01256d2bc184b05cd8f21e9b40509f46996393e2d36385` |
| D | `20261229T103804Z-3350c12e24dc48fda66e8b6518938888` | `5a6df1446674649717a1a38d59fb715c40491ad7db43039dde5a9a126dc42cd6` |

A 与 C 的 Web 摘要为 `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a`。B 与 D 为 `50295804a719c0ae9fe410e86e5001f1c8a5c13f6f9ce5473984a9a6ce62447a`。C、D 复用对应前端，分别核对编译清单、锁文件、预算和内嵌字节。四个真实服务共核验 992 项 HTTPS 响应，包括 gzip 与 Brotli。A、B 分别验证 Linux 和 Windows 代理的双客户端用例、首次启动、HTTPS/WSS、改密和重启。C、D 各自验证错误主机指纹在认证前被拒、两个 WSS 客户端对同一模拟会话的增量、审批及解决同步。

## 2026-12-29 增量批次 FE13.7 与 P6-06

批次 `5c478366933048a1854eb71a19c71484` 使用框架 `86728a78a88f15b125161aadeda84ab3050de6a7`、前端 `57496e870114ab88d3110135fc575cc0781d8701`、后端 `8b153297f8a6a9c7f414059043c5ed07f076c570`。main、联调分支和镜像与第二批相同。原试验在独立进程中传入两项新提交，配合 `e581b617` 的复验器。已将四个来源完整写入[独立提交清单](../../tests/build/pins/fe13.7-p6-06.json)。

要在新框架提交复测这一版产品，准备时和复验时传入同一份已核对的清单。新一轮将记录实际使用的框架提交、快照和运行编号。

```bash
set -eu
umask 077
pins=tests/build/pins/fe13.7-p6-06.json
python3 -EsB tests/build/prepare_matrix.py .local/matrix-increment --pins "$pins"
(
  cd .local/matrix-increment
  sha256sum -c devtool.sha256
  ./devtool build test-integration -b config-origin-backend-origin-frontend --jobs 4
  ./devtool build test-integration -b config-origin-backend-rust-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-origin-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-rust-frontend --jobs 4
)
python3 -EsB tests/build/verify_matrix.py .local/matrix-increment --pins "$pins"
```

清单仅接受四个既有分支名和各自的完整 Git 提交号，使用当前目录布局。禁止缺项、重复键、标签名或分支别名。把增量清单误用于第二批时，复验在读取产物前拒绝。复验须独立提供已审查的输入，不能用结果目录中自报的版本替代。

本批按 A、B、C、D 串行执行，从 10:46:08 至 10:59:41 UTC。再次核对 992 项 HTTPS 响应及双客户端交互。输入版本清单摘要为 `eddf63e1add55866a7788c3d62c2397c45206d05da245f45e5abc496f9e616f8`，快照为 `cd9332d33f0b39bb8d73feb96640a77bf0656fe2b8d3f738f05ceb7b057fe9ff`。新参数直接复验原始批次所得 JSON 与独立工具相同，SHA-256 为 `3c2206cc01301912d9eb2bd03f7a7663fa1efc1782e5b815b298153c562626d3`。

| 组合 | 总秒数 | Web 秒数 | 后端秒数 | 联调秒数 | 资源数 | 单文件字节 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 154 | 41.781 | 62.402 | 36.788 | 221 | 48880416 |
| B | 175 | 49.283 | 68.784 | 40.949 | 275 | 48935560 |
| C | 250 | 0.089 | 205.648 | 27.283 | 221 | 31257080 |
| D | 212 | 0.081 | 168.403 | 25.108 | 275 | 31308024 |

| 组合 | 运行编号 | 单文件 SHA-256 |
| --- | --- | --- |
| A | `20261229T104614Z-65fec403e8864debacfefb426d5108a4` | `7c4ebfeb0af28992210fc1f694e4470e44bf8f5ea29fd833dc5b00858ad5bbba` |
| B | `20261229T104900Z-28240f20bc87418eb842404cee53d90a` | `a95f8a7b5f3bd7f8c5b487f76fcb137a45bea141e4ee324a537eb26692f17798` |
| C | `20261229T105201Z-29fe1a315a2040f5aea8a4747ba02ab0` | `2333102df227eb11928fc7124eb0504cc8cf8a16622ceda24175613335b43583` |
| D | `20261229T105620Z-b0709de6850e401a84cfb330b0566aa4` | `74b1b208d39e543f3709e36062f9d1aeb72462080a0bd2bf10f6f4e3aaa843d4` |

A、C 的 Web 摘要与第二批一致。B、D 的 Web 摘要为 `58a9d07f59b5e10f85b5e45feb078dbb73630cdacc3e7838939faeeb23ede42a`，FE13.7 的 `nonTerminalWithoutTasksRaw` 为 1,449,226 字节，距 1,449,521 字节上限仅 295 字节。两套 Web 各编译一次，C、D 分别命中 A、B 的缓存。

## 2026-12-29 增量批次 FE13.11 与 P6-08

框架 `78574753d3c9492f493e93a63d897987ce4ebb9b`，批次 `7edcae1edd144164a8307dcc857d20da`。使用[独立提交清单](../../tests/build/pins/fe13.11-p6-08.json)，按上例替换 `pins` 路径和试验目录。原版源和联调方案保持不变。新 Web 取自 `80297ec48607634c32e34ede1895348b5547826a`，Rust 取自 `8b2491e9351b56da03502ac46588e5f5ca8d97f8`。未导入重构分支的完整产品。Web 子树 `601fe14dd1bc613dbbad9397b05d3e9704ddfba3`，Rust 子树 `abf41a51d62e16b1ac3add3c96de6789b244b4ff`。

未指定镜像，复用本地构建好的基础镜像、Rust 镜像及核过的下载缓存。Web 和 Cargo 编译缓存均为空。`OFFLINE=1`、`--jobs 4` 下依次运行四组 `test-integration`，均通过。A、C 对应 Web 摘要 `a60ffc8017a1ad46748dd5a148aaeb5f1fc199f2a018f75721d8fc52cf693b3a`，B、D 对应 `36e862842af49fc019434887c09415da7f5eb4c914f7133a61b6971a8f17af95`。两份 Web 各编译一次，切换后端时复用。四组共验证 992 个文件，包含各自编码副本。

| 组合 | 总秒数 | Web 秒数 | 后端秒数 | 联调秒数 | 资源数 | 字节 | 单文件 SHA-256 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| A | 167 | 41.225 | 76.691 | 40.163 | 221 | 48,880,200 | `4e8ce385c01144ffd4afdc562f42f9f6a894f51b097df82828b8583d725071b5` |
| B | 196 | 49.490 | 82.316 | 47.937 | 275 | 48,935,352 | `18569d76a82bd164717c4c2e30bf02d522507ee31753fed3fd7ac8349251d324` |
| C | 336 | 0.104（命中） | 291.949 | 26.034 | 221 | 31,341,944 | `3403c676f4cc949c2500a74c315497912455597a12f5e65d830d6f1a5f4e5d79` |
| D | 239 | 0.088（命中） | 192.469 | 25.768 | 275 | 31,343,608 | `c8d34a4f1853c143e65b74d9136f580fdf452d2323a07d132e0424f367a5d1a8` |

`versions.json` 摘要为 `55d64ad50ead7fda6c0fe6b532eb7e8da525d2a4cb4fb22fbe895b20f709e485`，快照为 `2f680d14cfa3ff724a1a1e5c7e3868e04a2734373cfbcd502f47559ff1d624c0`。用新清单重新复核产物、回执、缓存和来源，所得结果与原始 JSON 逐字节相同，SHA-256 为 `c30fd3d52340554eeb628be283d597ff05d1dde8c0f615c3aba00047f6e70d7d`。

<a id="branch-sync"></a>
## 2026-12-29 特性分支同步预演

以 `d70b39e9` 为框架基准，分别在无远端的独立检出预演。以下结果与固定四组联调分列。预演目录、合并提交和产物均未推送到前后端开发分支。原版 A 仍是主线入口。

### 前端 FE13.8

`65b82a25928de0e6bad9a5d0d413787da1b4d320` 与框架有 8 项冲突。前端分支需要保留自己的 `rust-frontend/` 和验收脚本，继续使用主线的 `frontend/`、`backend/`。预演按下表解决冲突。

| 文件 | 处理 |
| --- | --- |
| `Makefile`、`scripts/container-build.sh`、`scripts/container-job.sh` | 沿用删除结果。保留原生任务和依赖，避免重建第二个总入口。 |
| `.github/workflows/ci.yml` | 使用主线工具校验，保留 A/B 双任务。每路明确传入配置全名，报告按 Web 路径和组合区分。从 `RUNNER_TEMP` 读取本次附件，移除旧 `steps.checks.outputs.logs`。 |
| `scripts/collect-release-notices.py`、`scripts/inventory-linux-candidate.py` | 统一接收当前任务传入的 `--frontend`，按所选目录核对清单和许可。 |
| `scripts/portable-bundle-smoke.py` | 使用 `--assets-manifest`，按资源表逐文件检查 HTTPS。后续 `371209a7` 已将同一核验扩展到含保留资源的 Python 候选。 |
| `docs/index.md` | 合并两侧文档导航。同步时一并核对 FE13 当前说明和依赖旧选择器的测试，早期命令仅作历史记录。 |

仅增加 [B 模板](../../tests/build/profiles/config-origin-backend-rust-frontend.toml)至 `configs/build/`。未提交合并快照 `96aa5df32c74f82e7e12e4dcf74921e90f52a27aa8dd6fd2801546f71af99782` 通过 59 项框架测试、契约和联调。单文件 `34525bae04c7cd8f93d3ca68d4e980431287d51f0f37f43e2a45dd6868e61d03` 通过双客户端测试、275 项 HTTPS、WSS、首次登录、改密和重启。

46 项资源预算和两项完整依赖预算均通过。`cleanDist` 为 3,350,655 / 3,400,000 字节。`nonTerminalWithoutTasksRaw` 仅余 101 字节，`sessionPreferences` 仅余 24 字节。后续新增交互时先复查模块归属及拆分，不自动放宽门槛。前端分支旧 `test_fe13_build.py` 的选择器夹具仍引用已删除的 Makefile 和脚本，迁移时须对照 [Devtool 选择测试](../../tests/build/test_profiles.py)改写。`AssetAssembly` 和分支专项产品检查继续保留。

### 后端 P6-07

`63277ef6e5029d7ca6106d166cd837451552241c` 与框架可自动合并。原后端目录仍是 `rust/`。预演先核对 Git 树，再将目录移至 `rust-backend/`，只启用 [C 模板](../../tests/build/profiles/config-rust-backend-origin-frontend.toml)。迁移前后 Rust 子树均为 `abf41a51d62e16b1ac3add3c96de6789b244b4ff`。隔离任务内部会把副本放到 `rust/` 供原有工具使用。正式迁移时需同时核对仍在宿主机运行的特性分支脚本、CI 和清单生成器里的路径。

`test_rust_quality.py` 会读取旧任务清单。预演仅将其固定历史输入留在临时 `integration/sources/backend/scripts/`。迁移时应改为核对当前任务集合，不恢复旧入口。三项原生命令分别用时 16、87、230 秒，59 项框架检查、契约与 Rust schema、221 项 HTTPS、SSH 主机身份拒绝及双 WSS 客户端均通过。隔离合并快照 `ec9ca5439df3953a17c46efb07958f9f915c13b9c069b99d077e6520eb0923a8` 对应单文件 SHA-256 为 `6320af743b066c6e146d8820b868381e56443cba64aacedd4282247a31765977`。

两次预演均使用断网容器、预热下载和 `--jobs 4`。配置就位后，按下例运行，后端分支将配置改为 `config-rust-backend-origin-frontend`。独立联调分支需要同时带齐两套实现和 D 模板。两次预演只覆盖下列三个入口，其他测试、候选、迁移和远端 CI 按对应分支另行验收。

```bash
sha256sum -c devtool.sha256
profile=config-origin-backend-rust-frontend
./devtool build test-framework -b "$profile" --jobs 4
./devtool build test-contract -b "$profile" --jobs 4
./devtool build test-integration -b "$profile" --jobs 4
```

### FE13.11 与 P6-08 的增量检查

相对 FE13.8、P6-07，分别用 `d70b39e9` 和 `5e2b9a16` 作为构建分支提交，交叉重放 8 次合并检查。前端仍是上述 8 项冲突，后端均可自动合并。沿用预演处置后，前端的 CI 仍能保留 A、B 两路，后端按原方式启用 C。两个预演副本的 CI 和 Python 依赖缓存用例均通过。前端 6 项构建依赖与契约、3 项装配测试通过。前端旧 `BuildSelection` 有 5 项仍依赖 Makefile，后端质量测试在没有历史任务清单时失败。同步时要处理这两项。此处仅统计对应代码版本。新文档和清单的合并结果须单独复核。

P6-08 的新增脚本有两项独立要求。

1. `scripts/verify-rust-transfer.sh` 及 `scripts/rust_transfer_rehearsal/native.py` 要求程序、Rust 和 Web 提交相同。C、D 的两项来源独立。若接入跨主机转移演练，要分别核验两个来源并保留各自回执。不要省略提交检查。
2. `scripts/verify-rust-python-upgrade.sh` 要求指定的旧镜像、五个独立 wheel、宿主虚拟环境及 `ee625a36` 的 Git 历史。现有 Rust 编译镜像不满足全部前置条件。`test-integration` 和 `test-backend` 均不覆盖这两项演练。

<a id="upload-fixture"></a>
## FE13.5 上传测试复核

D 的一次 `test-frontend` 在 `project-upload.mjs` 的第 320 项等待工作目录变化提示时超时。B 在相同 Web 摘要下通过，单独复验也通过。`d70b39e9` 的 D 组再次执行时，未修改原始夹具，第 320 项耗时 6.678 秒通过。该例使用模拟接口，只按 URL 等待 `/control`。控制旧请求先返回时，它会接受原目录的答复，等待两帧后仍可能赶在新目录生效前选中文件。模拟端拦截到上传尝试，界面显示上传连接异常。原始日志没有完整的响应顺序，不能认定为首次超时的唯一原因。

仅在独立夹具副本试验改为核对同源 URL、GET、成功状态、目标、连接代次、会话与新工作目录。FE13.5 和 FE13.8 的单项 Chromium、语法和格式检查通过。旧回复先到时可继续等待新回复，始终返回旧目录时仍在原 30 秒上限失败。正例与负例均检查零上传、零命令、草稿不变。未改产品代码、正式冻结树或前端开发分支，修正后的单项结果不替代整套验证。

## FE13.11 侧滑与身份切换复核

`78574753` 的独立 B 组候选在 `test:workspace-boundaries` 等待登录页用户名输入框时触发 8 秒超时。框架在 `test-frontend` 停止，没有生成候选。原版 FE13.11 的该入口独立运行通过，含 20 组面板检查、菜单 7 路和计划 6 路。首次日志未记下当时身份请求的先后次序。

在断网模拟环境中短暂延后 401 之后的身份核对，能复现相同超时。旧工作台已经卸载，模拟接口提前返回另一个账号的已登录身份。产品按账号变更规则保护原页面，因此没有出现预期的登录框。独立夹具试验保留原时限和断言，仅在第二次登录提交后才响应新账号，之前仍用原匿名答复。FE13.5 和 FE13.11 的侧滑检查均通过。延后核验时实际顺序为匿名、登录、新账号。一直不恢复时仍按 8 秒超时，未产生额外的非认证写入。上述试验不更改两条特性分支和任何冻结源码。
