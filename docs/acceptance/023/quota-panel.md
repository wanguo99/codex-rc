# INT-100 · 两版 Web 接收相同登录失效响应

2027-01-01 · [决定](../../issues/023-decisions.md) · [022 A](../022/quota-disabled.md) · [023 B 页面回执](quota-panel.json) · [新版源码复验](quota-disabled.md)

**两个版本在收到当前身份的 H064 401 时均撤下额度，并只核验一次登录。** 后端[在途禁用](quota-service.md)仍分别返回 503 和 409，实际服务没有通过。这里将同样的响应注入页面，确认分类会怎样影响使用者。

两次使用同一份 [Chromium 操作脚本](../../../integration/quota_disabled_022_browser.mjs)和[断言](../../../integration/quota_disabled_022_results.py)。Chromium 158.0.8127.18。按独立矩阵核对成品摘要、工作台夹具、依赖锁和运行号。每个版本三个新页面，合成 HTTP 与事件流。先读到 75% 和 60%，切换目标，再以受控页面时钟推进 30 秒，在原代次打开详情，核实旧值可见后释放下一次 H064。

|受控输入|022 A 原版和 023 B 新版均有以下结果|
|---|---|
|401 AUTH_REQUIRED|先撤下额度按钮、打开的详情及旧值。在 H027 回来前未显示登录表单。|
|409 STALE_SCOPE|展示上次有效的额度，并显示暂时无法更新的说明。无过期事件，未查登录。|
|503 TARGET_READ_UNAVAILABLE|保留上次有效值并提示，与该 409 相同。未检验其他 503。|
|后两项随后再读得到 401|主动推进下一业务周期后收到 401，旧值和详情撤下。|
|六场的 H027 在途时均追加一次过期通知|真实过期事件一次，人工事件一次，H027 总计一次。明确返回未登录后显示登录表单，路径为 `/login`。命令写入和页面异常均为零。|

未将重复事件算作第二个真实 HTTP 响应。并行两份 401、匿名恢复与换号后的旧响应由新版源码单列验证。页面观察了额度详情、状态提示和最终登录入口，未统计每一帧的瞬时提示、屏幕阅读器播报或真机后台恢复。未在两个端到端候选中同时操作管理员和被禁用用户，不能据此销号。

## 复验

[023 驱动](../../../integration/quota_panel_023.py)使用私有虚拟环境、Linux bwrap 和离线缓存。原版命令见 [022 说明](../022/quota-disabled.md)。新目录输出与首轮分开。对首轮私有目录可加 `--read` 并省略 `--output` 逐字段核对首次回执。

```sh
umask 077
P=$(mktemp -d "$PWD/.local/panel-023.XXXXXXXX")
export TMPDIR="$P"
"$PY" -EsB integration/quota_panel_023.py "$M23" "$P/panel" --output "$P/summary.json"
"$PY" -EsB -m unittest discover -s integration -p 'test_quota_panel_023.py'
```
