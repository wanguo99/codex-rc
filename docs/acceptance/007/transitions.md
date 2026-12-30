# 007 · 在途切换和双端人工核对

[构建与来源](matrix.json) · [共用驱动](../../../integration/transition_review.py) · [测试副本](../../../integration/transition_fixture.py) · [上传转发诊断](upload-transport.md)

按三内核和桌面、模拟触摸分开执行。A、B 使用 Python 源码，C、D 运行对应的 Rust 单文件。每场独立创建本机合成状态和回环目标。页面与候选清单核对，不替换产品资源。

| 组 | 结果未知后人工核对 | 发送、补充、中断切换 | 上传切换，浏览器控制回执 | 仅原样重放失败 |
| --- | --- | --- | --- | --- |
| A | [6/6](answer-uncertain.json) | [36/36](delivery-switch.json) | [4/6](transitions/upload-switch-A.json) | [0/2](transitions/upload-switch-A-repeat.json) |
| B | [6/6](transitions/answer-uncertain-B.json) | [36/36](transitions/delivery-switch-B.json) | [4/6](transitions/upload-switch-B.json) | [0/2](transitions/upload-switch-B-repeat.json) |
| C | [6/6](transitions/answer-uncertain-C.json) | [36/36](transitions/delivery-switch-C.json) | [4/6](transitions/upload-switch-C.json) | [0/2](transitions/upload-switch-C-repeat.json) |
| D | [6/6](transitions/answer-uncertain-D.json) | [36/36](transitions/delivery-switch-D.json) | [4/6](transitions/upload-switch-D.json) | [0/2](transitions/upload-switch-D-repeat.json) |

## 同一输入下实际发生了什么

- [异步题](../001/answer-uncertain.md)对应 F15-052 和 W18-363。初次提交产生一次原生补充，核对前的重复读取、冲突请求、重连和取消都没有新增原生操作。人工核对后重新连接并主动提交，累计两次。新旧结果分列，双端待办均撤下。没有模拟原生端已接受但网络丢失结果。
- [发送与中断](../001/delivery-switch.md)覆盖首发、补充、中断各自在控制读取期间或已完成服务写入时切到同号另一目标。按四个观察点核对每条轨迹。每组首目标共开轮 30 次，其中 24 次为准备，另补充 6 次、中断 6 次。第二目标均为零。
- [上传](../001/upload-switch.md)的 A 组另有服务内拦截回执的 5/6。表格第三列改用浏览器转发，四组都在 WebKit 的两个视口等不到真实 201。重放未改变结果。追加观察确认转发缺失请求体。单独传递实际文件时八次均写入 20 字节，且切换时触发中止。A 模拟触摸仍有页面错误，保留 INT-029。没有取得的最终原生观察不补零，诊断不覆盖首轮。

## 重放

按[双客户端和业务专项](../../../integration/README.md#双客户端和业务专项)建立隔离环境。下例中 `matrix007` 为固定矩阵，`space` 为新建的私有目录。将组名换为表中对应组。A 的前两列使用上面两个专项的原命令。分别运行各条命令，失败场景的执行命令返回非零，原件仍用于导出。

```bash
umask 077
python -EsB integration/transition_review.py "$matrix007" "$space/send" B delivery_switch
python -EsB integration/transition_review.py "$matrix007" "$space/send" B delivery_switch --publish "$space/send.json"
python -EsB integration/transition_review.py "$matrix007" "$space/answer" B answer_uncertain
python -EsB integration/transition_review.py "$matrix007" "$space/answer" B answer_uncertain --publish "$space/answer.json"
python -EsB integration/transition_review.py "$matrix007" "$space/initial" D upload_switch
python -EsB integration/transition_review.py "$matrix007" "$space/initial" D upload_switch --publish "$space/initial.json"
python -EsB integration/transition_review.py "$matrix007" "$space/again" D upload_switch --repeat "$space/initial"
python -EsB integration/transition_review.py "$matrix007" "$space/again" D upload_switch --repeat "$space/initial" --publish "$space/again.json"
```

输出包含具体输入、内核与版本、视口、执行到的断言、服务观察和日志摘要。每一轮发布到新文件。重放只选相同条件首轮失败的输入。
