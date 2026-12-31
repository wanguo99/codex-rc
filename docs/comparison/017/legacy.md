# 017 · 历史适用性

[固定清单](../../../integration/batches/017.json) · [主线功能与实际后端记录](features.tsv) · [分组验收](../../acceptance/017/README.md)

本表按 `7802d126` 的[后端逐项记录](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/docs/progress/backend.jsonl)核对。行号指该文件，从 1 起算。原“不适用”18 项均记录于 `76d85e70`。其中 F02-016 仍有生效页面操作，F05-062 涉及旧数据。两项都需要实际核验。以下判断只用于评估 017，不更改产品定义和上游登记。

### 18 项原“不适用”

| 编号（行） | 本批适用性与证据 | 剩余边界或复验条件 |
| --- | --- | --- |
| F01-002（2） | 安装配置有差异。[Python 直读](../../acceptance/017/direct.json)核对默认状态目录，[Rust 缺参试验](../../acceptance/017/legacy-017.json)确认要求显式指定状态目录 | 保留各自配置入口，不能把路径拒绝解释为已承接原默认目录 |
| F02-016（71） | 适用。[Rust 初始化](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/rust/src/auth.rs)核验可信入口。服务对照 `login` 含 Python 和 Rust 初始标记、外部请求与切换监听 | 逐组查 `login` 退出及 H020 样本，随机初始口令不能替代可信入口限制 |
| F05-062（223） | 适用。[隔离扩展检查](../../acceptance/017/legacy-017.json)覆盖 C 配对中的 Python 和 Rust，各 5 个旧标记输入通过 | 只核对离线归属清单和路径，未开放本地直连 |
| F24-089（1370） | 旧受管源码部署有条件适用。主线 `test_release_publisher` 覆盖模拟发布回退。[09 回退](../../acceptance/017/migration.md)用整套合成状态 | 未迁移或切换实际旧部署，两类回退分开判定 |
| F24-095（1376） | Python 构建专用。`test_sqlite_build_cache` 核对缓存命中和损坏拒绝 | Rust 独立依赖链另验，不能用此用例证明 Cargo 的缓存完整性 |
| F24-113（1394） | 旧 Windows 图形启动窗口的本机配置不在 Linux 服务发行范围 | Windows SSH 目标仍适用，未测原生窗口配置 |
| F24-114（1395） | 旧窗口的本机启停不在现行发行范围。Linux 服务退出另见 [INT-013](../../issues/review.md) | 端口占用、窗口控制及账户复用的原生行为未验 |
| F24-115（1396） | 旧图形窗口首次口令清除不适用于当前 Linux 入口 | 初始化访问限制与界面清除是两个断言。未验证历史窗口 |
| F24-116（1397） | Windows 服务端安装器停发，保留原有隔离检查脚本 | 未在 Windows 安装，未将交叉编译算作实机验收 |
| F24-126（1407） | 两端均涉及命令诊断。[四组版本及维护验证](../../acceptance/017/maintenance.json)核对版本、标准错误、退出与残留 | 仅覆盖本次调用。其他构建命令和正式包未全部核实 |
| F24-129（1410） | 部署模板有条件适用。`test_release_publisher` 为模拟，[现行模板](../../../examples/usr-local/codex-rc.service)可静态核对 | 未对实际托管账号、目录权限或停服策略做线上验收 |
| F24-130（1411） | 独立运维。[模板检查](../../acceptance/017/local-helpers.json)只读核对配置 | 未连接、变更或重启 FRP |
| F24-131（1412） | Python 开发辅助入口。[替身解释器](../../acceptance/017/local-helpers.json)参数和退出匹配 27/27 | 不代表最终二进制启动检查 |
| F24-156（1437） | Python 审计专用。[环境与锁解析](../../../scripts/audit-dependencies.py)仍是主线责任 | 017 没有成功的完整联网审计，不能据离线检查判定所有环境组合 |
| F24-157（1438） | 两端适用。`test_dependency_audit` 核对不完整结果的拒绝。INT-018 仍阻塞 | 提供当前锁、确切候选、独立签发及可信摘要绑定的完整回执，逐组重新验证 |
| F24-158（1439） | Python 审计例外只适用于原限定的 Pillow 告警、版本和有效期 | 打包当日用完整报告验证。此次没有使用例外条款放行 |
| F24-159（1440） | Python 单文件的图像模块排除。[原版独立构建](../../acceptance/017/original-build.json)产出可测试程序 | 正式发行包未生成，不能推断最终归档成员。Rust 直接编译另验 |
| F24-160（1441） | Python 归档的启动前检查。主线测试和 [Git 源码归档](../../acceptance/017/original-build.json)只覆盖各自范围 | PYZ、平台包及外层成员仍须对实际发行包验证。Rust 的双来源打包夹具差异见 INT-015 |

### 5 项部分实现

F01-049 的最近记录为 `510d25b8`，其余四项为 `27d2dac6`。[补充检查](../../acceptance/017/offline-supplement.json)保留 Python 模块、跳过数和用例摘要。A、B 的 `test_windows_platform` 各 9 项全部跳过。Windows 作为 SSH 目标和作为服务宿主需分别判断。

| 编号（行） | 本批依据 | 复验边界 |
| --- | --- | --- |
| F01-010（10） | P0。Python 直读检查普通用户与模拟特权身份，Rust 核验 [Unix 身份](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/rust/src/platform/unix.rs) | 缺 Windows 原生有效令牌及初始化前拒绝的对照 |
| F01-049（49） | P0。Rust [Windows 路径检查](https://github.com/wanguo99/codex-rc/blob/7802d126bc4c418950787b0ab89d5c56583c3d36/rust/src/platform/windows.rs)含本地路径及用户目录处理 | 缺实机固定 NTFS、目录选择及无效卷的验证 |
| F01-050（50） | P0。Windows 源码含父目录和私有句柄检查，Linux 私有目录验证另记 | 缺 Windows 所有权、继承、链接和 SQLite 辅助文件检查 |
| F01-051（51） | P0。Linux 服务启停和退出有独立实测 | 缺 Windows 实例锁、目录别名、多地址排他与绑定失败后释放验证 |
| F05-033（194） | P1。Python `test_windows_remote_policy` 四项模拟检查均执行，涉及显式固定、回环、本机身份和授权限制 | Windows 宿主的例外范围需先确认，随后在原生环境核验。模拟 Windows 目标不能替代 |

原“不适用”与“部分实现”是开发记录分类，表内的 P0、P1 是功能优先级。缺陷销号按[问题台账](../../issues/review.md)独立判定。
