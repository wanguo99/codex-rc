# 018 服务对照扩展

沿用[首批 26 项](service.md)同一批次、实际程序、前端资源和 Python 参考。结果按测试名和先后次序展开，见 [C](service-full-C.json)、[D](service-full-D.json)。按后端提交登记的 235 项加 first_identity、import_recovery，检查首轮 26 + 201 + 10 不重不漏。前一轮出错后重放的结果仅列在原条目之后。

|组|首轮成功|原输入重放后仍失败|需测试环境适配后才执行成功|
|---|---:|---|---|
|C|231/237|fleet_diagnostics|update_binding、update_flows、update_polling、platform_package、soak|
|D|228/237|fleet_diagnostics|同上|

- INT-037 两组原样重跑都在 overlap_api_key 失配。并发旧请求返回时身份作用域已变。不能用单个首次确认成功替代这个输入。
- D 另有 input_browser 的路由已处理、order_seen 五秒内未见标记已读、chat_controls 的 Python 参考端菜单未按预期撤下，原样重试均成功。前两项尚不能断定首次原因。
- 设备、后台和隔离容器沿用被测脚本的边界。前三个更新场景及平台包用私有浏览器目录补验。首次修订把短稳态的证明挂载带到平台包，共用启动器导致挂载重复。随后隔离工作目录，分别通过。短稳态原检查要求单源，诊断副本使两处校验都使用原矩阵凭据，并只读挂入原有证明。18 秒不能替代长稳。以上五项不能计为原工程流程无修改通过。
- 两组的 online_backup、backup_keys、stage_restore、prepare_upgrade、restore_cleanup、restore_race、restore_reconciliation、upgrade_rehearsal 均首轮成功。旧库导入及回退另见[迁移](migration.md)。

## 通信与触摸证据

每组首轮 Python 和 Rust 都观察到 114 个 HTTP 编号的成功实例。对比错误状态集合时 45 个编号的 4xx 集合不同，9 个编号的 5xx 集合不同。采样涉及的操作和输入不同，差集用于安排同输入复验。仅凭集合不能判断语义一致或缺陷数。17 个 WSS 脚本逐端核对共 58 个场景标记，保留摘要及退出值，未保存原始消息。

[INT-053 的五次 D 输入](gesture.jsonl)依次为原始、记录命中、稳定起点、记录命中、记录命中。第四次默认计划命中控件，收到一次开始、六次移动、一次结束，取消零次，右滑零次。新版 touchNavigation.ts 在控件起点跳过导航，符合拦截条件。稳定起点通过，不能把一次重放成功用于推翻首败，也不能据此推断真机行为。

## 重建

在[相同隔离环境](service.md)下，先准备完整首轮。下例以 C 组为例，每次换新私有目录，D 独立运行。重放必须保留首轮目录与失败记录。

```sh
"$PY" -EsB integration/service_018_extended.py "$M" "$D/more" --pair C --jobs 4
"$PY" -EsB integration/service_018_private.py "$M" "$D/private" --pair C
"$PY" -EsB integration/service_018_retry.py "$M" "$D/private" "$D/controls" --pair C
"$PY" -EsB integration/service_018_retry.py "$M" "$D/private" "$D/short" --pair C --suite soak
"$PY" -EsB integration/service_018_summary.py "$M" C "$D/summary.json" --initial "$D/C" "$D/more" "$D/private" --repeat "$D/controls" "$D/short"
```

汇总时按实际重放顺序追加所有目录，包含诊断失败。归档的摘要可用 test_service_018_summary.py 逐项重算采样与首轮计数。
