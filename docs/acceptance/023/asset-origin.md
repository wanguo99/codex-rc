# INT-072 · 018 登录前静态资源错误复查

2027-01-01 · [018 固定输入](../../../integration/batches/018.json) · [A/B 成品](../018/matrix.json) · [复查记录](asset-origin.json)

**仍待定位。** 018 A、B 的 64 次普通加载没有重现静态资源错误。另用 8 个独立页面检查分类器，连接重置和离线两种注入都能产生旧记录的 `asset/network`。仅凭旧类别无法确认资源、故障类型或责任分支。本文在 023 复查期间补录，全部输入仍属 018 诊断，不计入 023 覆盖。

## 保留原始失败

- [上传先导](../018/upload-console-B.jsonl)首行 B Chromium 桌面在 866 毫秒出现一次 `asset/network`，16,278 毫秒的 `api/status409` 单列。后续[资源补采](../018/upload-asset-B.jsonl)没有重现。
- [拒绝后恢复](../018/reconcile.md)首次触摸输入 809 毫秒只记录过控制台错误，同期 H027、H028 都返回 200，无法补填来源。其后[原始回执](../018/reconcile.json)第三次运行的触摸重试和另一轮抢先输入分别在 842、822 毫秒记录 `asset/network`，两行均保留 `verified=false`。第四次加采路径和错误码后没有重现。
- [原分类器](../../../integration/upload_018_console.py)首先依据控制台消息位置识别同源 `/assets/`。API、站点图标和页面另列。`network` 是按错误文本归并的类别，无法区分多个具体错误。三条已有分类记录缺少对应的请求序号、资源路径和浏览器原始错误码，不能反推首次未分类错误与它们同因。

## 真实成品页面

原版 A 和新版 B 均使用 018 矩阵的只读构建资源。分两次串行运行，分别由主线 Python 源码的原 HTTPS 夹具、矩阵单文件服务托管。两种入口均按固定前端的 `runtime_pair.verify_dist` 逐项校验未压缩资源和 br、gzip 字节。A 为 105、58、58 份，B 为 116、85、85 份。

|托管及尝试号|组|保留原夹具路由|导航前移除路由|每页静态请求 / 200 / 完成|自然出现的静态错误|
|---|---|---:|---:|---|---:|
|[源码](../../../integration/asset_origin.py) `227da817`|A|12|4|16 / 16 / 16|0|
|同次|B|12|4|14 / 14 / 14|0|
|[单文件](../../../integration/asset_origin_package.py) `39cd987f`|A|12|4|16 / 16 / 16|0|
|同次|B|12|4|14 / 14 / 14|0|

每行桌面 1360 × 840、触摸模拟 390 × 844 各半。固定 Chromium 158.0.8127.18。每次使用新浏览器上下文，禁用服务工作线程。原始路径沿用 `964504b3:scripts/frontend_acceptance/registry_fixture.mjs`，对照在导航前移除上下文路由，私网隔离保持不变。两种路径的登录名及密码框均可见，每页 H027 两次和 H028 一次均为 200。没有非 GET 请求、页面异常或工作台 WebSocket。没有提交登录或执行上传、拒绝重试等后续操作。

## 单独注入的分类对照

每个托管方式、组和视口另用一页。待登录表单可见后才依次请求 favicon 及三种带测试查询的 `/assets/boot.js`。静态脚本路径经本组成品校验。下表各行在八页得到相同分类，均不属于自然故障。

|动作|Chromium 的结果|旧控制台分类|
|---|---|---|
|显式读取 `/favicon.ico`|此处 CDP 记录 `ERR_ABORTED`、取消为真|未见 `asset/network`|
|路由中止脚本请求|Playwright 与 CDP 记录 `ERR_ABORTED`、取消为真|未见 `asset/network`|
|路由模拟连接重置|`ERR_CONNECTION_RESET`、取消为假|`asset/network`|
|路由模拟离线|`ERR_INTERNET_DISCONNECTED`、取消为假|`asset/network`|

[页面探针](../../../integration/asset_origin_pair.mjs)把同一页面内的 Chromium 网络请求号换成临时序号。对两个出现控制台错误的注入，[校验器](../../../integration/asset_origin_results.py)要求 CDP 加载失败与错误日志的请求序号相同，另核对路径摘要、Playwright 请求失败和旧分类。favicon 的行为限这次显式读取，不能推断所有浏览器自动加载图标的行为。错误注入也没有实际切换网络接口。

原尝试每次完整启动浏览器，此处各组复用一个浏览器进程、逐页新建上下文。增加 CDP 监听会影响调度。窗口仅到初始请求、登录控件就绪和协议事件处理完成，不能排除进程冷启动、后续导航、认证或真实链路相关故障。下次若在完整原输入复现，需同时取得该次静态资源路径摘要、请求与响应状态、取消标志、浏览器错误码和连接时序，再判定产品或夹具责任。

## 复验

需 018 已验源矩阵目录 `M`、联调虚拟环境 `PY`、对应的 Chromium 缓存、离线依赖及可建立独立回环私网的 bwrap。每次使用新的私有目录。

```bash
T=$(mktemp -d "$PWD/.local/asset-origin.XXXXXXXX")
export TMPDIR="$T"
"$PY" -EsB integration/asset_origin.py "$M" "$T/enclosed"
"$PY" -EsB integration/asset_origin_package.py "$M" "$T/package"
"$PY" -EsB integration/asset_origin_results.py "$M" "$T/enclosed" "$T/package" "$T/result.json"
```

在末行追加 `--check` 可重读同一次运行的回执。四组程序及两次诊断均退出 0。缺少初始响应、控制输入不符、错误序号错配或未经确认的资源路径时拒绝归档。原探针和复查记录分开保存。[单测](../../../integration/test_asset_origin.py)覆盖上述反例及登录前自然故障不能被后续控制掩盖。
