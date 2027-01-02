# 010 · 历史适用性与五项部分实现

**暂缓收录。** [联调 10](../../progress/frontend-fe13-integration.md#final-review) 要求按实际能力判断。后端仍记为“不适用”的 18 项中，**F02-016 人工初始化后的可信入口、F05-062 历史归属标记都已适用**。两项有服务或离线证据，尚不能据此认定 D 组合的页面和全部运行环境已通过。F01-002 需决定安装入口，4 项取决于部署或两套工具共同承担的要求，另有 1 项独立运维、6 项 Python 专属、4 项旧窗口。另列的 5 项部分实现均保留原状态和优先级。

[010 固定来源](../../../integration/batches/010.json) · [程序矩阵](../../acceptance/010/matrix.json) · [001 旧判定](../001/legacy.md) · [010 台账变更](ledger/README.md) · [后端逐项记录](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend.jsonl#L2-L1441)

- 主线 `315a1e8b`、前端 `7b73c57c`、后端 `cae2643a`、联调 `8ec1d1c8`。从 001 后端 `dc3b2d55` 至 010 的 58 条 F 更新均在本表之外。18 项来自 `76d85e70`，在 942 项后端开发队列之外。队列内 937 项已实现，另 5 项部分实现。这里复核适用性，未改开发台账。
- [服务 C](../../acceptance/010/service-C.json) 为原版 Web 加 Rust，[服务 D](../../acceptance/010/service-D.json) 为新版 Web 加 Rust。下表按两份 JSON 的 `attempts.专项名` 查首轮、原样复验和适配执行，详见[服务差异](../../acceptance/010/services.md)。无 HTTP 采样的成功脚本只采用其内部断言。C 的[原生补查](../../acceptance/010/native.json)中 `legacy` 为另一次扩展检查，不能移给 D。
- U 号取自[本批重建](units/README.md)后逐字节相同的 [Python 参考表](../001/units/python.tsv)。这些检查只能说明原版。Python 直接检查[首轮](../../acceptance/010/direct.json)和[复验](../../acceptance/010/direct-repeat.json)各 16 项成功、1 项失败，失败为 F19-007。下表只引用其中两个成功用例。
- 23 项仅 F02-016 直接关联 [W03-174](../../product-inventory/interactions/W03-02.md#w03-174)。[前端台账](../001/interactions.tsv#L261)保留部分验证，H022 为提交，H027 为依赖。旧版页面模拟、服务状态码及本批实际浏览器行为须分别判断。

## 18 项原“不适用”记录

括号内的行号指固定后端 `docs/progress/backend.jsonl`。复验列说明责任方和补证条件，不要求为本轮恢复停发的产品入口。

| 主线编号（行） | 010 适用性 | 本批依据与差异 | 复验条件 |
| --- | --- | --- | --- |
| [F01-002](../../product-inventory/features/F01.md#f01-002)（2） | 安装入口有差异 | [Python](../../../integration/reference_direct.py#L30-L35) 解析默认私有目录，空白配置报错。[Rust](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/config.rs#L424-L431) 要求显式独立目录。C 在 [缺目录检查](../../../integration/legacy_markers.py#L10-L16)中按预期拒绝。另有 [C/D 旧库启动拒绝](../../acceptance/010/migration-review.md)，两者条件不同。 | 发布方明确首次安装如何选目录，C、D 分别核对无配置、空值、显式新目录及重启，保留旧库隔离。 |
| [F02-016](../../product-inventory/features/F02.md#f02-016)（71） | 适用，服务已测 | 早期记录仅有随机初始化。[当前实现](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/store/admin.rs#L51-L103)也支持手工初始化。C/D 的 [login](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_login.py#L139-L206) 首轮通过，夹具构造初始标记。可信与外部入口的 H020 分别 200、403。切换监听后 H027 仍要求改密，H022 返回 403 且无新登录，恢复可信入口后 200。 | 前后端联验 W03-174 的提示、停留表单及再次提交。单独的 `admin_cli` 在 C 首轮通过，D 首轮初始化到 15 秒超时、复验通过。后端需解释首次超时。 |
| [F05-062](../../product-inventory/features/F05.md#f05-062)（223） | 适用，离线已测 | [当前实现](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/targets/ownership.rs#L134-L160)读取唯一旧标记，只检查路径格式。C 的 [扩展夹具](../../../integration/legacy_markers.py#L17-L34)在 Python 和 Rust 各测 5 例。单标记、再加无标记所有者均保持原评估，重复标记、相对路径、含父级路径均拒绝，原库快照不变。 | 后端在 D 独立补查相同五项，保留标记与实际授权分离。C/D 常规 `target_requests` 各 34 个 HTTP 样本并不包含这五项补查。 |
| [F24-089](../../product-inventory/features/F24.md#f24-089)（1370） | 旧受管源码部署有条件适用 | [U0705](../../../tests/test_release_publisher.py#L237-L264) 模拟健康检查失败后恢复单元及旧程序。C/D 的 [deployment](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_deployment.py#L84-L102) 测发现接口和消息限额。本批[数据库迁移](../../acceptance/010/migration-review.md)亦未切换旧服务单元。 | 若接管旧部署，运维须在等效隔离部署验证显式选择、原配置及授权、健康切换、旧目录保留或清理和失败回退。 |
| [F24-095](../../product-inventory/features/F24.md#f24-095)（1376） | Python 构建专用 | [U0862](../001/units/python.tsv#L863) 核对 SQLite 缓存命中不联网、损坏时拒绝。Rust 的 [Cargo.lock](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/Cargo.lock#L1555-L1558) 锁定 `libsqlite3-sys 0.40.0`，没有 Python 注入流程。 | 构建方分别核对 Python 缓存来源及候选所用 SQLite 版本、Rust 的实际链接来源和分发清单。 |
| [F24-113](../../product-inventory/features/F24.md#f24-113)（1394） | 旧窗口不适用 | 主线[停发 Windows 服务端](../../../README.md#L11)。U0320 测旧配置拒绝相对路径和异常端口。当前 CLI 没有窗口设置。 | 若恢复窗口，桌面端复测绝对目录、端口、注册设置及重启后保留。 |
| [F24-114](../../product-inventory/features/F24.md#f24-114)（1395） | 旧窗口不适用 | U0319、U0321 测端口冲突、账号复用和启停。C/D 的 `installed`、`service_exit` 首轮通过，仅覆盖 Linux 服务入口。 | 若恢复窗口，桌面端复验就绪后打开、忙时防重复、关闭时仅停自身服务。 |
| [F24-115](../../product-inventory/features/F24.md#f24-115)（1396） | 旧窗口不适用 | 清除首次显示没有本批直接窗口用例。C/D 的 [service_exit](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_service_exit.py#L57-L63) 核对终端首次显示一次、重启不显示。 | 若恢复窗口，桌面端复核手工清空、停服清空和账号状态不变。 |
| [F24-116](../../product-inventory/features/F24.md#f24-116)（1397） | 旧窗口不适用 | 主线保留[安装器脚本](../../../scripts/test-windows-desktop-installer.ps1#L1)，本批未执行。Linux CLI 及 Windows 目标模拟均未运行旧安装器。 | 若恢复发行，发布方复核 Windows 安装、状态隔离和卸载。CLI 宿主与远程目标各自验收。 |
| [F24-126](../../product-inventory/features/F24.md#f24-126)（1407） | 两端部分适用 | U0052～0056 覆盖原版严格封装。跨结构预演 `invoke` 未单独拒绝非空标准错误。C/D 的 [service_exit](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_service_exit.py#L19-L109) 首轮通过，覆盖 10 种异常诊断、两种停服信号及唯一退出确认。 | 构建方逐个列出严格封装的候选命令，复验干净成功、成功但告警、非零退出。服务停服只说明该入口。 |
| [F24-129](../../product-inventory/features/F24.md#f24-129)（1410） | 托管部署有条件适用 | U0287 核对状态目录。[托管模板](../../../examples/usr-local/codex-rc.service#L8-L16)固定工作目录和独立 HOME，3 秒重试、15 秒停服。[个人模板](../../../examples/linux/codex-rc.service#L7-L11)为 5 秒重试。C/D 的 `managed_updates` 测更新流程，未启用这两个服务单元。 | 若纳入托管部署，运维逐项验证实际单元、状态根、重启间隔及停服上限。 |
| [F24-130](../../product-inventory/features/F24.md#f24-130)（1411） | 独立运维 | [本批辅助检查](../../acceptance/010/local-helpers.json)中模板 7 项静态检查通过，`runtime=not-run`。转发客户端由部署者单独管理。 | 仅在采用该模板且获授权时，由运维另验单元顺序、故障恢复、端口和独立启停。 |
| [F24-131](../../product-inventory/features/F24.md#f24-131)（1412） | Python 开发专用 | [本批辅助检查](../../acceptance/010/local-helpers.json)中替身解释器 27/27 匹配，覆盖工作目录与参数转发。Rust 发行程序不选择 Python。 | 开发启动脚本有改动时，原版维护者复验虚拟环境优先、系统解释器回退与原参传递。 |
| [F24-156](../../product-inventory/features/F24.md#f24-156)（1437） | Python 审计专用 | [解释器与锁解析](../../../scripts/audit-dependencies.py#L13-L28)按当前平台筛选。[A 工程](../../acceptance/010/engineering-A.json)完成，不足以证明全部环境标记或异常锁分支。 | 原版构建方补合成标记命中与排除、规范化名称、缺失版本、范围及多重约束。Rust 依赖单列。 |
| [F24-157](../../product-inventory/features/F24.md#f24-157)（1438） | 两端部分适用，审计阻塞 | U0316、U0317 检查 Python 报告不完整及退出状态。[C](../../acceptance/010/engineering-C.json)、[D](../../acceptance/010/engineering-D.json) 的后端工程均缺 Python、npm 可信审计，退出 2，保留 INT-018。 | 工程负责人补齐同来源完整审计，分别复查空结果、缺项、跳过及报告与退出码矛盾。服务通过不能消除阻塞。 |
| [F24-158](../../product-inventory/features/F24.md#f24-158)（1439） | Python 审计专用 | U0316～0318 核对[主线例外条件](../../../scripts/audit-dependencies.py#L31-L61)。仅限指定 Pillow 版本的唯一登记项、无修复版本且早于 2027-01-15 UTC。 | 原版构建方以构建当日完整报告重新判断。到期、修复已发布或条件不符须停止沿用。 |
| [F24-159](../../product-inventory/features/F24.md#f24-159)（1440） | Python 单文件专用 | [Linux 打包参数](../../../scripts/build-platform-probe.py#L90-L94)排除两个图像计算模块。[原版独立包](../../acceptance/010/original-review.md)已生成。Rust 直接编译，C/D 的 `media49` 首轮通过只反映图片用例。 | 构建方对照探针、普通程序、前版及候选的实际参数与归档，另按 F13-029 验证 Rust 图片行为。 |
| [F24-160](../../product-inventory/features/F24.md#f24-160)（1441） | Python 单文件专用 | U0057 检查模拟 PYZ 和外层目录，[构建入口](../../../scripts/build-platform-probe.py#L161-L164)另查产物。C/D 的 `package_info`、`platform_package` 首轮与复验均因单来源断言失败，另用双来源适配通过。 | 发布方逐产物核对内外归档、模块及动态库。Rust 包应独立验证多来源声明，保留 INT-015。 |

## 5 项部分实现

[后端台账](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/docs/progress/backend.jsonl#L49-L51)中的 F01-049 最后记录在 `510d25b8`，其余 4 项在 `27d2dac6`。[本批原生检查](../../acceptance/010/native.json)中 C、D 在 Linux 各通过 499 项，常规运行各忽略 4 项。另有定向检查。上游记录的交叉构建与本批 Linux 运行都无法提供 Windows 原生运行结果。后端及平台维护者需对目标平台分别提供程序来源、系统条件及行为回执。

| 主线编号（行） | 优先级及状态 | 已有证据与差异 | 复验条件 |
| --- | --- | --- | --- |
| [F01-010](../../product-inventory/features/F01.md#f01-010)（10） | P0，部分验证 | [Python](../../../integration/reference_direct.py#L37-L40) 测普通用户和模拟特权身份，C/D 的 `installed` 测普通用户。Rust 在 [Unix](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/unix.rs#L10-L17) 核对实际与有效身份，在 [Windows](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/windows.rs#L113-L138) 检查有效令牌。U0995 跳过。 | 区分主线 Linux 承诺和新增平台。原生系统上核实普通用户可启动，管理员或系统令牌在初始化及绑定前拒绝，并单列 Apple Silicon 的运行证据。 |
| [F01-049](../../product-inventory/features/F01.md#f01-049)（49） | P0，环境受限 | 历史适配提供用户本地应用数据位置。Rust 生产入口要求显式独立目录，[卷与路径检查](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/windows.rs#L156-L199)要求固定 NTFS，[已知文件夹](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/windows.rs#L456-L471)供临时原生核验。U0993 跳过。 | Windows 实机核实独立目录选择、当前令牌对应的恢复目录、固定 NTFS 可用及不支持卷和名称的拒绝。 |
| [F01-050](../../product-inventory/features/F01.md#f01-050)（50） | P0，环境受限 | [Windows 句柄与权限检查](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/windows.rs#L216-L347)及 [SQLite 辅助文件用例](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/windows.rs#L601-L627)已在源码。U0992、U0994、U0997、U0998 跳过。Linux 私有文件检查没有覆盖 NTFS。 | 原生复核父目录句柄、用户所有者和权限继承、重解析及多链接处置、数据库 WAL 与共享内存文件的权限。 |
| [F01-051](../../product-inventory/features/F01.md#f01-051)（51） | P0，部分验证 | [单实例锁](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/platform/mod.rs#L95-L127)按一个状态目录管理，历史适配对多个目录按身份去重。C/D 的 [installed](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_installed.py#L114-L124)已测 Linux 重复实例、端口冲突与监听释放。U0990、U0996 跳过。 | Windows 实机核实目录大小写别名、进程退出后重开、[各地址排他](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/listener.rs#L30-L67)和部分绑定失败后的完整释放，明确多目录适用性。 |
| [F05-033](../../product-inventory/features/F05.md#f05-033)（194） | P1，部分验证 | Python U0747、U0999～1002 测历史宿主远程限制，U0991 跳过。Rust 的[本机判定及当前用户例外](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/trust.rs#L287-L342)有[合成单测](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/rust/src/trust.rs#L714-L750)。C/D 的 [windows_fixture](https://github.com/wanguo99/codex-rc/blob/cae2643a52434faa51f41bb3566dc2fc7e86dab3/scripts/test_rust_windows_fixture.py#L389-L434)各 24 个 HTTP 样本，模拟的是目标端。 | 先明确 Windows 宿主是否接受当前用户的显式授权例外。再在该宿主的独立合成环境核对登记与恢复、本人身份、目标归属及别名判定，不将远端设备用例计作宿主通过。 |

## 离线复核

从具备上述 Git 对象的联调仓库根目录，先按[本批命令](units/README.md)复算台账与 Python 表。以下只读检查要求编号、行号、状态、所属队列和固定来源相符，并列出所引用的服务结果。列值为执行方式、退出码和 HTTP 样本数，缺少样本字段时保留 `None`。使用[原始回执](../../acceptance/010/service-methods.md)定位具体断言。这里未启动服务和浏览器。

```bash
python3 -EsB -W error - <<'PY'
import csv, json, re, sys
sys.path.insert(0, "integration")
from candidate_methods import BE, BOOK, COMPARISON, PINS, reviewed
from coverage_index import jsonlines, latest
matrix = reviewed()
source = jsonlines(PINS[BE], "docs/progress/backend.jsonl")
report = (COMPARISON / "legacy.md").read_text()
rows = re.findall(r"^\| \[(F\d\d-\d{3})\].*?（(\d+)）", report, re.M)
with (COMPARISON.parent / "001/features.tsv").open() as file:
    original = {r["F"]: r for r in csv.DictReader(file, delimiter="\t")}
expected = []
for n, row in enumerate(source, 1):
    current = latest(row)
    if current["status"] in ("不适用", "部分实现"):
        old = original[row["id"]]
        assert (old["Rust记录"], old["来源提交"]) == (current["status"], current["commit"])
        assert old["Rust任务"] == ("队列" if current["status"] == "部分实现" else "其他")
        expected.append((row["id"], str(n)))
assert len(rows) == 23 and sorted(rows) == sorted(expected)
assert [f for f, _ in rows if original[f]["生效W"] != "—"] == ["F02-016"]
for g in "CD":
    s = json.loads((BOOK / f"service-{g}.json").read_text())
    assert (s["batch"], s["group"], s["inventory"]) == (matrix["batch"], g, PINS["main"])
    assert all(s[k] == matrix["groups"][g][k] for k in ("binarySha256", "run"))
    for name in ("login", "admin_cli", "target_requests", "deployment", "installed",
                 "service_exit", "managed_updates", "media49", "package_info",
                 "platform_package", "windows_fixture"):
        print(g, name, [(a["mode"], a["exit"], a.get("samples")) for a in s["attempts"][name]])
PY
```
