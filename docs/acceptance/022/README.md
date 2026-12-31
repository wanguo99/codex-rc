# 022 · 新版 Web 交接与 Rust 增量

2027-01-01 · [固定的四个提交](../../../integration/batches/022.json) · [树、工具链、契约与锁文件](versions.json) · [冻结摘要](freeze.json)

批号 2b450a0e0c374e45ac153ccc2fc7f278。保持 [021](../021/README.md) 的证据独立。依据[前端正式交接](https://github.com/wanguo99/codex-rc/blob/529256d7ae5b4dce1200e725f1a1b69c1feeed3e/docs/progress/frontend-017-delivery.md)和 [Rust 进度](https://github.com/wanguo99/codex-rc/blob/360fdc31871a7636568d6c8374f3cca6508ae89c/docs/progress/backend-019.md)，先验 A/B。C/D 仅作后端增量核验，后端尚未指定新一轮最终收录候选。

|输入|固定版本|适用边界|
|---|---|---|
|主线|100b6b2e|A、B 共用 Python 目录树 df91d62d66907667c62e1d54bff08ccabf46704a，A、C 使用原版页面。原产品提交 6eb027aa。|
|新版 Web|529256d7|相对 021 的 c40f7d9c 只有 12 份交接记录和表格变化，产品 5e171cf3、测试 c40f7d9c。B 与 D 分别核对。|
|Rust|360fdc31|合入主线后的阶段输入，核验 6c898d7e 对批次设备及确认状态的处理，以及 4bf656ee 新增的导入证明反例。新脚本不能代替产品修复。|
|联调|c796a9ab|封存时的装配工具。新增驱动另记摘要，产品从固定来源提取。|

原生 Devtool 0.35.14 在独立目录使用离线依赖，每个组合依次执行 test-integration，8 个编译线程，成品验证逐组执行。A、B 都通过单文件首次安装、登录改密、重启、HTTPS/WSS 与压缩资源检查。A 为 221 个资源，B 为 286 个。B 最初构建尚未结束时读取回执被拒，待构建退出后已重新核实两份运行号、程序摘要和 Web 资源，并确认误装 A 资源时 B 的清单校验失败。

本次不重启线上服务，不提交运行目录或原始凭据。依赖联网查询授权限于 018 的 A/B，022 没有沿用其审计结论。按用户要求暂缓长测。整包、外部审计与真实 SSH 平台缺口单独保留。

## A/B 独立对照

[H091 受控页面补验](pending.md)显示两版在 503 后仍有旧题，A 在 404 后仍有正文和输入。B 的 404 已清退，保留未满足的 503 要求。
