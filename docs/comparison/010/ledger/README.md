# 010 · 从 001 和 007 核对功能台账

2026-12-30。按 [010 固定提交](../../../../integration/batches/010.json)独立重建全文，与 [001 主线定义](../../001/README.md)核对。1,442 个 F、7,152 个生效 W、6 个替换号及其终点、主责和前置关系均相同。140 个操作（含 114 个 HTTP 接口）及 66 条消息与控制行为的两张表摘要也相同。运行结果逐批核对。

| 对照 | 功能 F | 交互 W |
| --- | --- | --- |
| 001 至 007 | 58 项更新来源或证据，状态不变 | 88 项更新，其中 19 项从已验证通过改为部分验证 |
| 007 至 010 | 无变化 | 22 项更新，其中 W12-019 和 W23-369 从已验证通过改为部分验证 |
| 001 至 010 | 58 项更新来源或证据，状态不变 | 108 项更新，87 项仍为部分验证，21 项从已验证通过改为部分验证 |

[累计变更](changes.tsv)以编号对齐，前五列保留 001 原记录，后三列取 010 最后一次记录。逐行合并[首段](../../007/ledger/changes.tsv)和[次段](../upload-delta-changes.tsv)，核对中间记录的提交、状态和证据。W09-097、W18-660 在两段都被更新，各计一次。008 与 009 的前端进度原件同 007。上游另有 10 条原版独立对照和两次中间追加，见[前端交接](../upload-delta.md)。

[21 项降级原因](remaining.tsv)逐项核对上游直接观察及所列限制。[010 计数](counts.json)包含 4,148 项前端已验证通过、3,004 项部分验证。Rust 开发队列 937 项已实现、5 项部分实现。无直接生效 W 的 500 项按主线入口分为 7 项前端、159 项前端与服务、334 项服务或运维。后端标为“不适用”的 18 项需另按证据逐一核对。独立验收以本批实测为准。

从具有所列 Git 对象的联调仓库根目录离线重算，`TMPDIR` 可指定私有临时根。

```bash
umask 077
space=$(mktemp -d)
python3 -EsB -W error integration/ledger_delta.py integration/batches/010.json "$space/ledger"
for file in counts.json changes.tsv remaining.tsv; do
    cmp "$space/ledger/$file" "docs/comparison/010/ledger/$file" || exit 1
done
python3 -EsB -W error integration/candidate_units.py
```
