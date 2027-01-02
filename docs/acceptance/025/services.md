# 025 · C、D 单文件服务复验

2027-01-01。[四来源](../../../integration/batches/025.json) · [本批成品](matrix.json) · [运行及重读入口](../../../integration/service_pair_next.py) · [原始判据](https://github.com/wanguo99/codex-rc/tree/f3d9e0a78954985fc8a460bee39cf844a6bfed08/scripts)

**C、D 首轮均为 24/24，分别独立重读通过。** 两组均无失败、重跑或夹具修订。[逐套回执摘要](services.json)保留顺序、耗时、退出码、采样数、日志及捕获摘要。入口的 [9 项单测](../../../integration/test_service_pair_next.py)也全部通过，含来源、脚本、矩阵或临时副本不符时的拒绝检查。

|组|本批成品运行号|私有 `pair-source.json` 的 SHA-256|
|---|---|---|
|C|`20270101T045505Z-7947e693c43f4a40a94deaae515d1cdc`|`0dbe7a5ce56c461d92c2ca143ad4ac0076038d41231159375c13b6212dc71c61`|
|D|`20270101T050006Z-f0cbc0db98d74d97bdc8a2b937ad0f70`|`760826b972407bfc02a3f9a93508585b80b30efbbb46485a708b05daa8b39d91`|

每组有 15 套产生 HTTP 采样，另 9 套只计脚本结果。按套内去重的接口编号、实现、类别与状态码组合计算，每组合计 439 条，两组对应套件的记录相同。114 个 HTTP 编号中，各组观察到 Python 参考 47 个、Rust 49 个有 2xx，交集 46 个。混合场景另有 6 个，计数有交叉。2xx 仅说明传输状态，还要看业务断言。未执行全部接口、完整发行、长稳或生产验收。

## 取证范围

C 使用原版 Web，D 使用新版 Web。两组分别运行本批 Rust 单文件，保留各自的运行号、构建回执和前端资源摘要。对照脚本中启动的 Python 参考进程使用 `2ab97024` 的源码和测试，用于核对行为。它们不能替代 024 的 A、B 成品。两组并行，每组按顺序单工运行。每套均在独立网络命名空间内使用临时目录，涉及 SSH 和原生协议时仅使用合成目标。

入口核对外部给定的清单摘要、已公布矩阵与两组成品，再核对后端脚本树、HTTP 清单、暂存脚本及参考源码。后端交接 `f3d9e0a7` 的 `scripts` 树与 `6d3eff3d` 相同。子进程只为 `first_identity`、`import_recovery`、`quota_scope` 补登记命令行选项。每套成功后保存原始捕获，按后端 `rust_matrix.read_capture` 核查。独立重读重新计算来源、顺序、退出码、日志和捕获摘要，再与私有汇总、来源回执逐项对照。

## 升级恢复与权限

以下结果仅适用于合成输入。两组 12 套核心检查均以原始断言退出 0。

- `startup` 覆盖启动配置、TLS、可信代理、WSS、连接上限及请求未结束时的正常停止。`python_import` 从 Python 数据库版本 21、22、23、24、25 分别导入新副本，核对私有回退备份、Python 恢复可用性、隔离解除和 HTTPS。原脚本把这组跨实现 HTTP 观测标为 `mixed`，不计入任一方独立通过数。
- `prepare_upgrade`、`upgrade_cli`、`stage_restore`、`restore_reconciliation`、`upgrade_rehearsal` 覆盖停写准备、参数拒绝、恢复对账和离线演练。演练包含模拟路由和故障注入。`vault_restart` 还检查凭据轮换、三版备份、恢复后原 Web 会话清退和重新启动。这些场次未做前序正式发行包升级或生产切换。
- INT-036 的 `models` 同时核对 H065 和 H097。覆盖空标识、纯空白和控制字符、隐藏模型、空展示名回退、循环游标、前 500 项仅 0 或 499 项可见时的尾页，另核对撤权后不重放模型修改。
- `revocation` 在隔离库模拟安全审计写入失败，核对用户、授权目标和 SSH 授权的事务回滚及撤销后访问。`p0_routes` 覆盖 H031、H054 和 H070，包含 INT-042 的损坏批次。篡改合成清单指纹后返回 404 `HTTP_404` 且不含成员，恢复原指纹后清单与原值相同，未增加归档或原生回复。
- INT-016 的 `import_recovery` 在 C、D 各完成 25 种情形，分别耗时 377.8、379.3 秒。旧连接缺少证明时保持离线，要求所有者核验。同一所有者的另一目标独立核验。有效密码和密钥分别检查恢复，主机或账号变化时不能取得新连接代次。覆盖待核验标志、手动断开、撤权、关闭、遗忘或替换凭据及 Python 回退。限流到期场将临时库中原登记时间前移 240 秒，先核 H075 第五次普通验证返回 429 且不移动窗口，再按原提示真实等待至可验证。没有自动恢复历史会话或启动新轮次。
- `package_info` 核对单文件自述、前端资源和构建回执。`legacy_auth` 覆盖旧版登录、索引和歧义授权，`restore_cleanup` 检查副本清退浏览器授权、保留历史操作、未决结果转为未知、源库和备份不变。
- `recovery_proofs` 覆盖恢复码、安全问题、组合证明和管理员重置。`recovery_start` 在 C、D 分别耗时 102.5、102.4 秒，原时限不变。重启后仅查看偏好不拨号，WSS 触发恢复，等待中的读取取得核实后的连接代次。并发上限场覆盖 32 个等待请求，普通等待的 409 必须在 1.42 至 2.6 秒之间返回，需立即拒绝的请求保留 1 秒时限。两套都分别启动 Python 参考和 Rust 成品。

## 目录和账号交接

- `catalog_pages` 在 C、D 分别耗时 140.8、138.4 秒。每组以 Python 参考和 Rust 单文件各运行 10 个场景。加载目录扫描在第 16 页结束，每页请求上限 100，未完成时保持部分结果标记，不读取无关正文。4096 字符的原生游标可无损续读，HTTP 游标超过 4200 字符返回 422。Chromium 在隔离服务上核对标题和路径搜索分别续页、耗尽后不重启标题查询以及会话详情。这里未覆盖 [INT-077 的移动端超时重试](../024/pages.md)。
- `order_revocation` 在两目标排序等待个人库时制造撤权和换号。分别返回 404、409，两种情况均只读取各目标目录一次，两侧均无偏好落库或版本通知。
- INT-037 的 `first_identity` 以 Rust 单文件分别执行延迟通知、扫描时通知、撤回候选及完整首次确认流程。临时身份不能写入，同一代次首次确认后加载服务端偏好，旧读取返回 409。将合成原生账号换成另一账号后旧代次失效。`account_transition` 还验证身份不明确时不恢复会话，以及重连发布时授权变化或账号变化均不能重放请求。
- 本页 24 套未包含完整 `fleet_diagnostics`。[单独的 H029 回执](receipts.json)在两份成品上分别调用当前脚本 `overlap(mode="api_key")` 通过，另有登录和匿名对照。[018 首败](../018/service-expanded.md)仍保留，旧输入与新版身份撤下判据分开。

## 待答、上传与额度

对照 [019 决定](../../issues/019-decisions.md)和 [023 决定](../../issues/023-decisions.md)，分开检查 HTTP 分类、业务状态及合成目标的实际调用。下列服务结果不能代替页面撤下、触摸重试、多文件手动重选或双浏览器迟到响应的验证。

- INT-069 的 `pending_revisions` 覆盖双设备待答修订。H091 对缺失会话返回 404，暂不可核实时返回 503 `TARGET_READ_UNAVAILABLE`。索引保留 1 个不确定提示，无可提交键，详情不泄露旧键、上下文版本或问题内容。H092 提交旧答案返回 HTTP 200、业务 `rejected`，原生回复增量为零。恢复可读但未扫描仍为 503，重新扫描后原键复现，解决后清空，未重放旧答案。
- INT-070 的 `project_boundary` 分别在首块 128 字节写入后注销设备或降低授权，H101 均返回 403 `HTTP_403`。只观察到一次偏移 0 的写入，目录文件集合未变。磁盘满和 Rust 短写分别为 503，远端目录权限不足为另一种 403，错误说明也纳入断言。4096 字节边界与多 1 字节分别返回 201、413。
- INT-100 的 `quota_scope` 在两组分别核对 Python 参考 3 种和 Rust 成品 7 种情形。管理员停用用户后，在途和后续 H064 都返回 401 `AUTH_REQUIRED`，无额度泄露，原生读取保持 1 次，未写入。单纯断流均为 503。只换连接代次时，Python 返回 503 `TARGET_READ_UNAVAILABLE`，Rust 返回 409 `STALE_SCOPE`，原判据允许两种分类，再读新代次才取第 2 次样本。另在 Rust 核对退出与过期均为 401、登录签发时间变化为 403、目标授权降级为 404。

## 重放

使用 Linux 普通用户、允许隔离网络的 bwrap、Python 3.13 联调虚拟环境、离线 npm 缓存和已备齐的 Chromium。以仓库根为当前目录，`M` 指向本批完成冻结和复核的矩阵，`PY` 指向虚拟环境解释器。每次使用新的私有目录。每组退出后即使出现失败也要保留初次结果，重读本身不启动服务。

```sh
umask 077
T=$(mktemp -d "$PWD/.local/services025.XXXXXXXX")
export TMPDIR="$T"
P=integration/batches/025.json
SHA=2a901bc049e7b0d2366b235ed8b774507759f01904e95e278e6385631f23723c
"$PY" -EsB -c "import sys, unittest; sys.path.insert(0, 'integration'); unittest.main(module='test_service_pair_next')"
set --
for suite in startup python_import prepare_upgrade upgrade_cli stage_restore \
    restore_reconciliation upgrade_rehearsal vault_restart models revocation \
    p0_routes import_recovery package_info legacy_auth restore_cleanup \
    recovery_proofs recovery_start catalog_pages order_revocation first_identity \
    account_transition pending_revisions project_boundary quota_scope; do
  set -- "$@" --suite "$suite"
done
for g in C D; do
  "$PY" -EsB integration/service_pair_next.py "$P" "$M" "$T/$g" \
    --pins-sha256 "$SHA" --pair "$g" "$@"
  "$PY" -EsB integration/service_pair_next.py "$P" "$M" "$T/$g" \
    --pins-sha256 "$SHA" --pair "$g" "$@" --read
done
```
