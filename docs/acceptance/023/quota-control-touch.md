# IT429.06 · 019 A 触摸导航与控制请求

[原导航诊断](quota-navigation.md) · [补录](quota-control-touch.json) · [驱动](../../../integration/quota_control_touch.py) · [读取器](../../../integration/quota_control_touch_results.py)

Firefox 触摸模拟，沿用 019 A 原页面、Python 参考服务和合成 SSH。仍按原脚本截断额度正文、首次导航延迟950毫秒、四条新响应等待各10秒。原导航后续读取只能以浏览器实际观察到的同一个请求和响应为准。

原触摸输入 H096 的200在第10000毫秒。此后仅见96号 H086 于10014毫秒发起，既无 response 也无 failed 事件。第165行联合等待超时。其他三项均有新200。旧记录没有导航监听器开始时间，无法断言96号属于新导航，也无法认定服务器没有处理。

本次双设备先导15项通过。两次独立页面输入均非零。两次96号先于导航且浏览器报告 failed，导航后101、108号均有200。第一条满足新控制读取条件的回复分别在确认发送后484、483毫秒取得。服务侧能看到三次控制读取均发出200，但没有跨层唯一请求号，未按时间猜测对应关系。两次分别在831和794毫秒开始二次导航，早于首次204，触发 NS_BINDING_ABORTED，未完成第二份文档及原生核查。复验已执行，原缺失终态仍待同条件复现。

在私有虚拟环境使用下列独立命令。第一条新建输出，第二条核真实运行和原档，导出本轮失败形态，两个退出码都为1。运行目录的上级须位于仓库 .local 下且权限0700。

```sh
"$PY" -EsB integration/quota_control_touch.py "$R19/matrix" "$OUT/run"
"$PY" -EsB integration/quota_control_touch_results.py "$R19" "$OUT/run"
```
