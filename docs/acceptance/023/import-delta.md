# 023 D · INT-095 同窗第四次与第五次连接

2027-01-01 · [增量回执](import-delta.json) · [首轮输入及旧超时](import.md) · [首轮原件摘要](import.json) · [部分矩阵](matrix.json)

**三项增量测试通过。** 同一目标在 300 秒内已完成四次普通认证，重启后 E00 请求恢复时，服务进入失败态，未新增第五次认证。保留一次额度时，E00 成功恢复且重复订阅没有再次拨号。旧输入要求第五次上线，原有 5 秒超时和非零退出继续保留。

## 产品与测试来源

沿用 023 D 成品 `20261231T234007Z-fb3f097fd18a4defbf8de988d2237bd4`。程序摘要前缀 `243b0598ca63`，Web 摘要前缀 `17d7153e5005`。产品后端仍为 `3a2f3794280eee2d3d4c6b61a3a6de79b136ee73`，其余来源见[原冻结输入](../../../integration/batches/023.json)。

增量测试提交 `2da325d38ffebfdb13003df4c1f85576db4ff28a` 的直接父提交是该后端版本。差异限于七个测试文件。仅将其中的 [test_rust_import_recovery.py](https://github.com/wanguo99/codex-rc/blob/2da325d38ffebfdb13003df4c1f85576db4ff28a/scripts/test_rust_import_recovery.py) 原样放入私有测试副本。运行及归档时均核对另六个文件、等待辅助代码、Rust 校验器和公共契约仍取自 023。每轮在独立网络命名空间和临时目录中使用合成账号、SSH 及原生协议。回执中 `diagnostic` 表示单独引入测试文件，`testCommit` 和 `pins` 分开记录。这三轮不并入原脚本的 21 项统计。

## 断言和可证范围

下表数值来自对应原脚本通过的断言。接口采样按实现侧、接口和状态去重，不能用样本数推算拨号次数。

| 新输入 | 新尝试 | 023 旧尝试 | 直接核对的结果 |
| --- | --- | --- | --- |
| `temporary_limit` | 3ef7ad11 | a66ecdbb，退出 1 | H075 后窗口内已验证 3 次。重启、新设备 H020 后为 4 次。再重启后的 E00 前后仍为 4 次，失败态无连接代次，检查点已清。 |
| `temporary_margin` | cf7f280d | b9fb9d86，退出 0 | 复用设备，重启只读后仍有一个名额。E00 恢复后操作号和代次更新，目录可用。再次 E00 复用同一操作和代次，最终 4 次。 |
| `temporary_check` | fe99d28b | fc5b40b9，退出 0 | 采用一小时前的合成建档时间，临时密码认证后仍需核验。新增断言确认保存密码 H075 成功后检查点立即清除。重启、登录及再次恢复后仍为 0，首条和第二条尝试相隔超过 300 秒。 |

前两项按原脚本第 256–267 行查询同一目标最近 300 秒的普通尝试，排除手动断开及 `recovery-*`。尝试数和已验证数都等于预期，模拟端的 SSH 认证及隧道计数各少 1，因为数据库计入导入前 Python 建档。两项均先验证临时密码未清除待检查行，随后用原保存密码明确验证。达到额度时，数据库四次尝试均已验证，导入后模拟端认证与隧道各三次。

第五次拒绝见原脚本第 335–350 行。末次 E00 后，`settled` 在原 5 秒时限内从 H079 读到 `failed`、`codex_verification` 且无连接代次。H079 本身返回 HTTP 200，H075 接受重连返回 202，没有捕获 HTTP 429。旧测试 `a66ecdbb` 等待的是 `online`，所以超时。新旧判据分别保存。此次未测试等满 300 秒后的恢复、独立自动重试配额或实际外部主机。

## 复跑

在已准备的 Python 3.13 虚拟环境指定 023 矩阵目录 `M23`。使用[驱动](../../../integration/import_delta_023.py)和[归档器](../../../integration/import_delta_023_results.py)。

```sh
P=$(mktemp -d "$PWD/.local/import-delta.XXXXXXXX")
export TMPDIR="$P"
python -EsB integration/import_delta_023.py "$M23" "$P/changes"
python -EsB integration/import_delta_023_results.py "$M23" "$P/changes" "$P/result.json"
python -EsB -m unittest discover -s integration -p 'test_import*023*.py'
```
