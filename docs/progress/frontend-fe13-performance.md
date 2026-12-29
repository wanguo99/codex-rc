# FE13.13 前端性能与资源释放

2026-12-29，按[计划](frontend-fe13.md#fe1313-性能与工程质量)比较新版前端自身的两个版本。前为 `1c34001d`，后为 `d6419043`。两组都使用 `9b68fa97` 的 Python 源码投影，以下浏览器负载使用合成响应。Node 22.23.5、同一锁文件、同一台共享 Linux 主机、Playwright Chromium 构建 1254。各项串行执行，未隔离其他用户的 CPU 和磁盘负载。

## 改动与边界

`SessionClock.vue` 每行显示短标签和完整本地时间，跨日时每行最多执行三次本地格式转换。`MessageTimestamp.vue` 还要求结束时间、年份、秒和时区。`conversationTime.ts` 按需创建五种格式化器，使用已绑定的 `format`，在微任务内清空引用。只在同步批次内复用，不缓存日期、用户、消息或 DOM。行排序、可见性监听、拖动和消息增量归并逻辑保持原实现。

[用例](../../rust-frontend/tests/fe13/performance-clock.test.mjs)校验 500 轮输入只创建 5 个格式化器，跨越微任务再执行相同输入累计创建 10 个。页面用旧的本地化方法独立生成期望值，检查当日、跨年、仅完成、未知、ISO、精确时区、可访问名称、展开和收起后的焦点。

## 生产构建

| 字节 | 前 | 后 | 上限 |
| --- | ---: | ---: | ---: |
| 工作台传输量 | 180074 | 180141 | 190000 |
| 加控制器 | 191800 | 191867 | 200000 |
| 非终端排除任务原始体积 | 1445778 | 1445644 | 1449521 |
| 干净构建目录 | 3306838 | 3306822 | 3400000 |

两次 `quality:budget` 均通过。剩余空间最紧的一项还可增加 3877 字节，后续涉及常驻代码的变更仍须检查完整图。

## 目录 500 / 2000 行

四个合成目标，每个含 500 行，跨目标复用原始线程 ID。每种回收设置交替执行前后、后前、前后。下表给出三次原始毫秒值和中位数，长任务为加载、拖动的个数中位数，帧 P95 合并同一设置的全部间隔。GC 指夹具在采样时主动请求回收。

| 组别 | 首批三次 | 首批中位 | 全量三次 | 全量中位 | 长任务 | 拖动帧 P95 ms |
| --- | --- | ---: | --- | ---: | --- | ---: |
| 常规前 | 311 / 473 / 500 | 473 | 2124 / 2257 / 2567 | 2257 | 19 / 2 | 65.0 |
| 常规后 | 353 / 299 / 332 | 332 | 2312 / 1883 / 2040 | 2040 | 11 / 1 | 50.0 |
| GC 前 | 490 / 595 / 497 | 497 | 2716 / 2320 / 3034 | 2716 | 12 / 3 | 74.8 |
| GC 后 | 416 / 297 / 344 | 344 | 1976 / 1858 / 2365 | 1976 | 22 / 1 | 47.4 |

四组的 DOM 节点中位数均为 36146，布局读取 80 次。夹具未请求历史续页，未写入排序、生命周期或指令。两种设置的加载中位数、拖动间隔 P95 均下降，GC 组加载长任务由 12 增至 22，常规首轮全量反而慢 188 ms。三次样本不足以证明普遍改善。常规全量 2040 ms、拖动 50 ms 仍高于 FE12 历史参考 1959 ms、28.8 ms。没有调整预算、引入虚拟化或省略权限校验。

## 切换、阅读和发送

每个视口对同一组 20 个会话做三轮切换，60 次切换对应 60 次订阅，1 个套接字。三次采样间，桌面始终为 1746 个 DOM 节点、315 个监听，模拟手机为 1638、295。末次减首次均在 1048576 字节、5 个监听预算内。

| 组别 | 三次堆字节 | 增量 | 显示 / 回显 P95 ms | 发送长任务 |
| --- | --- | ---: | --- | ---: |
| 前桌面 | 7880892 / 8067976 / 8271580 | 390688 | 33.8 / 107.0 | 8 |
| 后桌面 | 7877884 / 8064940 / 8270988 | 393104 | 27.0 / 94.7 | 6 |
| 前模拟手机 | 7829276 / 8099444 / 8334448 | 505172 | 36.2 / 120.2 | 10 |
| 后模拟手机 | 7925776 / 8165240 / 8409156 | 483380 | 17.3 / 68.9 | 0 |

阅读四组锚点漂移 0.375 px，按游标补读，无缺口、重复或意外跳转，恢复跟随。每组 100 次普通发送，另有一次结果未知，共 101 次写入。未观察到消息丢失、重复、空白、替换或错误未读，发送期间目录、正文和待办 GET 均为零。100 ms 上限针对显示 P95。保留私有预检的失败记录，早先 4 次发送的模拟手机样本曾达到 158 ms，同输入重试 31.2 ms，20 次样本为 16 ms。未做长稳，不据此承诺持续运行下无泄漏。

## 复验

在含所列提交和依赖的仓库根目录，选全新私有目录，禁用时间线基线豁免。测试程序采用后版本，旧版本仅提供静态资源。

```bash
set -eu
umask 077
unset RC_TIMELINE_BASELINE RC_TIMELINE_ASSETS PLAYWRIGHT_BROWSER_EXECUTABLE PLAYWRIGHT_CHROMIUM_EXECUTABLE
export PLAYWRIGHT_BROWSER=chromium
mkdir -p "$PWD/.local"
work=$(mktemp -d "$PWD/.local/clock-XXXXXXXX")
for rev in 1c34001d d6419043; do
  .venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py --lab "$work/$rev" \
    prepare --frontend rust --commit "$(git rev-parse "$rev")"
done
old="$work/1c34001d/frontend"
cd "$work/d6419043/frontend"
cmp "$old/package-lock.json" package-lock.json
nice -n 10 npm run quality:performance
for gc in 0 1; do
  RC_CATALOG_SAMPLES=3 RC_CATALOG_GC=$gc nice -n 10 node tests/catalog-pressure.mjs "$old/dist"
done
for path in "$old/dist" "$PWD/dist"; do
  RC_TIMELINE_ASSETS="$path" RC_TIMELINE_HEAP=1 RC_TIMELINE_SENDS=100 nice -n 10 npm run test:timeline
done
for suite in interaction-performance interaction-latency auth-baseline; do
  nice -n 10 npm run "test:$suite"
done
```

## 请求和延迟

`quality:performance` 五种场景各三次。快速、120 ms、150 ms、慢目标并行、活跃优先的消息可见中位数分别为 176、982、1095、1179、1092 ms。启动最多 21 个请求，独立身份基线也通过。`test:interaction-performance` 打开耗时 63 ms，帧 P95 为 19.9 ms，内联突发读取 0，短审批按需加载且草稿保留。

`test:interaction-latency` 首次在第 113 行等待 `window.fixture` 30 秒超时，尚未进入弹窗行为断言。相同命令复验通过，确认场景从点击到关闭 4 ms。另两份去掉 Vite 缓存的隔离副本启用 `DEBUG=vite:deps` 均通过，关闭均为 6 ms。最初制作诊断副本时有两次因漏复制 Vite 依赖目录在 Node 导入阶段失败，补全依赖后才进入浏览器。首次等待的原因未定位，未改等待时限。

## 回归

构建预算、身份读取预算（16 处 18 个引用）、类型、格式、架构、构建依赖、领域、会话列表和性能阈值检查均通过。三种浏览器环境各跑 18 项，其中含一次格式化器计数，覆盖排序期间拖动取消、撤权、行焦点、长消息跳转、未读和阅读锚点。分别用 `fe13_lab.py --lab <后版本目录> browser --suite history --jobs 1 --match catalog-status.test.mjs,render-messages.test.mjs,mid-render.test.mjs`，设置 `PLAYWRIGHT_BROWSER` 为 `chromium`、`firefox`、`webkit`。匹配含 `proof-mid-render.test.mjs` 在内的四份历史脚本，每核 24 项通过，0 跳过。W08-095～097、W13-007～020、W13-189 的新增断言范围见[本轮观测](frontend-fe13-results.jsonl)。前后两份 lab 终检均通过。
