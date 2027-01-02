# 018 · 分步收录候选

本批已锁定，业务验证及工程门禁分别记录。四组启动成功只证明构建、装配和隔离启动。[新版 Web](frontend-assessment.md)与 [Rust](rust-assessment.md)分别评估，均建议暂缓收录。

[来源提交](../../../integration/batches/018.json) · [树、契约、工具、夹具和锁文件](versions.json) · [冻结摘要](freeze.json) · [运行号、镜像和成品](matrix.json)

批号 `6a8307a74bd44900a0c20c5c0cc4cd73`。主线 69cb0b49 提供原版 Web、Python 与统一定义，新版 Web 964504b3，Rust 974c4124，装配工具 060e72cb。此后新增的诊断脚本单列，不能替换产品或沿用旧批通过数。A/B 使用相同的 Python 源树。A/C、B/D 各自页面摘要相同。C/D 分别嵌入对应资源。

|组|Web 文件|Web 摘要前缀|程序字节|程序摘要前缀|
|---|---:|---|---:|---|
|A|221|a8befdeb63be|48,885,208|c2cd1d6f3df9|
|B|286|1cefe8f696fd|48,950,696|caa36ae3e42c|
|C|221|a8befdeb63be|31,033,720|5f8873715577|
|D|286|1cefe8f696fd|31,024,248|45e3be39e18e|

Linux x86_64，Devtool 0.35.14 经校验，离线下载副本按组隔离。宿主诊断使用 Python 3.13.5、Node.js 22.23.5、npm 10.9.9。实际浏览器为 Chromium 158.0.8127.18、Firefox 159.0、WebKit 27.2。触摸为模拟。构建镜像见每组 image。前端脚本使用匹配页面，A/B 双端夹具中的 Python 源码服务和单文件服务分别计证。

按[增量联调说明](../../../integration/INCREMENTAL.md)装配。四次 Devtool test-integration 都成功，均未命中成品缓存。用 `python -EsB integration/batch.py verify integration/batches/018.json "$matrix"` 校验四份回执，再用 `python -EsB integration/evidence.py integration/batches/018.json "$matrix" A B C D` 验证页面与程序，B、D 误装 A 的反例均被拒。已有第三组运行号时，将完整矩阵当成 A/B 两组独立回执也被拒，本批用完整矩阵证明来源。独立评估按组分别判断。

## 证据索引

- [六项主线 P1](priority.md)、[原四项 P0](p0.md)、[逐号台账](../../issues/recheck.tsv)、[新增观察](../../issues/018-new.tsv)与[覆盖矩阵](../../comparison/018/README.md)分开计数。原始 017 关闭字段不变。
- [浏览器与质量](browser.md)、[追加输入](supplement.md)、[设备切换](restart.md)、[重连](reconnect.md)、[键盘焦点](focus.md)、[选择器单跑](picker.md)和[顺序复现](picker-trace.md)分别保留未执行与首败。
- [交互送达](delivery.md)、[控制恢复](reconcile.md)、[提示词](prompt.md)、[两目标草稿](goal.md)、[附件和工程目录](upload.md)、[撤权和重复发送](guards.md)列明页面模拟、源码服务或成品边界。
- [服务与协议](service.md)、[完整服务对照](service-expanded.md)、[迁移和整套回退](migration.md)、[短时负载](load.md)、[工程和审计](engineering.md)、[包检验](package.md)各自有独立回执。
- [019](../019/README.md)更换产品输入，包含 [INT-075 与 018 B 同输入的矮窗反例](../019/layout.md)。[020](../020/README.md)仅装配 B、D。后两批的成功不替换本批失败。
