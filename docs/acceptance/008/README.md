# 008 · 终端只读检查与展示摘要的前端增量

[来源清单](../../../integration/batches/008.json) · [版本与目录树](versions.json) · [冻结记录](freeze.json) · [两组构建](increment.json) · [前端验收脚本自检](frontend-checks.json) · [上一批](../007/README.md)

本批固定前端 `bc0d0f8f`、主线 `315a1e8b`、后端 `cae2643a`、联调 `43bf0507`。相对 007，前端在 `b302558d` 后增加一次提交，涉及 7 个源码文件、3 个测试、Vite 配置和 1 个 FE13 位置映射脚本。变更要求区分展示用的终端摘要与当前可用槽，并在权限变化时取消正在进行的只读检查。未更新产品清单或进度台账。主线定义、API 与事件、依赖锁以及 Devtool 与 007 相同。主线原版 Web、Python、Rust 源码未变。只复验受影响的 B、D。

## Devtool 0.35.14 的独立结果

| 配置 | 网页来源与复用 | 单文件摘要前十位 | 运行检查 |
| --- | --- | --- | --- |
| B · 新版 Web + Python | `6417f70779`，首次编译 | `c2aa867c52` | 首次启动、HTTPS/WSS、改密、重启 |
| D · 新版 Web + Rust | 同一网页，命中受控缓存 | `6c44ee68c9` | SSH 固定身份拒绝、双连接订阅、实时变化和合成目标处理 |

两组均通过 281 份资源的 HTTPS 读取与压缩结果核对，Web 摘要 `3575d90fe4`。007 的新版 Web 为 275 份，摘要 `490142d240`。增量的构建与功能验收分开统计。前端脚本独立干净检出运行 12 个模块、111 项自检，均通过。该结果只覆盖验收脚本自身。

## 复核方式

参照[取下一批和双端实测](../../../integration/README.md#取下一批)。在隔离目录用 `batch.py prepare` 和已复核的本地依赖缓存，单独执行以下配置。每轮输出到新的私有目录。前端自检按[附加验证](../../../integration/README.md#附加验证)从固定提交的分离检出执行，并将原始日志传给 `frontend_checks.py`。

```bash
pins=integration/batches/008.json
(
  cd "$matrix"
  sha256sum -c devtool.sha256
  ./devtool build test-integration -b config-origin-backend-rust-frontend --jobs 4
  ./devtool build test-integration -b config-rust-backend-rust-frontend --jobs 4
)
python3 -EsB integration/increment.py "$pins" "$matrix" "$space/increment-008" BD
python3 -EsB integration/evidence.py "$pins" "$matrix" B D
python3 -EsB integration/frontend_checks.py "$pins" "$repo" "$space/frontend-python.log" "$space/frontend-checks.json"
```

[静态变更范围](../../comparison/008/README.md)分开列出精确关联和保守复验编号。[同脚本前后对照](../009/README.md)在本批资源上复现四个入口脚本在样式迟到时被自动重复请求，保留本批[原结果](menu-assets.json)。

[终端只读摘要、换代与切换](terminal-review.md)保留模拟、原生脚本与双后端的独立结果。24 场页面行为符合预期，D 两场额外网络层静默检查失败。

[服务与手势](../009/services.md)按增量分开保留 14 个服务专项、两内核复验和附加计数。[双端相邻输入](adjacent.jsonl)共 132 场通过。

## 独立工程回执

[B 组](engineering-B.json)五个工程步骤均完成。[D 组](engineering-D.json)前四项完成，后端在可信审计步骤以 2 退出。两组前端 TAP 均为 1,392 项，跳过 0 项，各自完成独立工作台检查。两组主线 Python 发现 1,011 项，跳过 10 项，其余通过。D 组 Cargo 测试 499 项通过，4 项按上游条件忽略。可信审计缺失按 INT-018 留阻塞。

[质量回执](quality.json)核对 B、D 版本、程序、资源及工程日志。两组 46 项资源上限和实测量一致，保留完整工作台计数以及两项间接导入。参见[工程重放](../../../integration/README.md#归档工程回执和增量)。
