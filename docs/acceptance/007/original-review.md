# 007 · 原版独立包来源复核

**原版入口和资源来源可追溯。007 复核的是 001 已构建的同一份本地候选，未新增独立构建或发行。** 两批主线均为 `315a1e8b`。用 [007 固定清单](../../../integration/batches/007.json)在原隔离件上重读 [001 原件](../001/original-package.md)，所得回执与 [001 机器记录](../001/original-package.json)逐字节相同，SHA-256 为 `715cee4a34a2fa33ee9f3cf8f58ca0e8b37540ac7194d5ae4a93ca599b533c49`。唯一的独立构建编号保存在[复核记录](original-review.json)的 `package.run`。只计一次。

## 哪些摘要应该相同

对照 [001 矩阵](../001/matrix.json)和 [007 矩阵](matrix.json)。下表为 SHA-256 前八位，工具核对完整值。每批四组内的程序均各不相同。

| 组别 | 001 程序 | 007 程序 | 001 Web | 007 Web | 来源 |
| --- | --- | --- | --- | --- | --- |
| A | `31c3f32d` | `31c3f32d` | `a60ffc80` | `a60ffc80` | Python、原版 Web |
| B | `d7f1b5e9` | `6768a140` | `268bab3a` | `490142d2` | Python、新版 Web |
| C | `86f6adb8` | `4caaadbb` | `a60ffc80` | `a60ffc80` | Rust、原版 Web |
| D | `3cd7e1b7` | `45366540` | `268bab3a` | `490142d2` | Rust、新版 Web |

- 打包前，独立构建的 `serviceSha256` 仅与 A 程序相同。`frontendSha256` 对应 221 个文件，与 A、C 相同。B、D 同批共用新版 Web。共享页面不能证明后端相同。
- 加入构建标记、保留资源和压缩件之后，`stagedFrontendSha256` 为 `f9322324…`，包内程序 `binarySha256` 为 `61a672be…`，均未匹配任何矩阵项。Linux 归档另有独立摘要 `22bdb4fd…`。原版来源由选中目录、打包前后两套清单和前版留存记录衔接。

## 分层证据

[工具](../../../integration/package_review.py)读取本地 Git 对象和联调提交 `43bf0507` 的证据。主线源码行号均指 `315a1e8b`。涉及私有归档、运行时响应的结论来自 [001 原始检查器](../../../integration/original_release.py)和既有回执，本次离线工具不打开归档、不运行产品。

| 核对项 | 复核结果与边界 |
| --- | --- |
| F24-094、096 独立来源 | 按路径、内容和可执行位重算 1,158 个主线文件，快照为 `b5584140…`。主线无根级 `versions.json` 或新版源码目录。两批各自的四条源码映射、根树、子树、锁文件、契约及 Devtool 0.35.14 均可由固定 Git 对象复算。原检查器 95–161 行另查独立检出、清洁状态、配置、构建工具、镜像和实物。源码包仅有本地验证。 |
| F24-097～099 页面、单文件与前版 | 前序 `91a7096a` 是主线祖先。原检查器 50–93、189–224 行核对前后首页、46 个前版独有资源、46 个共享资源和单代历史，现版与独有项不重名，共享项须同内容。包中 JS/CSS 125 项、字体 19 项。合并清单共 352 项，扣除私有 `portable-release.json` 后公开 351 项。固定脚本 `scripts/build/python-release.sh` 5–24 行、`http_assets.py` 7–45 行与 `release.py` 249–295 行涵盖旧页面、HTTPS 字节及编码、内部清单 404 和 Python 前版升级回退。没有新增浏览器实测或 Rust 升级结论。 |
| F24-100、101 组件与归档 | 原检查器 198–251 行核对两个内部清单与候选程序、前序及提交的绑定，记录 1,183 个 Python 模块、94 个原生条目。归档为 50,158,923 字节。`scripts/build/release.py` 156–189 行通过托管解包器复核内外摘要、权限、程序和证据。六个成员逐一见 `package.archiveMembers`，不含内部清单。 |
| F24-103 打包环境 | 原检查器 164–167、208–225 行要求框架、契约、前端、后端和集成五份同快照成功回执。`scripts/build/release.py` 192–216、506–514 行核对开发与打包环境逐模块测试编号、数量、跳过及其摘要。共 1,011 项，含 10 项跳过。 |

[原命令记录](../../../integration/README.md#主线原版独立构建)先在独立检出选择 `./devtool config set -b config-origin-backend-origin-frontend`，再用 `OUT=.local/exports/candidate-01 PORTABLE_BASELINE="$previous" RC_ONLINE_AUDIT=1 ./devtool build package --jobs 3`。001 首次未选配置时退出 2。[发布工作流](../../../.github/workflows/linux-release.yml) 44–69 行直接指定 `./devtool build package -b config-origin-backend-origin-frontend`。两种写法落在同一[配置](../../../configs/build/config-origin-backend-origin-frontend.toml)，均选 `backend/` 和 `frontend/`。本次仅核对命令与配置。

## 仍缺哪些证据

- **原版候选的第三方交付**。内部复核有 122 项。`python/http_ece==1.2.1` 缺许可原文。[仓库副本](../../../packaging/notices/http_ece-1.2.1.LICENSE)摘要与记录相同，仍须将包内模块与上游固定提交 `676b0096206abc8b7689ea714c920a3c9a1d32dc` 对照，再按[发布检查表](../../release-checklist.md) 28–36、144–145 行复核保留资源、内联与原生组件、最终 NOTICE 及对应源码交付。两份内部清单仍要求人工复核。
- **发行条件**。还缺该候选的公开源码下载核对、随包说明与模板逐项核对、Ubuntu 22.04 构建和 24.04 下载复验及内部制品交接。没有标签、签名或公开发布证据。F24-102 和检查表 133–149 行的独立验收另计。主线提交改变时须在新清洁检出重验。
- **联调组合的可信审计**。[007 工程](engineering.md)与包构建分开计数。[A](engineering-A.json)、[B](engineering-B.json) 的 npm 和 pip-audit 摘要均与 `scripts/build/testing.py` 38–77 行成功一次的记录一致。没有据此补写独立包的原始审计日志。[C](engineering-C.json)、[D](engineering-D.json) 均退出 2，缺各自 Rust 提交及 Python、npm、Cargo 锁文件对应的外部可信审计回执和独立校验值。[INT-018](../../issues/README.md) 仍开放。001 [B](../001/engineering-B.json) 首次前端失败、后端未运行，[C](../001/engineering-C.json) 首次后端失败。补测状态分别为成功和审计未完成，见 `separateRun`，没有覆盖首败。

## 只读重算

在含两批固定提交及证据提交的完整本地仓库根目录执行。第一条核对公开记录和生成结果，第二条运行离线单测。

```bash
python3 -EsB integration/package_review.py
python3 -EsB -m unittest discover -s integration -p 'test_package_review.py' -v
```

持有既有隔离复核回执时，将 `receipt` 指向仓库外该文件，可额外核对逐字节一致性。公开材料本身不能证明私有命令重新执行过。`--emit` 要求提供复核回执，只向标准输出生成 JSON。

```bash
python3 -EsB integration/package_review.py --receipt "$receipt"
python3 -EsB integration/package_review.py --receipt "$receipt" --emit | cmp - docs/acceptance/007/original-review.json
```
