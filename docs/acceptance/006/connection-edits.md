# 006 · 改名、忘记密码与有效设备接替

[差异第 3 组](../../comparison/006/backend.md)的正常操作对照首轮 **4/4 通过**。两台设备用同一普通用户登录。改名和忘记密码后，两条连接保留各自的原代次。建链设备退出后，另一台仍能读取两个目标的会话目录。手动断开保留密码的目标后，它保持离线。另一目标直到服务停机前仍然在线，重启后没有再使用已忘记的密码。

[固定输入](increment.json)为 C、D 两个 Rust 单文件及其 Web 资源。每组另用对应资源和主线 `315a1e8b` 的 Python 模块作对照。每行独立创建一个普通合成用户和两个归该用户所有的回环 SSH 目标，各目标运行合成 App Server。没有使用 A、B 安装包或操作浏览器。

| [回执](connection-edits.json) | 步骤 | H080 成功读取 | E00 收到 pong | H063 后无订阅静候 | 首连后额外拨号 / 认证 / 初始化 |
| --- | ---: | ---: | ---: | ---: | ---: |
| C · Python | 10 | 20 | 4 | 3402 ms | 0 / 0 / 0 |
| C · Rust | 10 | 20 | 4 | 3402 ms | 0 / 0 / 0 |
| D · Python | 10 | 20 | 4 | 3402 ms | 0 / 0 / 0 |
| D · Rust | 10 | 20 | 4 | 3401 ms | 0 / 0 / 0 |

## 逐步核对

1. [建立与读回](../../../integration/connection_edits_probe.py#L62-L109)。两台设备各自登录，设备一验证甲、乙两目标并选择记住密码。各阶段从仍有效的设备读 H045、H056、H079，检查名称、配置版本、密码元数据、归属、绑定、最后验证时间、操作号、手动断开标记和代次。在线时 H080 须返回相同代次及目录列表。合成目标另计 SSH 连接、认证及原生 `initialize`，避免把自动重连误记为保留原代次。
2. [H049 与 H077](../../../integration/connection_edits_probe.py#L161-L188)。设备一改甲的名称，只有甲的配置版本从 1 变 2。设备二按当前密码版本忘记乙的密码，甲仍保留原密码元数据，乙的配置版本保持 1。两次操作后各静候至少 2250 ms 再读，随后两台同时接入 E00。两目标始终沿用原代次。对应 [F05-051](../../product-inventory/features/F05.md#f05-051)、[W06-122](../../product-inventory/interactions/W06-02.md#w06-122)、[F06-016](../../product-inventory/features/F06.md#f06-016)、[W06-119](../../product-inventory/interactions/W06-02.md#w06-119) 的服务行为。
3. [H021 与 H063](../../../integration/connection_edits_probe.py#L189-L203)。关闭两条工作台订阅，设备一正常退出。静候至少 2250 ms 后，设备二仍能用原代次访问两目标。随后设备二只断开甲，甲通道关闭、操作号改变、代次清空。无订阅静候至少 3400 ms，再接入 E00 并静候至少 2250 ms。甲仍手动断开，乙在原代次可读。覆盖 [F07-014](../../product-inventory/features/F07.md#f07-014) 的有效设备接替及 [F07-019](../../product-inventory/features/F07.md#f07-019) 的断开意图。
4. [重启、E00 和 H020](../../../integration/connection_edits_probe.py#L204-L234)。在本行独立状态内重启，设备二的登录均仍有效，四行都走 `restart`，无 `requiredLogin`。先读，再单独订阅，最后由新设备登录，各静候至少 2250 ms。每次均见甲手动断开且密码仍在，乙未手动断开且无已存密码，两者都离线，均无新代次。对应 [W06-177](../../product-inventory/interactions/W06-02.md#w06-177)、[W06-178](../../product-inventory/interactions/W06-02.md#w06-178) 的服务筛选条件。每次工作台握手后给 pong 最多 6 秒。

各行均核对 12 种 HTTP 操作的参考模型。静候覆盖 Rust [所有者与绑定监督](https://github.com/wanguo99/codex-rc/blob/c8e2930646b3843bef6442ae21f1761d38f58888/rust/src/connections.rs#L1035-L1098)的 1 秒检查间隔，未计内部调度次数。十步属于同一条有序流程。没有测长稳、撤权、最后一台设备退出、改密、异常版本、显式重连、审计或浏览器表现。全为各自新建目标，不能据此消除 [INT-016 的导入后恢复差异](restore-triggers.md)。

## 重放

按[隔离说明](../../../integration/README.md)使用普通用户、Linux、Bubblewrap 和私有 Python 3.13 虚拟环境。`matrix` 是已验证的 006 目录，`space` 为仓库和矩阵以外的私有目录，输出子目录必须全新。

```bash
umask 077
python -EsB integration/connection_edits_lab.py "$matrix" "$space/connection-edits-006"
python -EsB -m unittest discover -s integration -p test_connection_edits.py
```

[入口](../../../integration/connection_edits_lab.py)核对固定来源、夹具和产物摘要。每行单独隔离网络、进程和可写状态，时限 150 秒。首轮退出码 0。若有失败则停在该行并保留原始输出于私有目录，换新目录复查。[自检](../../../integration/test_connection_edits.py)从去敏记录复算每行摘要，核对顺序、等待下限、目录次数和重新登录分支。
