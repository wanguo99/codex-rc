# FE6 输入、附件、执行与核对联验

2026-12-28（北京时间）。实现与验证提交 `2a522b0d`，产品清单 `96bfb982`，前端构建目录摘要 `c103a2c1d9b9cfc14d9c071b0e1c0a8f7aa98e9da7ccfac57a9032dece72b824`。所有写操作只针对合成目标。未修改主线产品定义、服务版本或维护部署。

## 分项结论

[证据表](frontend-fe6.jsonl)逐号保留定义、功能、入口、直接操作与依赖、实现、输入、断言、浏览器及判定范围。[分支进度](frontend.jsonl)追加 872 项，涉及 108 个 F。行号与套件取自验证时的快照，配对组的序号指向该组内的检查。

| 归属 | 生效 | 按定义范围通过 | 部分验证 | 存在功能差距 |
|---|---:|---:|---:|---:|
| [W15](../product-inventory/interactions/W15.md) | 231 | 182 | 49 | 0 |
| [W16](../product-inventory/interactions/W16.md) | 243 | 208 | 30 | 5 |
| [W17](../product-inventory/interactions/W17.md) | 224 | 136 | 85 | 3 |
| [W21](../product-inventory/interactions/W21.md) | 174 | 94 | 80 | 0 |
| 合计 | 872 | 620 | 244 | 8 |

- 523 个编号补充分支断言，另 1 项在等待条件达成后核对实际结果。没有前端直接请求的编号按定义限定前端结论。涉及直接操作的 238 项尚缺编号级后端配对，另 6 项配对范围有限，保留部分验证。失败保护和成功路径分别计量。
- 9 个主线部分验证编号在本阶段补到前端结果。W15-136 核对临时列表，209、211 在异步粘贴和剪切途中替换编辑器。W21-008 刷新期间切换会话确认原面板已消失，045 至 049 核对 5 种历史队列动作名称且不触发队列请求，不扩展到新建或执行队列。
- 在 `2a4a316a` 延迟预览资源，三内核切换后返回均发现一份尚未展示的附件已写入草稿。等待预览就绪、再核对会话及选择后，旧附件不再写入。只调整样式或预加载时，WebKit 仍有布局观察器告警。编辑器读取交付宽度，时间线合并到下一帧测量，卸载清理。Python WebKit 窄屏另测草稿和附件各 9 轮，未见页面错误。

## 同一构建的隔离配对

Python 后端树 `87777da5` 与主线相同。Rust 取自 `e568f091`，断网构建，Clippy 和 18 个单测通过。两端 108 份公开资源摘要均为 `f9bedb8193dd34a6f3b0caebe9de2f347c6ede4958b361cb0e2a0a16a02b08e9`，Brotli、gzip 各 78 份协商文件合计摘要 `5f12a240738cd94d3f07c5a7c42627ef6ad224aa059d7d9c00d542c92024c34d`。

每套在 Chromium、Firefox、WebKit 各测 1360×840 鼠标及 390×844 触摸模拟，每端 36 场。Python 972 个检查涉及 131 个 W，Rust 900 个检查涉及 118 个 W，含环境边界和重复复测。117 个编号有两端证据。表中数字为每场检查数。

| 场景 | Python | Rust | 核对结果 |
|---|---:|---:|---|
| [提示词](../../scripts/frontend_acceptance/prompts_pair.py) | 20 | 20 | H042、H043 的读写与冲突按身份隔离，核对实际回读 |
| [草稿](../../scripts/frontend_acceptance/draft_pair.py) | 25 | 25 | 输入、切换、附件及失败后的实际内容按作用域保存 |
| [附件](../../scripts/frontend_acceptance/attachment_pair.py) | 67 | 54 | Python H101 核对原字节与 SFTP 失败清理。传输到 100% 后取消再手动选择同名文件，6 次均为 409 且原件完整。Rust 未写目标文件 |
| [投递及中断](../../scripts/frontend_acceptance/delivery_pair.py) | 9 | 9 | W17-210 同一轮两次确认只派发一次。丢包核对原编号。Rust 中断被拒后保留活动轮次 |
| [并发发送](../../scripts/frontend_acceptance/delivery_race_pair.py) | 7 | 8 | 同一会话两设备并发，Python 一次启动、一次追加到原轮次。Rust 一次接受，另一次拒绝，原文保留，无静默重发 |
| [操作历史](../../scripts/frontend_acceptance/receipt_history_pair.py) | 34 | 34 | 核对结果未知、大小写及紧凑 ID、键盘、锁定、取消再确认，H068 读取及 H069 空对象确认。刷新后已核对记录不再阻塞，不重放原命令 |

**Rust 差距**按编号分开登记。

- W16-091、092、178、202、209 涉及的 H096 图片、文件及混合发送在派发前返回 422 和 `NOT_IMPLEMENTED`，没有启动原生轮次。H101 小文件返回 422。W16-178 的 1 MiB 上传三次明确 422，另三次出现 XHR 请求失败，无可用 HTTP 状态码。所有样本均无 SFTP 写入。
- W17-062 缺少 `serialMessages`。W17-055 核对按能力省略参数，W17-076 核对拒绝后的保留与零重发。Python [串行专项](../../scripts/frontend_acceptance/delivery_serial.py)另验 8 个场景，包括容量 4 和模拟 10 秒期限。W17-206、207 的 H093 未实现，拒绝未改变活动轮次。拒绝结果不计入中断成功。

## 浏览器及工程检查

三内核各重放 39 个历史文件。Chromium、Firefox 各通过 254 项，WebKit 通过 253 项，W15-163 的裸控件不支持该原生拖动，跳过 1 项。对应分支断言命中 523、523、522 个编号。编辑器专项各 61 项，操作各 73 项。Chromium 工作台 220 项，Firefox 和 WebKit 补测各 155 项。套件之间有交集。按编号去重，864 项有三内核断言，1 项有两个内核，4 项仅 Chromium，3 项仅 Node。列表 123 项、领域 63 项、恢复 17 项、双设备回执 6 项、Python 服务与关联测试各 33 项，54 个编号附关联服务端证据。

身份预算 18 个引用、16 个站点。架构、类型、格式、完整构建、资源、性能、时间线、浏览器主流程、横屏与无障碍检查通过。工作台含控制器 199,255 B，时间线 8,697 B。Chromium 交互夹具打开 314 ms、提交 418 ms、首绘 281 ms、点击到关闭 4 ms。

与 FE5 比较，三内核 60 个画面中的元素、列表行、消息和溢出统计保持一致。Firefox 与 WebKit 各 20 张截图一致。Chromium 13 张一致，768×1024 触摸聊天画面的发送按钮边角及状态下拉区域有 221 个 RGB 像素不同，单通道最大差 18，其他 6 张最大差 1。同版重拍有 19 张一致，另 1 张列表有 146 个像素不同，最大差 2。保留实际差异。未进行 iOS 或 Android 真机验收。

## 复验入口

- 设置 `PLAYWRIGHT_BROWSER`，分别调用[隔离回放](../../scripts/frontend_acceptance/run_browser.py)的 `--owner FE6 --conditions --cases --jobs 3` 及 workspace、operations、session-list、domain、recovery、browser、receipts、timeline、auth-baseline、landscape、accessibility 套件。具体选项及断言见证据表。
- 先构建前端，按上表在专用回环环境设置 `PYTHONPATH=backend:tests:scripts`，用项目虚拟环境的 Python 加 `-B` 运行各脚本。窄屏加 `--narrow`，Rust 加 `--rust-binary` 指向含同一静态包的隔离构建。全部使用合成账户、SSH 目标替身及受控原生协议。
