# 022 · H091 与 H101 的四组成品复验

[来源与范围](README.md) · [成品回执](matrix.json) · [八份观测](decision-services.json) · [确认的行为](../../issues/019-decisions.md) · [页面观察](pending.md)

2027-01-01。每组在独立目录用实际单文件、临时数据库与合成 SSH 及原生端分别执行两个输入。按新规则单独判定，A、B 各两项差异，C、D 各两项符合。没有把夹具成功退出计为产品符合。

|输入|A、B 的 Python|C、D 的 Rust|
|---|---|---|
|H091 确实不存在|404|404|
|H091 原生返回错误会话|404，未区分暂不可核实|503，TARGET_READ_UNAVAILABLE|
|H092 使用旧键作答，随后恢复|HTTP 200，业务拒绝，原生调用 0 次，随后重读成功|同左|
|H101 第一块后设备失权|503，未区分授权故障|403|
|H101 SFTP 磁盘满|503|503|
|H101 短写|未注入|503|

失权时四组都只观察到偏移零的写入，最终目录不变，没有启动任务。INT-069 与 INT-070 仍交主线处理错误分类。页面撤下、停队和手动重选另需用修正后的服务串联验证。

在仓库根用私有虚拟环境，先执行 `mkdir -p .local`、`OUT=$(mktemp -d "$PWD/.local/decisions.XXXXXXXX")` 和 `export TMPDIR="$OUT"`。用本批 Python 环境对 A、B、C、D 各执行一次 `python -EsB integration/decision_022.py --group "$G" --matrix "$M" --root "$OUT"`，M 是本批矩阵，OUT 是本轮新建的私有根目录。A、B 应保留非零退出并继续独立运行其他组。首次归档用 `--export --root "$OUT"`，不可覆盖。复核用 `python -EsB integration/decision_022.py --verify`，重建夹具、校验四个独立运行号与来源身份。两次均得到 4 项差异、4 项符合，退出 1。
