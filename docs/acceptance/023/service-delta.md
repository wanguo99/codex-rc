# 023 D 与主线 Python 的四项服务复验及 INT-099

2027-01-01。对照[固定矩阵](matrix.json)和[来源锁](../../../integration/batches/023.json)。[四套更新脚本](service-delta.json)首轮均通过。另行固定两端相同的输入后，[模型分页对照](service-delta-catalog.json)出现 4 项偏差。建议将 INT-099 交 Rust 后端处理，关联 [INT-036](../../issues/017-decisions.md)。不据此关闭其他问题。

## INT-099　无效模型占用了可见项分页额度

主线 `100b6b2e` 的 [H065 和 H097](../../product-inventory/contracts/web.jsonl) 规定过滤无效标识，已达 500 个**可见项**仍需续页或游标重复时拒绝。新交接的 `scripts/test_rust_models.py` 在满页场景给 Python 500 个有效项，给 Rust 500 个空白项。两端均在 5 次读取后返回 409。这个断言无法判断相同目录下是否会漏掉第六页。

[独立对照入口](../../../integration/service_delta_023_catalog.py)在新私有目录复用同一批脚本和服务。[探针](../../../integration/service_delta_023_catalog_probe.py)沿用其账号、SSH 目标和启动过程，单独注入合成目录和只读观测。每种输入和服务均重建环境，先查创建前 H065，再查归档会话 H097。逐次核对提供方分别为空和 `local`、每页上限 100、排除隐藏项以及游标序列。前五页各 100 行，未填满有效项的位置以纯空白标识补齐。第五页均有后续游标，第六页只含一个有效尾项。

| 前五页可见项 | Python H065、H097 各自结果 | Rust H065、H097 各自结果 | 契约判断 |
|---|---|---|---|
| 0 | 读取 6 次，200，仅尾项 | 读取 5 次，409，无尾项 | Rust 两项失败 |
| 499 | 读取 6 次，200，含尾项共 500 项 | 读取 5 次，409，无尾项 | Rust 两项失败 |
| 500 | 读取 5 次，409 | 读取 5 次，409 | 四项均符合 |

首次对照号 `729361beb5e043e6866e37dc87dae29a`。成功响应逐项核对标识、顺序、展示名回退和提供方，409 均确认 `HTTP_409` 和模型目录分页异常。结束时未见会话唤醒、读取正文、创建、设置更新或启动任务。进程 `exit=0` 表示 12 个观测已收齐并完成响应模型检查。依据清单逐条判定后 `mismatches=4`，结果工具返回 1。

主线 `backend/codex_rc/usage.py:68–98` 按筛选后的列表计数。Rust `3a2f3794:rust/src/catalog/models.rs:82–103` 先累计原始行数，再过滤，仍按原始计数拒绝续页。只要前 500 行混入一条空白标识，用户就可能无法取得本可展示的模型目录。建议保留异常页长、重复游标和有限读取保护，将可见项限制与原始读取保护分开，并将三个同输入用例加入后端回归。复验需同时证明尾项到达和达到 500 个可见项时不再读取。此处没有重测重复游标、真实提供方或浏览器表现。

## 四套交接脚本的首轮

Rust 交接 `2da325d38ffebfdb13003df4c1f85576db4ff28a` 以 023 后端 `3a2f3794280eee2d3d4c6b61a3a6de79b136ee73` 为唯一父提交，只改动 7 个脚本。[驱动](../../../integration/service_delta_023.py)在私有副本仅替换下表对应的 `scripts/test_rust_*.py`。新旧摘要分别保存在 `fixtures.staged`、`fixtures.previous`。未替换另外两份浏览器脚本和导入恢复脚本。Python 使用主线 `100b6b2e1348b8da89b2a4f709374295dc417a88` 源码，Rust 使用 023 D 单文件 `243b0598ca63…`，运行号 `20261231T234007Z-fb3f097fd18a4defbf8de988d2237bd4`。原矩阵、产品和历史回执均保持不变。

首轮号 `863f4b7abc7a43d0ba13fce34f8f439f`。单槽私有网络、合成账号、隔离数据库和 SSH 夹具。四套各一次，合计 90.1 秒。每行的服务分项数含 Python 与 Rust 两端。

| 套件 | 通过分项 | 秒 | 实测边界 |
|---|---:|---:|---|
| models | 2 | 17.1 | 混合隐藏和无效项、展示名回退、空白模型拒绝且未派发、同操作重试和撤权。旧版设置回执仅在 Rust 复核。满页输入见上文。 |
| order | 6 | 37.4 | 相反排序仅一个成功，身份无法确认时无局部写入，插入、更新和延迟提交失败均回滚，显式重试才推进两端修订。额外注入 SQLite 忽略更新仅在 Rust 验证 H074 和 H114 返回 503。 |
| order_revocation | 4 | 20.0 | 个人库锁定期间，两目标首次核验后撤权或换号。分别返回 404、409，账号读取增量为 [2, 1]、[2, 2]，目录读取均为 [1, 1]。两侧均无落库，首目标修订保持 0，第二目标退出事件视图，旧偏好不可读。 |
| p0_routes | 2 | 15.6 | H031 拒绝跨平台登记且未认证 SSH。H070 和 H054 拒绝外部账号。H054 合成跳过成员可读，缺失为 404，批次与成员同时错用原操作指纹时为 404 且顶层无 items。恢复后读值不变，无归档和待办答复。 |

换号时两端均拒绝并返回 `STALE_SCOPE`。上游按服务分别断言 Python 提示“原生账号已变化，请重新连接。”和 Rust 提示“账户作用域已变化。”，未证明提示一致。H054 仅覆盖列出的合成输入，其他损坏类型仍需独立证据。四套共 14 个服务分项，每侧按套件累计 71 条状态样本，跨套按接口和状态码去重后每侧 49 条，26 个 HTTP 编号两侧均有成功样本。样本不代表请求次数或完整覆盖。未运行 B 单文件和浏览器，不增加浏览器交互覆盖。

## 重放与留证

在仓库根使用已锁定的 Python 3.13 虚拟环境解释器 `PY`、含离线缓存的 023 矩阵目录 `M` 和可用的 bwrap。输出写入新建私有目录。[结果校验](../../../integration/service_delta_023_results.py)复核源码树、成品、日志顺序、服务分项和分侧 HTTP 状态，只导出去敏记录。[离线反例](../../../integration/test_service_delta_023.py)覆盖错源、混入其他服务、不完整首轮和缺失尾项。

```bash
umask 077
T=$(mktemp -d "$PWD/.local/svcdelta023.XXXXXXXX")
export TMPDIR="$T"
mkdir "$T/empty"
"$PY" -EsB integration/service_delta_023.py "$M" "$T/run"
"$PY" -EsB integration/service_delta_023_results.py suites "$M" "$T/run" "$T/service-delta.json"
"$PY" -EsB integration/service_delta_023_catalog.py "$M" "$T/run" "$T/catalog"
"$PY" -EsB integration/service_delta_023_results.py catalog "$M" "$T/catalog" "$T/service-delta-catalog.json"
```

保留最后一条命令的非零退出。对已有原件复核时在两条结果命令末尾各加 `--check`，按对应回执逐字段比对，不覆盖首次证据。新运行有独立尝试号和耗时，须另行存档。
