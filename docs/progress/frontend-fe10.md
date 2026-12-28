# FE10 整体复验与清理

## FE10.1 全量核账

2026-12-28（北京时间）。清单 `96bfb982`，前端源码 `5446655a`，补验工具 `f2b528fe`。前端目录摘要 `7b97e151d0928af76e81d4b3657d8291bbe1f84a373d5f096caf5af65ac4275b`。本节统计截至 FE10.1。后续同一构建配对另计。

[逐项进度](frontend.jsonl)共 7,158 行，7,152 个生效 W 对应 942 个 F、8,388 条关联。每个 W 只按主责阶段统计一次。FE1 有 53 次同号 Rust 补验，FE2 的 21 条跨域增量仍以原主责归属计数。已替换的 6 项保留原行及 9 个生效后继。迁移涉及 33 个已移动或更名的旧文件路径，影响 171 个原阶段编号。原记录按对应提交核验，[反查工具](../../scripts/frontend_acceptance/review_ledger.py)同时解析现有实现位置。

### 逐号判定

| 范围 | 总数 | 已验证通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| 生效交互 | 7,152 | 4,165 | 2,160 | 827 |
| 初始高优先级 | 250 | 73 | 152 | 25 |
| 主线部分验证 | 308 | 206 | 61 | 41 |
| 其中原浏览器条件 | 130 | 96 | 9 | 25 |
| 其中原浏览器断言 | 134 | 96 | 29 | 9 |
| 其中主线增量 | 44 | 14 | 23 | 7 |

各分组与总量有重叠。每条均可按原定义、主责记录、增补证据与剩余边界复核。仅有等待成功、驱动到达、共享断言、关联服务用例或 Rust 拒绝的编号不据此判定业务通过。7 个[人工复核项](frontend-review.md)中，W05-103、W18-564、W24-767、W24-768、W24-776、W24-781 已按分支修订通过。W19-700 的目标刷新与错误提示在 Python 和组件核对，Rust H088 不返回目标能力，单列差距。

以每项可追溯的首个独立依据统计。原分支断言 3,835、三内核新增分支 1,020、独立原断言 1,382、同号配对 557、补充断言 260、条件后结果 45、服务用例 17、通知投递 16、增量断言 14、专项复核 6。一个编号可有多种证据。上述 557 仅表示按此顺序选用配对作为依据的数量，不能用来估算两端覆盖率。

### 本次补验

[新增记录](frontend-fe10-1.jsonl)覆盖 FE1 的 215 项、FE2 的 521 项和 FE3 的 300 项。三内核分别取得 1,020 个带编号的结果，另有 16 个 Python 通知用例。按清单与原记录逐项复核后，保留未验证的例外、服务、真机和供应商限制。W22-149 旧夹具检查 `/state`，与正式 H079 的 `/status` 路径不同。调用方设 12 秒，HTTP 层通用兜底 25 秒，本阶段下调为部分验证。旧判定保留，实际取消时间另由实包补验。

- Chromium、Firefox 各通过 526 个用例执行，WebKit 521 个。每种内核涉及相同的 71 个历史文件。分批匹配时两份文件重复，Chromium、Firefox 对注册票据各追加一次 5 项的独立复验，不重复计号。
- WebKit 拒绝读取系统剪贴板。注册、恢复码和管理面板改用隔离页面内存，保留复制点击、共享取消和回退的内容断言。Firefox 密码框检查声明的自动填充属性。管理选项的跨进程读取反复引发页面崩溃，改用页面内逐项检查原控件的顺序与内容。未证明操作系统剪贴板可用。
- WebKit 抓取共享预加载依赖时可能与匿名页重叠。W01-024 在发起导航前监控工作台分包本身，未获身份时不请求。W07-022 复核边缘、延迟、短滑、纵向和有效右滑。W07-070 延迟账号返回后只更新同一定位。W07-076 刷新后仍选原归档行，无可编辑输入、正文订阅和会话写入。
- 回放直接装配已经迁出的导航、发件箱和实时订阅模块。W22-128 单独验证目录扫描的三秒计时器在作用域退出时取消。W22-211 等恢复提示退场后才断言原节点再次显示。W24-466 验证键盘打开教程和关闭按钮焦点。W24-716 验证更新遮罩期间终端隔离，收起后无补发。
- W24-393 至 W24-408 由[通知专项](../../scripts/frontend_acceptance/notice_delivery.py)逐号检查队列、目标、静音、前台抑制、去重、过期与备用通道。服务事件、目标和投递均隔离，没有向外部服务发消息。
- 核账脚本覆盖旧配对格式、后继、重复及引用错位等 6 项回归。另在内存副本注入缺一个浏览器、错组、调换编号位置、通知方法错位、篡改结果和替换构建 6 个负例，均拒绝归档。没有重写主线清单、历史测试和既有进度。

### 复核命令

在含历史提交的完整仓库根目录执行。下列查询只使用已归档数据。按旧号查询会列出所有生效后继。按 F 号查询可由 `phase` 与 `latest` 的文件和行号反查实现、断言、限制与对应版本。

```bash
python3 -B scripts/frontend_acceptance/check_ledger.py --all
python3 -B scripts/frontend_acceptance/review_ledger.py
python3 -B scripts/frontend_acceptance/review_ledger.py --id F22-032 --jsonl
python3 -B scripts/frontend_acceptance/review_ledger.py --id W19-346
python3 -B scripts/frontend_acceptance/review_ledger.py --partial --jsonl
python3 -B scripts/frontend_acceptance/review_ledger.py --priority
python3 -B scripts/frontend_acceptance/test_review_ledger.py
npm --prefix frontend run test:matrix
```

若要重跑新增分支，准备依赖及三种浏览器。匹配历史文件可分批执行，使用各次标准输出给出的隔离目录作为导出输入。[导出脚本](../../scripts/frontend_acceptance/review_probes.py)校验源码、构建、观察日志、全部引擎及测试位置，并执行 16 个 Python 通知用例。导出结果不直接改写结论。

```bash
npm --prefix frontend run build
files=$(python3 -B scripts/frontend_acceptance/review_probes.py --match)
for engine in chromium firefox webkit; do
  PLAYWRIGHT_BROWSER="$engine" python3 -B scripts/frontend_acceptance/run_browser.py --suite history --cases --conditions --jobs 3 --match "$files"
done
```
