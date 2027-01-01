# 025 · C/D 页面与双端请求

2027-01-01。使用[固定的两个 Rust 单文件](matrix.json)，浏览器为 Chromium 桌面和模拟触摸。两组分别运行同一份前端联调夹具，包含真实的两份 Web 静态目录、合成 SSH 与原生协议替身。用设备、回执和追踪摘要约束各组。[逐次结果](business/paired.jsonl)及[调用和工具摘要](business/runs.json)保留先导、失败和成功。

## INT-006

两视口 C 各失败于 `W15-165.followup1`，D 两场均通过。在两台模拟设备各自的首次 H043 之前，C 每台均已发送三个 H042，D 每台均为两个。同一后端下重现了[024 的原版差异](../024/README.md#历史-p0-复验)。没有从请求数推定重复提交或丢失编辑。请主线核对进入与打开面板前的额外触发，联调复验时保留读次数断言。017 关闭记录保留。

## 重放入口

T 为私有新目录。以下均从本批映射读取成品，保留原先导和所有断言。两种视口各自独立记录，`prompts-current` 首败令两次命令分别返回非零。其余输入仍有独立退出和判据，必须同时保留。

```sh
P=integration/batches/025.json
for V in desktop touch
do
  "$PY" -EsB integration/pair_024.py "$P" "$M" "$T/$V" --groups C D --cases prompts-current coalesced pending-dismissal receipts task-views-start task-views-steer report revision selection history uploads events initial-wait --engines chromium --views "$V"
done
"$PY" -EsB integration/guard_024.py "$P" "$M" "$T/guards" --groups CD
"$PY" -EsB integration/replay_evidence.py "$P" "$M" "$T/archive" "$T/desktop" "$T/touch" "$T/guards"
```

## 按调用分列

|调用|C|D|范围|
|---|---:|---:|---|
|desktop|13/14|14/14|桌面，含一次先导|
|touch|13/14|14/14|触摸模拟，含一次先导|
|guards|6/6|6/6|两视口双端先导及 INT-048 两种重入顺序|

两组的首次清单实际等待、同键问题、新题送达、回执、开始和追加、报告、选择会话、旧页迟到、上传和事件均有报告。D 双端先导、C 触摸报告和会话选取已独立完成。INT-068、074、093 的历史首败不由本批补签。合计 66 行通过、2 行失败，包括重复先导。不得把 [H108 专项](history.md)、[已读](seen.md)、[触摸及续页](controls.md)或另行核对的更新流程并入此分母。
