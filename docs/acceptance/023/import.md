# 023 D · 导入证明、待检查记录与连接限额

2027-01-01 · [固定输入](../../../integration/batches/023.json) · [部分矩阵](matrix.json) · [运行回执](import.json) · [022 首测](../022/import.md) · [022 独立对照](../022/import-margin.md)

**D 首轮十个原输入全部通过。** 五个独立对照四项通过，旧同窗第五次上线预期仍超时，保留退出 1。INT-091 的待检查行、INT-094 的扩展策略缺证提示码与 INT-095 的测试时窗已取得本次服务级复验结果。不能直接据此关闭 INT-016 或认定完整产品已可收录。

## 来源及适用范围

本批仅装配 B、D，矩阵标记 `partial`。本专项只验 D 的 Rust 服务。后端 `3a2f3794` 含产品提交 `483adaf9`，静态资源取自 `f37e0895`，Python 参考服务和公共契约取自 `100b6b2e`，框架为 `b61cdb9e`。每轮单独启动冻结程序与回环 HTTPS、SSH、模拟原生协议及 SQLite 状态，使用私有网络命名空间、合成 Web 所有者和独立设备。未接触真实主机或会话。

[驱动](../../../integration/import_023.py)按原 [Rust 导入脚本](https://github.com/wanguo99/codex-rc/blob/3a2f3794280eee2d3d4c6b61a3a6de79b136ee73/scripts/test_rust_import_recovery.py)逐个选择 `--case`。10 项首测直接使用原文件，包括 022 的九项和新增 `missing_revision`。新版本已更新 `scripts/rust_matrix.py`，直接以主线 H079 校验并检查 114 个 HTTP 编号，未使用此前的文案兼容逻辑。套件按调用独立生成回执，以免早停掩盖后续输入。HTTP 样本是接口、实现侧和状态的去重组合，认证和隧道次数由原夹具计数。

## 023 原脚本

构建号 `20261231T234007Z-fb3f097fd18a4defbf8de988d2237bd4`，程序摘要前缀 `243b0598ca63`，静态资源摘要前缀 `17d7153e5005`。每项尝试号均可在[运行回执](import.json)查到独立原件摘要。下表仅报告这一批原输入可证的行为。

| 输入 | 尝试 | 结果 | 证据范围 |
| --- | --- | --- | --- |
| `stale_operation` | 2e398670 | 通过 | 操作号失配，核验前保持离线、有专用提示码。原保存密码人工验证一次，重启恢复。 |
| `missing_operation` | 647cc2ae | 通过 | 操作号为空，原证明必须经本人核验才可恢复。 |
| `pending_check` | c83ebc66 | 通过 | 其他证明完整且有待检查行，登录和 E00 后仍须本人确认。H075 后清除，重启不再出现。 |
| `changed_account` | 72a208f8 | 通过 | 缺操作证明且合成原生账号发生变化。人工重连可用，原扩展授权未转移，重启仍要求本人验证。 |
| `cleared_check` | 90b31a82 | 通过 | 检查点已清且证明完整。登录恢复，E00 未重复拨号，目录可用。 |
| `temporary_check` | fc5b40b9 | 通过 | 临时密码未消除旧检查点，明确验证保存密码后恢复，核对重启、登录、再次 E00 和最终行数为 0。 |
| `missing_revision` | 476e48a9 | 通过 | 只移除扩展授权中的密码修订证明。人工 H075 未转移扩展授权，重启后离线且仍有核验码。 |
| `legacy_stop` | 79fab98b | 通过 | 保留主动断开，无误导提示，无自动认证。 |
| `revoked` | 2f919b21 | 通过 | 撤权后 Rust H079 为 404，目标不再可见，回退后 Python H079 仍为 404。 |
| `disabled` | eb981312 | 通过 | 禁用状态保留，无自动认证、无缺证误报。 |

## 输入区分

- 先在 Python 参考服务实际核准合成目标与保存密码，停服后在临时副本中按用例操作。待检查表以工作区、所有者及目标为键。`pending_check` 特意让待检查行与原本完整的扩展证明共存，同版本登记本身不会生成该行。该组合用于检查冲突优先级，不能推算真实用户中的发生率。
- 023 的 `temporary_check` 将停止使用的合成源库中首次建档和相应密码的时间提前一小时，明确校验只影响各一行。导入后不改记录或系统时间。末尾要求共五条尝试，首次和第二次间隔超过 300 秒。它与 022 的同窗第五次输入分开计算。
- [独立对照](../../../integration/import_023_controls.py)中 `login` 先作 H027 匿名读取并等待 3.4 秒，登录核验后不建首次 E00，等待相同时长再读 H079。`stop` 先在 Python 端 H063 主动断开，另加待检查行，按原断开规则检查。`account` 额外断言合成原生账号实际变化和新的 `account/read`。这三轮以 023 的脚本为底本。
- `spare` 和 `exhausted` 两轮只复用 022 的测试输入，重新装配在 023 D 上。归档器逐字节比对旧探针摘要，仍使用 023 原校验器、程序及数据库副本。两轮中 Python 建档也在本次 300 秒窗口内。前者沿用同一设备，不另建登录。后者在 H075 之后重新登录再重启，按原失败输入等待第五次上线。保留原有上限、时限和真实退出码。

## 独立对照

| 对照 | 尝试 | 结果与边界 |
| --- | --- | --- |
| `login` | 572af770 | 匿名读取和已登录无首次 E00 均未拨号。H079 离线、无代次、非主动断开，给出 `import_verification_required`。核验前记录为 1，H075 和重启后均为 0。 |
| `stop` | bf07feba | 导入后待检查记录为 1。明确断开仍生效，登录及 E00 后认证与隧道均 0，无缺证误报。 |
| `account` | 384b2d20 | 改变合成原生账号并确认实际读取，H075 上线。未继承原扩展授权，重启及 E00 后仍离线、有核验码，认证与隧道仍各 1。 |
| `spare` | b9fb9d86 | 沿用 022 输入 `250fe09c`。窗口内已验证 3 次，H075 和重启 GET 后的待检查行均为 0。第 4 次由 E00 恢复，代次及操作号变化，目录可用，再次 E00 未重复认证。原清除断言通过。 |
| `exhausted` | a66ecdbb | 沿用 022 输入 `ccc99a60`。末次 E00 前后待检查记录都为 0。原 5 秒等待仍超时，保留日志摘要、非零退出和空 HTTP 样本。 |

`exhausted` 的只读查询确认 300 秒内普通尝试 4 次且已验证 4 次，包括导入前 Python 建档。导入后模拟端认证与隧道各 3 次。H079 进入失败态，错误码 `codex_verification`，无连接代次。对照 `spare` 与新脚本 `temporary_check`，旧输入将第 5 次普通连接也预期为成功，和上限冲突。没有捕获 HTTP 429，未把这一轮视为通过。保持原负例可区分同窗耗尽和未清检查点。

`events` 为脱敏有序记录。`status` 依次为离线、在线、有核验码、空错误码、有代次、主动断开及认证和隧道次数。`checkpoint` 是预期行数及实测值。`initial`、`restart` 是有核验码及两项计数，`changed` 为确认新账号读取、两项计数及扩展操作证明为空。`manual`、`before`、`after`、`window` 是普通尝试数、已验证数、待检查行数和两项计数。`timeout` 为失败态、离线态、通用核验错误、空错误码和有代次。其余取值沿用 022 [诊断](../022/import.md)和[同设备对照](../022/import-margin.md)。

## 范围限制

首轮 15 份记录未纳入脚本另外 11 个入口 `retired`、`switched`、`legacy`、`explicit_legacy`、`enabled`、`key`、`identity`、`pin`、`stop`、`forgot`、`replaced`。这些原输入另行取证，带额外检查点的断开对照不抵扣原 `stop`。本专项不覆盖 023 的真实浏览器提示、外部 SSH、不同操作系统、全量数据库迁移或长稳验收。

## 复跑

在独立的 Python 3.13 环境使用 023 矩阵根 `M23`。按下列顺序分别保存退出码并在不同目录运行，不能用后一轮代替第一轮。[归档器](../../../integration/import_023_results.py)只创建新文件，保留负面输入非零退出。

```sh
P=$(mktemp -d "$PWD/.local/import023.XXXXXXXX")
export TMPDIR="$P"
python -EsB integration/import_023.py "$M23" "$P/stock"
python -EsB integration/import_023_controls.py "$M23" "$P/controls"
python -EsB integration/import_023_results.py "$M23" "$P" "$P/result.json"
python -EsB -m unittest discover -s integration -p 'test_import_023.py'
```

## 其余原输入

[独立回执](import-other.json)由[追加入口](../../../integration/import_023_other.py)按固定 Rust 源码中声明的完整列表减去前十项得到。11 项各用新目录和尝试号，逐一验源、核对首轮摘要和成功标记，均退出 0。合计 21/21 原输入通过。附加的五份诊断继续单列，旧同窗第五次仍退出 1。

- retired、switched、legacy、explicit_legacy 核对旧身份、失效证明、默认与显式策略，包含人工核验及回退预览。
- enabled、key 分别以完整密码证明和专用密钥恢复。identity、pin 在账号或主机身份改变后拒绝，E00 不重复连接。
- stop、forgot、replaced 在主动断开、忘记或替换后恢复登录和再次订阅，均保持离线。

在私有环境执行 `python -EsB integration/import_023_other.py run "$M23" "$P/other"`，用 `python -EsB integration/import_023_other.py archive "$M23" "$P/other" "$P/other.json"` 生成独立结果。已归档输入可执行 `python -EsB integration/import_023_other.py check`，另有三项反例测试覆盖遗漏、乱序、复用诊断号、改换来源和缺少人工重连证据。
