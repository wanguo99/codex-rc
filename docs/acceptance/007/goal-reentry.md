# 007 · 管理范围变化后重新打开目标

[构建记录](matrix.json) · [001 行为与要求](../001/goal-reentry.md) · [007 首轮和原样复测](goal-reentry.json)

## A 组基准

桌面 Chromium，合成目标，浏览器拦截目录回复并改变可管理标志，随后恢复。同一目标先从 Plan 预览改写内容，分别重新打开预览、直接查看详情。未做真实撤权。判断对象为 F18-003、F18-027、F18-114，W19-022、W19-274。

A 两条路径首轮均走完，补加计数的两次独立观察也走完。撤回时原弹窗保留编辑、显示不可开始提示并禁用创建。原弹窗恢复可操作时仍看得到编辑。手工关闭后再开预览显示原方案，直达详情没有旧草稿入口。四次均未在复入后的页面发现刚才的编辑值。结果限采样时的页面和控件，没有检查本地存储，不能据此认定永久丢失。

每次走完的路径均观察到两次原生目标读取和一次恢复。目标设置、清除、会话设置、开始和补充操作各零次。此处的手动关闭不同于 [INT-048](../../issues/INT-048.md) 的重接后草稿被新目标替换。INT-044 仍需决定失去开工资格和撤回整项目标管理权的行为边界。

## 同时取得的对照

以下仅封存同批已执行的对照。首轮 8 次完成 4 次，原样复测 7 次完成 3 次。15 次双端先导、8 次原方案对照全部通过。完成表示取得有约束的观察，未据此验收整条 W。

| 组 | 重开预览 | 直达详情 |
| --- | --- | --- |
| A | 手工关窗后为原方案 | 手工关窗后无旧稿入口 |
| B | 页面撤下后为原方案 | 页面撤下后无旧稿入口 |
| C | 目录改变后等待提示超时，另两次也超时 | 同处超时，另一次走完且无旧稿入口 |
| D | 首轮及第二次缺报告，第三次为原方案 | 首轮联合断言未满足，第二次缺报告，第三次无旧稿入口 |

- [预览观察](reentry-observe-preview.json)与[详情观察](reentry-observe-details.json)保留原顺序和时限。C 两次均停在第 152 行等待原版提示。所选目录回复成功，目标在线且不可管理，观察窗口共收到三次目标列表回复，选中回复并非最后一次。采样时没有弹窗、编辑器、指定提示或页面错误，写意图为零。无法由此认定服务持续返回同一状态。
- D 详情独立观察走完。D 预览在进程异常结束时记录到未处理的拒绝，未取得最终界面或原生次数。另一次[异常分类](reentry-rejection.json)将首个可识别的业务调用定位到临时 `goal_limits_pair.mjs` 第 110 行，`route.fulfill` 报告该请求已处理。此证据只对应增加分类的这一次。不能据此为 INT-046 其余缺报告记录补上原因，也无法证明之前各次没有写入。

## 重放

按[隔离前提](../../../integration/README.md#双客户端和业务专项)准备 007 的 `matrix`、空私有目录 `space` 和浏览器缓存。A 组可单独重做。两条路径各用新目录，详情入口加 `--details`。核对失败时先保存本次报告。

```bash
umask 077
python -EsB integration/goal_reentry.py 007 "$matrix" "$space/preview" --groups A
python -EsB integration/goal_reentry.py 007 "$matrix" "$space/details" --groups A --details
python -EsB integration/reentry_observation.py 007 "$matrix" "$space/observe-preview" --groups A
python -EsB integration/reentry_observation.py 007 "$matrix" "$space/observe-details" --groups A --details
python3 -EsB -m unittest discover -s integration -p 'test_*reentry*.py'
```

对照来自相同命令的 `--groups A B C D`。原样复测依次为详情 C、D、D 和预览 C、D、C 与 D。每轮取 `results.json` 的工具与组记录按次序存入 `attempts`。异常分类入口为 `python -EsB integration/reentry_rejection.py 007 "$matrix" "$space/rejection"`，仅对应此前的 D 组独立诊断。
