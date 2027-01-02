# 018 浏览器及工程专项

## 固定实物上的配对输入

[前 22 轮](paired/runs.json)对应 274 条[结果](paired/paired.jsonl)，[C/D 补充](extras/runs.json)再有 40 条[结果](extras/paired.jsonl)。按 attempt、组、场景、内核、视口定位，包含先导、首次和复测。每次尝试有独立流水、脚本和原始输入摘要。断言、未生成报告以及工具的附加检查分开统计。

|组|通过（含先导）|其中先导|断言失败|附加检查失败|无报告|
|---|---:|---:|---:|---:|---:|
|A|71|15|7|2|0|
|B|78|14|0|0|0|
|C|71|17|7|2|1|
|D|75|14|0|0|0|

- history 在 A/C 桌面及触摸均停于 FE13.R52.notice（INT-003）。registry-invitations、registry-recovery 分别停于 W03-006、W04-040，真实 15 秒检查另有各一次提示不符（INT-030）。普通网络故障后的主动重试通过。
- A/C 各两次 registry-links 未取得预期的 H027 回读。核对前端 964504b3 的 `scripts/frontend_acceptance/account_links_pair.mjs` 第 114 行，FE3.account.scope 是外层报错，按 INT-031 保留。goal-usage 在这两组均止于 W19-700（INT-028）。019 对四项单独复验。
- C selection 首次未产报告，75 条轨迹有关闭和未捕获异常。相同场景独立复测两次通过。缺少首次异常的上下文，仍不能确定原因。
- 24 次 prompts-current 覆盖四组、三引擎和双视口，分别核对两端启动读取、直接保存、冲突回读、显式续存与写入次数。reentry-AB、reentry-CD 使用[目标保护用例](../../../integration/plan_018.py)分别验证早到及迟到，恢复、重试、权限及手动限制有独立检查。scope 三项仅适用于当前 Python 双目标夹具。restore-plan 没有实际重启服务。偏好超时、宽限、迟到、读取失败重试和冷却恢复四组均通过，模型另见[服务对照](service.md)。

## A/B 页面及局部性能

[七个独立流水](ui.json)由[读取工具](../../../integration/ui_018_results.py)逐个核对输入顺序、退出码、分组、原始日志和页面测试摘要。仅 switch 使用真实 Python 源服务和合成库，页面组件、模拟服务和单模块测试都单列，不计为 C/D 通过。

- A → B → A 在 Chromium 使用同一设备、库和登录，三次真实服务启动。旧页面已有缓存，两次切换均未加载旧资源，私有缓存和跨版命中均为零，修订为 0、1、2，累计写入 2、3、3。回退后没有多写一次。
- 共享工作台原始 TAP 为 A 147、B 136。INT-085 复核发现每组有两项仅加载 accessible-controls.mjs 和 interactions-settings.mjs。可计入具名 TAP 的是任务进度、更新、提示词和计划模式，A 145、B 134。可达控件和设置必须单独核对实际入口。B 焦点、键盘、计划和视口首轮通过 38 个，另 4 个因只读目录下缺 Vite 缓存失败。改为每次私有可写缓存后原 4 项通过。无跳过、取消或待办。另有 [12 个实时增量模拟输入](live.json)覆盖 W22-040 至 W22-044，未启动后端。
- 首轮质量任务 12/15。A/B 交互性能缺临时缓存，B 预算检查缺同次构建的依赖图。改为临时挂载并按 SHA-256 核验原构建图，缓存复测 2/2，预算加交互原输入复测 4/4。两组均通过各自体积和页面性能预算。末次 Chromium 打开 60、61 ms，帧间隔 p95 约 17、16.9 ms。数据仅代表本轮固定夹具。
- 共享 Python 侧计划历史、运行时恢复、写恢复、SSH、终端、复用和状态分别运行 9、14、13、11、5、4、10 项。A/B 各自的同时登录和终端测试覆盖回显、重开与退出，点击至可用实测 273、365 ms。完整工程与长稳仍需单独判断。

使用私有虚拟环境运行 `python -EsB integration/ui_018.py "$matrix" "$new" shared`，另取新目录分别执行 focus、viewport、switch。质量驱动为 `python -EsB integration/quality_018.py "$matrix" "$new"`。复算原七轮使用 `python -EsB integration/ui_018_results.py "$private" "$new_file"`。目录名见结果中的 name，工具拒绝覆盖和不完整流水。旧工具失败由 driver 摘要定位。

首轮 scope 仅有 A/B。[Rust 双目标补验](goal.md)另起独立输入、真实服务与回执，不计入前述 314 条。

## INT-085 · 共享入口复核

[新回执](ui-corrected.json)与 [旧归档](ui.json)分别校验。原工作台直接把两个只导出函数的文件交给 Node，文件名本身被报告为一次成功。新执行器调用 workspace-accessibility.mjs 和 workspace-read.mjs，后者执行至 interactions-settings。单纯加载、遗漏具名检查、重复标记和非零退出不会计入成功。复算旧归档只允许原七轮的完整摘要。

|组|执行器完成|具名 TAP|可达控件具名检查|达到设置前后累计阶段|自动扫描画面|存在待人工核查项的画面|
|---|---:|---:|---:|---:|---:|---:|
|A|6/6|145|8|5|10|9|
|B|6/6|134|9|5|13|12|

两组可达性自动扫描均未报告违反项，部分颜色和标签检查仍需人工核对。各列单位不同，不能相加。两个面板的焦点行为仍按[原版键盘复验](focus.md)独立判断。上述实测基于 018 成品页面、Chromium 和隔离模拟接口。

按上文 shared 命令将输出指向私有目录下的新 ui-corrected，再以 `python -EsB integration/ui_018_results.py "$private" "$fresh" --corrected` 导出。原七轮命令仅用于旧版归档复算。
