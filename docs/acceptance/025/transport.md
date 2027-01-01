# 025 C/D · INT-086 工程上传成功后中断响应

2027-01-01。[固定来源](../../../integration/batches/025.json) · [成品](matrix.json) · [六场逐项记录](transport.json) · [024 B 对照](../024/transport.md)

**两个 Rust 成品都复现了第二件上传重复到达。** Chromium 和 Firefox 均有两次页面 XHR、三次服务到达。WebKit 本次有两次页面 XHR、两次到达。六场都仅保存两件，第二件各落盘一次。页面停在已完成 1/3，提示同名冲突或上传连接异常，第二件实际已保存。INT-086 保持开放。

## 输入及判据

使用 [025 入口](../../../integration/transport_025.py)分别只读挂载 C 原版 Web、D 新版 Web 单文件，桌面 1280×800，每个组合各内核一次。独立网络和进程空间内使用回环 HTTPS、临时账号及合成 SSH/SFTP 目标。三核[浏览器脚本](../../../integration/transport_022_page.mjs)分别与 024 对应内核逐字节相同。沿用 [022 服务观察器](../../../integration/transport_022_probe.py)的读取和写入检查，改由 [BASE-12 夹具](https://github.com/wanguo99/codex-rc/blob/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts/test_rust_project_boundary.py)启动实际 Rust 程序，配置两处回环来源及相同的 131072 字节上限。

页面选择三件文件，每次向入口送达的 H101 只转交一次。入口逐件校验会话、代次、设备、文件名、内容和浏览器本次登录取得的目录版本，后者与夹具自己的版本不同。服务返回第二件真实 201 且页面出现其进度后，入口在下发响应头之前断开下行连接。入口没有主动补发，也未伪造 409。

|组与内核|入口 TLS 连接序号|实际 H101 回执|浏览器观察值|H086 均为 200 的次数|[原判据](../../../integration/transport_022_results.py)|
|---|---|---|---|---:|---|
|C Chromium 158.0.8127.18|2、2、4|201、201、409|201、409|4|repeat|
|C Firefox 159.0|2、2、6|201、201、409|201、409|4|repeat|
|C WebKit 27.2|8、9|201、201|201、无响应头|4|not-observed|
|D Chromium 158.0.8127.18|4、4、1|201、201、409|201、409|4|repeat|
|D Firefox 159.0|2、2、4|201、201、409|201、409|4|repeat|
|D WebKit 27.2|9、10|201、201|201、无响应头|3|not-observed|

## 文件与运行记录

六场 XHR 发送大小依次为 11、131072 字节。出现重复到达的四场均经另一条 TLS 连接再次收到相同第二件。各场登录成功，草稿保留，第三件未发。页面异常、入口拒绝、转发错误均为零。合成端均记录到两次排他打开、第一件写一块、第二件写六块和两次改名。每块偏移连续、写入返回数等于长度。改名时和最终文件节点、内容一致，旧文件未变，临时残片、操作表增量、原生启动和追加均为零。第二件 SHA-256 为 `97eb39e6f0fb754d60677c47fc58038027025b6351fdc5887e54aea232a5e07b`。

每场客户端和隔离探针均退出 0，夹具检查六种 HTTP 操作模型，退出后同一程序的 `--check` 验证临时配置、证书和私有库版本 25。两组执行和回读均退出 1，指示出现 `repeat`，未将重复到达计为通过。

|组|尝试号|运行记录 SHA-256|
|---|---|---|
|C|`b053c6d00e2b4d4a9fd1d8dbf1c77eda`|`27a7c9c8cce6498fa4e199be95bdae1ae172e407f8f6cb895c8af05482b3f1f5`|
|D|`7d350f27f6c248858f4573c75cb7f231`|`4cbd74b0fea2c9a22c196c35b92c8f3047852f2c74f31d446b3cd7b2917ed619`|

记录中包含逐次接收、回执、SFTP 偏移与长度、程序与脚本摘要。每组 `record` 按 Python `json.dumps(record, indent=2, sort_keys=True)` 编码且无末尾换行，对应表中摘要。两段 TLS 下只能定位到页面单次 XHR 与回环入口收件之间，不能据此推定直连必然重送、归因具体组件或确认实际用户操作。未覆盖真实设备、人工重选或设备失权。

## 复核

[离线测试](../../../integration/test_transport_025.py)通过 4 项，覆盖两类结果、错误服务与浏览器、同一连接伪重试、额外 XHR、错误回执、分块异常及操作增量等。以下 `M` 是本批矩阵，`PY` 为配套解释器，`ORIGINAL` 和 `NEW` 是与各自锁文件一致且已安装依赖的 Web 目录。按次保留退出码，`--read` 仅重读。驱动完成时 0 表示未观察到重送，1 表示出现重送，2 表示有场次缺少可判定的完整证据。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/transport025.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/test_transport_025.py
"$PY" -EsB integration/transport_025.py "$M" "$T/C" C --modules "$ORIGINAL"
echo "C run=$?"
"$PY" -EsB integration/transport_025.py "$M" "$T/D" D --modules "$NEW"
echo "D run=$?"
for group in C D; do
  "$PY" -EsB integration/transport_025.py "$M" "$T/$group" "$group" --read
  echo "$group read=$?"
done
```
