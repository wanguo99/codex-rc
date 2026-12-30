# 010 · 人工核对与在途切换

[同批程序](matrix.json) · [切换驱动](../../../integration/candidate_transitions.py) · [传输诊断](../../../integration/candidate_transport.py)

每次从新建的合成状态开始，在三个浏览器内核、两种视口上分别执行。A、B 使用固定 Python 源码，C、D 各自运行本批 Rust 单文件。每条记录包含组别、构建号、页面与夹具摘要。表中上传一栏使用浏览器拦截和转发，同一套条件运行四组。

| 组 | 结果未知后人工核对 | 首发、补充和中断 | 切换期间上传 | 仅复验上传失败项 |
| --- | --- | --- | --- | --- |
| A | [6/6](answer-uncertain.json) | [36/36](delivery-switch.json) | [4/6](transitions/upload-switch-A.json) | [0/2](transitions/upload-switch-A-repeat.json) |
| B | [6/6](transitions/answer-uncertain-B.json) | [36/36](transitions/delivery-switch-B.json) | [4/6](transitions/upload-switch-B.json) | [0/2](transitions/upload-switch-B-repeat.json) |
| C | [6/6](transitions/answer-uncertain-C.json) | [36/36](transitions/delivery-switch-C.json) | [4/6](transitions/upload-switch-C.json) | [0/2](transitions/upload-switch-C-repeat.json) |
| D | [6/6](transitions/answer-uncertain-D.json) | [36/36](transitions/delivery-switch-D.json) | [4/6](transitions/upload-switch-D.json) | [0/2](transitions/upload-switch-D-repeat.json) |

## 如何解释结果

1. 对照 [F15-052、W18-363](../001/answer-uncertain.md)，首次提交触发一次原生补充。重复读取、冲突、重连、取消及人工核对期间均保持一次。仅在核对后再次主动提交才达到两次。这里不覆盖原生接受后网络丢失。
2. [六条写入时序](../001/delivery-switch.md)分别在控制读取中或服务写入完成时切到同号另一目标。每次均有四次原生观察。每组第一目标合计开轮 30 次（含准备 24 次）、补充和中断各 6 次。第二目标均为零。
3. A 另用 [Python 内部延迟回执](upload-switch.json)，通过 5/6。WebKit 触摸在六项切换断言后停在 `FE3.account.scope`，[原样重试](upload-switch-repeat.json)仍停在同一位置。
4. 表中四组 WebKit 均停在 `INT.uploadSwitch.original` 之后，未取得下一项 `held`。在[单独的传输诊断](upload-transport.json)中，页面传给 XHR 的文件为 20 字节，但测试驱动转发时取不到请求体。8 次 H101 全为 422，两边目录均空。Chromium 对照正常。不能据此断定实际 WebKit 用户上传也会缺少请求体。
5. 只在新建的诊断环境直通原文件，8 次均取得真实 201，原目标字节核对相符，切换时发出中止，第二目标无文件。包含页面收尾断言时为 6/8。A、C 的 WebKit 触摸各出现一次 `resize` 页面错误，保留 INT-029。未执行到的原生观察保持为空。[再次运行直通](upload-transport-repeat.json)也为 6/8，失败位置一致。两份导出共用同一轮 9 条观察（含对照），只重做直通。6 条成功路径的去动态字段日志内容相同，不能仅凭摘要推断独立覆盖增加。

上述结果只检查切换到另一目标期间的行为。[同一会话目录变化](upload-destination.md)仍存在误写风险，单独追踪 INT-054、INT-055。

## 重放

使用隔离环境下带依赖的 Python 和本批固定的 `matrix010`，每次指向新目录。先执行，再复核本地原件并导出。失败时执行命令按实返回非零，下一条导出命令独立运行。

```bash
umask 077
python -EsB integration/candidate_transitions.py "$matrix010" "$space/answer" B answer_uncertain
python -EsB integration/candidate_transitions.py "$matrix010" "$space/answer" B answer_uncertain --publish "$space/answer.json"
python -EsB integration/candidate_transitions.py "$matrix010" "$space/upload" D upload_switch
python -EsB integration/candidate_transitions.py "$matrix010" "$space/upload" D upload_switch --publish "$space/upload.json"
python -EsB integration/candidate_transitions.py "$matrix010" "$space/retry" D upload_switch --repeat "$space/upload"
python -EsB integration/candidate_transitions.py "$matrix010" "$space/retry" D upload_switch --repeat "$space/upload" --publish "$space/retry.json"
python -EsB integration/candidate_transport.py run "$matrix010" "$space/observed"
python -EsB integration/candidate_transport.py run "$matrix010" "$space/relay" --relay "$space/observed"
python -EsB integration/candidate_transport.py archive "$matrix010" "$space/observed" "$space/relay" "$space/diagnosis.json"
python3 -EsB -m unittest discover -s integration -p test_candidate_transitions.py
```

替换组别和场景为表中其余组合。发送使用 `delivery_switch`，A 的额外服务内延迟使用 `A upload_switch --service-gate`。传输复验另建直通目录并保留原观察输入。
