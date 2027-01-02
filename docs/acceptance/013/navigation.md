# 012、013 · 首条消息、导航取消与只读恢复

[012 构建](../012/README.md) · [013 构建](README.md) · [INT-060](../../issues/INT-060.md)

所有浏览器均在私有环境使用自己的合成目标。每种模式分别跑 Chromium、Firefox、WebKit 的桌面和模拟触摸，两种视口各 3 场。B 使用 Python，D 使用本批 Rust 程序。发送、原始失败、读取、诊断和复验独立保留。

| 批次 | Node 传输和恢复用例 | 工作计划手势 | B 首轮 | D 首轮 | 失败原样重放通过 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [012](../012/navigation.json) | 41/41 | 6/6 | 19/24 | 12/12 | 1/5 |
| [013](navigation.json) | 50/50 | 6/6 | 26/36 | 12/12 | 0/10 |

手势覆盖启用及禁用终端的两种配置。Chromium 用浏览器模拟触点，Firefox、WebKit 用 DOM 触摸事件，未用实体手机。D 只跑确认后立即刷新和回显后刷新，Python 专用的响应闸门不能据此推至 D。012 B 在 WebKit 触摸立即刷新时收到历史后有一次脚本错误，原样重放通过。013 该输入通过。

## 原驱动

- 默认立即刷新、等待回显后刷新、保持额度请求再刷新、首次取消导航再刷新。保持请求时默认 120 毫秒。013 新增先给 200 响应头，分别正常刷新、取消后刷新。
- 取消场景要求导航以后**新发起**的 H086、H067、H045 和 H064 都返回成功。012 与 013 的延迟额度场景里 Chromium、Firefox 双视口均超时，WebKit 通过。013 仅保持正文时，Firefox 双视口在第 423 行未观察到预期的响应头，尚未执行导航。取消且保持正文时 Firefox 也止于此处，Chromium 收到完整正文后没有新的 H064。
- 按固定前端自检中的精确输入，完整响应延迟取消 4,000 毫秒，正文延迟取消 950 毫秒。[012](../012/navigation-delays.json) 2/6、[013](navigation-delays.json) 4/12，失败各重放一次仍为 4 和 8 场。没有延长页面原断言时限。
- [012 计数](../012/navigation-trace.json)与 [013 计数](navigation-trace.json)在私有脚本副本中只加请求观察。4,000 毫秒情形里 Chromium 收到导航前发起的 H064 响应。Firefox 没有记录新额度请求，WebKit 收到新的 H064。其他三项在进入导航的这组输入中都有成功的新响应。正常收到旧响应与中断后需要恢复是两种情形。

## 主动截断

最初的[六场诊断](navigation-pilot.json)假定中间件一次发完正文，因实际分块而提前中止，均未到达导航。六场全部保留并排除在业务分母之外。修正后的[截断脚本](../../../integration/navigation_stream.py)累计本次响应的全部分块，只对第一个合成额度响应少发最后一个字节，以未完结的响应关闭该连接。该受控服务错误属于试验条件。保留页面断言，隔离副本不修改产品代码。三内核均观察到 200 及正文中断。Firefox 两个视口首轮、复验均未重读，另外两核分别通过两个视口。再以[独立计数](../../../integration/navigation_reader.py)对照浏览器调用与服务收到的请求，两轮结果见 [INT-060](../../issues/INT-060.md)。不保留响应内容、登录资料和会话号。

## 重放

按[联调环境](../../../integration/README.md)预备正确的 012、013 矩阵和隔离 Python。以下以 013 为例，`M` 为对应批次矩阵，`P` 为隔离解释器，`R` 为私有空目录。出现业务失败时驱动会返回非零，逐项核查原始回执后继续。输出目录须相互独立。

```bash
"$P" -EsB integration/navigation_013.py http "$M" "$R/http"
"$P" -EsB integration/navigation_013.py blank "$M" "$R/first-B" B
"$P" -EsB integration/navigation_013.py blank "$M" "$R/first-D" D
"$P" -EsB integration/navigation_013.py blank "$M" "$R/retest-cancel" B --cases cancel body-cancel --engines chromium firefox
"$P" -EsB integration/navigation_013.py blank "$M" "$R/retest-body" B --cases body --engines firefox
python3 -EsB integration/navigation_review.py 013 "$M" "$R/http" "$R/report.json" --initial "$R/first-B" "$R/first-D" --retry "$R/retest-cancel" "$R/retest-body"
"$P" -EsB integration/navigation_delays.py run 013 "$M" "$R/delays" B
"$P" -EsB integration/navigation_trace.py run 013 "$M" "$R/trace" B
"$P" -EsB integration/navigation_stream.py run "$M" "$R/stream" B
"$P" -EsB integration/navigation_reader.py run "$M" "$R/reader" B
python3 -EsB -m unittest discover -s integration -p test_navigation_controls.py
```

012 对应的 HTTP、首条消息入口分别为 `navigation_recovery.py`、`blank_012.py`，无需模式参数。两个批次只复跑各自首轮失败的输入。附加工具用 `publish` 代替 `run` 并将末尾组别换为输出文件，除单独观察用的 trace 外，按 `--repeat` 传入与失败集合完全一致的复测目录。
