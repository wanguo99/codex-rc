# 联调 017 新版前端交付复核

## 2027-01-01 · 交联调的固定候选 952f45a8

**建议优先复验 B，保留 A 回退。** 同版 Python 下的本地评估已完成。正式替换仍需独立联调裁定。C、D 留给 Rust 后端配对。未部署、未切换服务、未改版本。

|用途|固定输入|
|---|---|
|主线交接和清单|[2ab9702431b708f46ea636a9225fc4d8af698f6a](https://github.com/wanguo99/codex-rc/commit/2ab9702431b708f46ea636a9225fc4d8af698f6a)，含原版产品 `53cfda7d` 与排序测试 `2063b727`|
|前端分支最后一次单向合并|[cd8dee62e15198539cdd23646acfcd24e8598331](https://github.com/wanguo99/codex-rc/commit/cd8dee62e15198539cdd23646acfcd24e8598331)|
|A、B 实际构建提交|[952f45a8bbd427c349880fcb5db3833b169d740c](https://github.com/wanguo99/codex-rc/commit/952f45a8bbd427c349880fcb5db3833b169d740c)|
|FE13 定位与配对脚本|[7c4a4cc2920620dfca1c40301699d59e27944de5](https://github.com/wanguo99/codex-rc/commit/7c4a4cc2920620dfca1c40301699d59e27944de5)，包含先前 W10-019 及双端脚本|
|联调 019/023 判据|[13c9bd2d52bb442e0b2830f7b58d2ea52715f874](https://github.com/wanguo99/codex-rc/commit/13c9bd2d52bb442e0b2830f7b58d2ea52715f874)|
|Rust 参考|[88d696373509d1313266deb1576d411cc8147d1c](https://github.com/wanguo99/codex-rc/commit/88d696373509d1313266deb1576d411cc8147d1c)，仅只读核对|

交接文档提交只供阅读。两个构建从同一干净提交执行，快照 `fd87824fd85681cfb3135b533962719f69e6576124f02b4a93b3f3c28ec11d9b`，Python 树 `995db587c0f44a1c87b8b8eaa34eb324f61801f4`，新版源码树 `1a40ffa4bbd8cceb9a7620ad9d667b4408625771`。已核对 Devtool 摘要，分别运行 `OFFLINE=1 ./devtool build test-integration -b config-origin-backend-origin-frontend --jobs 4` 和对应的 `config-origin-backend-rust-frontend`。A 组初次命令自动审核超时，未进入构建，重新运行通过。

|Linux x64|A 原版 Web + Python|B 新版 Web + Python|
|---|---|---|
|运行号|`20270101T031807Z-8bd8462283344fd88285524aca4ce3ab`|`20270101T031621Z-2ebbe171158f453b95fc72124da3246f`|
|前端 Git 树|`1500aaf849b2cdc49ebf91ff8fd0fd83dd8b7234`|`6aa06abad1a765f0e6ff3e2724e45059fff5a521`|
|单文件字节|`48894488`|`48962696`|
|单文件 SHA-256|`4767006177eb99f2de19585cf1bcbe576647ebe2b90d1805f223d0f4186802ef`|`1152f2b46c74632e4791d1910c14baabc3bb34386de3794a53eb0e410c492447`|
|内嵌前端清单 SHA-256|`30cf8325f77d61db6e2c3dd75cf965041f19b9c84a52649c4f23bd1062130626`|`278ef5c2757b01a229fe30f7ceda453f5eec3afc058e8149eee87e03731cb472`|
|FE13 公开资源 SHA-256|`e5140e4c50c96bb88d750ce447753b815b2d4b61a2340eee3bc883e39664a2e8`|`0b2ca8faac27364b5d595ae13ac89f64c8af98c142cf42cb8680f52fbae47834`|
|FE13 压缩资源 SHA-256|`08f95219a257461d50de4dd5586d38b2579be43d6c94d710657d2c9349078c67`|`d9fe324ca986689f361038a3972acf14a4cc9151a695b8adf658c6ebfa5d5ddc`|
|公开、br、gzip|105、58、58|116、85、85|

两组各通过两项合成传输测试、单文件首次启动、HTTPS/WSS、改密和重启。HTTPS 资源 A 221 件、B 286 件，含压缩副本，与 `fe13_lab.py` 独立准备的 dist 逐件一致。原版实验目录使用主线交接点，新版实验目录使用产品提交。两组资源树及 Python 已按 Git 树复核。

另在一个临时 Python 安装用 `fe13_web_switch.py` 实测 A → B → A。同一账号、数据库、浏览器上下文与回环端口。入口依次为 `index-rqST8JM9.js`、`index-JytrUEXo.js` 和原入口，设置修订 0、1、2，WSS 累计 2、4、6。三步均无页面错误、外域请求、私有缓存项或旧文件混用。此项验证静态工作台切换，单文件进程各自启动另测。

[本轮问题与分工](frontend-023.md) · [体积和目录帧耗时](frontend-017-performance.md) · [清单引用](frontend-017-coverage.md) · [主线交接](main-023.md)

## 2027-01-01 · 023 首轮历史对照，Python 100b6b2e

**优先独立复验 B，暂缓正式替换。** 先核对 A 与 B 的共用 Python 和各自页面，再单独评估 C/D。产品为 `b9f85042bd338a6647d2d20e02f21dc5dbc9d3d4`，脚本定位补充为 `5fefd119e21bb0ce01e4bc4053b10bd0500cfce8`。联调请使用配对脚本提交 `f9c0abe490f156cd6f5dba6621a155f1e4f9739d`，已包含定位补充和 [W10-019 过滤断言](frontend-017-followup.md)。交接文档提交只用于查阅。前端树 `ea9d116827c9409909306d4e3db0da33445b4d7d`，源码树 `7be394a7702efea9fe38fab7614389083e61830c`。[问题台账](frontend-023.md)记录中间候选、首败与后端差异。

共同输入为主线 `100b6b2e1348b8da89b2a4f709374295dc417a88` 的 Python 树 `df91d62d66907667c62e1d54bff08ccabf46704a`。A 的原版树 `729632d1e73da1651a63aa60fd12012b103cd615`。A 单文件在前端分支干净提交 `59c9712d` 使用原版配置构建，原版、Python 与主线逐项一致。B 用最终产品提交。核对 Devtool 摘要后分别执行 `OFFLINE=1 ./devtool build test-integration -b config-origin-backend-origin-frontend --jobs 4` 和对应的 `config-origin-backend-rust-frontend`。

|Linux x64|A 原版 + Python|B 新版 + Python|
|---|---|---|
|运行号|`20270101T022402Z-af5b17a6a74c4470a25688433f5e7045`|`20270101T023131Z-27b4660f6a3341229e0fae7090a38cbf`|
|单文件字节|48,889,224|48,958,432|
|单文件 SHA-256|`50a7e36946989527beb813b768907f714469b3b7477819f95ec49f656f9bc223`|`d3896f7d7643d42377844b2cc7f6a01ff0ed45e2ed09c4c5ea32b6eb8f400efc`|
|前端清单 SHA-256|`e4bcd10e915f61e22f54d880be5cae090b69b7f921191fe61ebe44aca536c139`|`ca5cf3650de06eb854428c49245663dfdaa7edcc9e27cee6d657304f7e4e3079`|
|公开、br、gzip|105、58、58|116、85、85|
|FE13 公开文件摘要|`aa3486c5e0d40247ac20e1d1e5557f0e358e077226184a6296f501c9030da6ef`|`35adbe3847381ee302c0faeee59789dbf732afae869de00511dbea66dd4eaa1d`|
|FE13 压缩文件摘要|`b30c4004a1658aa4d7643d9117be66b7b1eae9c2afd4874845fb11d2dd0e37de`|`35429fc286f9463a8a901846e6dcc802bad2ff74f15e3e30610b89fecf7fe0b4`|

两组前端、后端和整包回执均通过，ELF、帮助和维护入口通过。各两项合成传输、首次启动、HTTPS/WSS、改密及重启通过，资源核验 A 221 件、B 286 件，与 `fe13_lab.py` 分别独立准备的资源逐件相同。A 使用 `--frontend origin` 与主线输入，B 使用 `--frontend rust` 与产品输入。中间 B `59c9712d` 的摘要 `fc2c4278…` 仅留作早发复现对照。

另在临时 Python 安装用 `fe13_web_switch.py` 实测 A → B → A。首次调用误用了工作区导入路径，被脚本的来源校验拒绝。改用 B 实验目录的 Python 后端，按原断言验证。最终同一账号、数据库、浏览器及回环端口连续重启，入口依次为 `index-B_Zcg15p.js`、`index-bFjZ20JB.js` 和原入口，设置修订 0、1、2，WSS 流累计 2、4、6。无页面异常、外域请求、私有缓存项及旧资源混用。单文件首启与该页面切换分别取证，未切换线上程序。

正式替换前须复核 INT-069、070、086、100 的服务分类与端到端结果，独立联调复跑适用的 P0、P1、P2 后再销号。未使用真实 Android、iOS、系统软键盘、后台冻结、推送、手机弱网和手势，也未使用真实 Linux 或 Windows SSH 目标。FE357zk 按要求暂停。保留后续各节的历史候选、限制及首败。

2027-01-01 · Linux x64 · [前端进度](frontend.md) · [按问题查验](frontend-017.tsv) · [复现与修订过程](frontend-017.md) · [功能覆盖](frontend-017-coverage.md) · [性能数据](frontend-017-performance.md)

## 2027-01-01 · 022 后的独立交付候选

**建议先评估 B，与 A 同基线对照。** 待两组回归结果明确后再评估 C、D。B 可独立构建和回退，仍需联调重放新产品的 503、导航中断和双设备首错。尚未正式收录或放行生产。

|用途|完整提交|本轮变化|
|---|---|---|
|新版前端产品及构建标识|`78e1ad2ef67adb0871dfdf300ec8c2546eba8323`|会话行按完整作用域判断拖动来源，减少取消时的列表更新|
|待答详情修复|`38ecc4950eab6535b32dc677f878af149e02fbf4`|INT-069 的 H091 暂不可核验时撤下旧题与操作，保留正文、普通草稿和待办，支持重新核验|
|最终配对脚本|`f37e089507e249f5744df10a104b04c001972ad5`|INT-092、093 的导航与登录首错报告。含下列既有脚本修订|
|连接脚本及历史映射|`e13c0d848aa100918f12da6f73b232fb936d60a2`|INT-088 的 H079 与 H056 等待，复核五处历史引用|
|额度反例|`a1ffd8c04ed83f25bd7ada6b9162216e0ccb2fd0`|INT-060 新增十一项，未改限频、重试或原时限|

产品 `rust-frontend` 树为 `d5be2cd911687ccd40a167a4845bb2860e73125d`，其 `src` 为 `c761e93beb13ff15c31faaa197c81de116eab236`。测试脚本与交接提交不作产品构建标识。上一轮 `7b4db3e5` 经 `38cb19c2` 合入 [017-rules](https://github.com/wanguo99/codex-rc/commit/8e1e7347c34440738a87baf6ce4a6781f71cebd7)。复核后续主线 `100b6b2e1348b8da89b2a4f709374295dc417a88`，新版已处理 H079 补充提示，未发现需要合并的契约形状变化。保留原合入点。

### B 单文件与 A → B → A

在 Linux x64 干净产品提交核对 Devtool 摘要，执行 `OFFLINE=1 ./devtool build test-integration -b config-origin-backend-rust-frontend --jobs 4`。运行号 `20261231T231928Z-5168c55e5ae44ee6a563a28ff394853f`，前端、后端和整包回执均通过。核验 ELF、帮助和维护入口，两项合成传输、首次安装、HTTPS/WSS、改密、重启和 286 个资源响应通过。

|核验对象|结果|
|---|---|
|B 单文件|48,953,264 字节，SHA-256 为 `f41cb9616a72e82890f124873e91040bdda28581c10b0ed110552439a94f796b`|
|Devtool 前端清单|`17d7153e50059b60a00d3187e2586e6494323c221cfe859a5c880bb1eb416fb8`|
|FE13 公开文件|116 件，摘要 `26a90b295b5c3112c3a7207f6858dc0bddb59867b6b6dde70c16678abd5c5f01`|
|FE13 压缩文件|br、gzip 各 85 件，合并摘要 `78b23277503f27a6ea31f0662e986f6c71f7505bff1cef7aad166e7fd58e0d7c`|

`fe13_lab.py` 独立准备并核验 A 的原版页面 `8e1e7347`、B 的新版页面 `78e1ad2e`，均用 `8e1e7347` 的 Python，后端树 `aca9d05e2eaba0ca718fb2a8beb79e684c3e0a2c`。B 实验目录、浏览器测试目录和 Devtool 的 286 件资源逐文件相同。另用 `fe13_web_switch.py`，同一临时账号和 Chromium 经 HTTPS 依次读取 `index-CbG0RSSP.js`、`index-CdiOPH_5.js`、原入口，设置修订 0、1、2，WSS 流累计 2、4、6。无页面异常、外域请求或私有缓存项。该对照是隔离服务切换，未操作现网。

### 本轮工程与浏览器证据

- INT-069 阶段交互 147、领域 67、认证协调 11、会话列表 311、运行时 60、HTTP 64 项通过。身份预算 16 处、18 个调用或引用。首次恢复回归与构建重叠，13 项因缺少静态目录未能运行，另 4 项通过。构建完成后原入口 17/17。
- 最终产品通过 `typecheck`、`quality:types`、`quality:architecture`、`format:check`、`build`、`quality:budget`。架构检查 418 个源码文件。原 46 项体积预算通过，偏好模块余 19 字节。四对拖动取消到微任务的中位数 50.4 → 14.7 ms。移动帧 P95 仍有波动，详见[性能与体积](frontend-017-performance.md)。
- Chromium 会话选择、排序、手势与导航 28/28。另有操作与归档回执、任务、Goal、终端、连接、上传及额度等 102/102。三核各 39/39，覆盖待答、拒绝、同级请求、拖动、换号及额度。连接诊断各 6/6。按影响范围复核，套件有交叉，未重计上轮整套浏览器结果。
- 用主线 `100b6b2e` Python 源码及本轮 B 的静态文件补验 Chromium。连接 23 项，单端注入 H091 暂不可核验的双端交互 16 项，交付 8 项。最终脚本桌面和模拟触摸双端选择各 6 项、双端交互各 15 项。详见[双端报告与脚本摘要](frontend-017.md)。[清单引用](frontend-017-coverage.md)21,890 处定位完成，功能验收仍按每项证据判断。

### 交给主线、后端和联调

以下依据[增量证据与问题归属](frontend-017-followup.md)和[022 原始验收](https://github.com/wanguo99/codex-rc/blob/5da5857c15554dfb9b195d87e590dcb60093ac9b/docs/acceptance/022/README.md)。022 采用的 `529256d7` 是上轮文档提交，页面为 `5e171cf3`，未覆盖本轮产品。

- **主线与独立联调** 确认 INT-060 的 W20-057 计时点和同代次断线后的判据。原时限仍 4/6，Firefox 桌面与模拟触摸均失败，断线对照为 38,234 / 38,565 ms。HTTP 层仍可能在同一次业务读取中短退避。保留原失败和 29,968 ms 历史首败。
- **主线** 复查 INT-069、070、071 的 Python 状态码与迟到计数，INT-081 的原版正文清退和警报，INT-089、090 的归档损坏组合。两后端和联调另查 INT-086 重复到达和回执未知的提示边界。
- **后端和独立联调** 以新 Rust 候选复验 INT-016、042、091、094、095 的导入、检查点、重启和限流，不沿用旧 D 的结果。新 D 还需配对验证 H091 和 H101。
- **独立联调** 保留 INT-069 六个旧提示等待超时，按新提示核对撤下旧题、只读重查及实际派发。复验 INT-072 首屏样式表，INT-073、078 的原始时序，INT-088 详情与凭据，INT-092、093 首次导航及异常报告。记录 W09-215、W09-212、W10-019 的真实服务通知顺序。
- **外部条件** 未获得独立授权的真实 Android、iOS、系统软键盘、后台冻结和恢复、系统推送、手机弱网和手势、真实 Linux 和 Windows SSH 专项环境。触摸均为模拟。FE357zk 依用户要求暂停，未启动长稳。

## 上一轮交付记录

以下保留旧产品及各历史输入，文中的“当前候选”均指对应轮次。

## 提交联调的固定候选

新版 Web 产品用 `5e171cf3fdb9611659f601d4475c4cf67cd09461`，映射检查用 `244bbb3c01b21b330f041c40e8ca89055fa098f7`。测试脚本固定到 `c40f7d9c8fe3b2f44eca77b6c719810fca4cad15`，含映射、H079 首读和 W09-215 的修订。A 的原版 Web 和两组单文件构建的 Python 取 `8e1e7347c34440738a87baf6ce4a6781f71cebd7`。B 的产品目录树为 `a6aac685021fafb4ce2ef1e84edb63cd836ea989`，源码子树为 `3eab605435693b3deba8244c09dbda1815447cae`。后续主线 `100b6b2e` 只做补充配对。D 用 `b00e167afdefe6ac8872d276bbf262981dcf5495`，不作为 B 的前置条件。

在上一轮候选后又修复了 INT-016、029、040、042、059 的具体缺口。详见[原始现象和增量修订](frontend-017-followup.md)。新旧产品与服务检查分列，避免沿用旧候选的通过数。

**建议先将 B 交给独立联调，与 A 一起进入正式收录评估。** 在已完成的隔离范围内，三项 P1 均有本版复验，尚未确认阻止进入评估的前端 P0/P1。需要保留 INT-060 的原始失败、INT-072 的首屏资源中断、大目录长帧和实机验证缺口。未作正式收录、生产放行或跨分支销号。

### 产品范围与复验责任

- 本轮从 `7b4db3e5` 开始，通过 `38cb19c2` 单向合入 `8e1e7347`。后续四个主线提交核对至 `100b6b2e1348b8da89b2a4f709374295dc417a88`。公共 OpenAPI、事件及 F/W 定义未变，H079 的导入后人工恢复已另做服务配对。主线和后端还需核对 INT-069/070/071/081 的历史行为，独立联调检查 INT-078/080 的请求归属。未合入后端或联调分支。
- [32 项台账](frontend-017.tsv)保留每项的首败、F/W、接口、责任、专项与剩余条件。原始 5 项独立、27 项共同责任中，确认需改产品的有续页截止和重试、Goal 读取错误、账号操作超时提示及偏好并发读取。上传移除、双端更题和 Goal 开工资格保留既有产品实现，分别补验。沿用实现的记录包含首败无法复现和夹具不适用的条目，不能将其统一归类为旧测试错误。
- FE13-I113 按现有规则保留 24 px 步长，Shift 配合左、右、上、下键依次增宽、减宽、减高、增高。FE13-I114 失败时只显示本次失败、保留输入并阻止自动重试。均需由联调按 [017 规则专项](frontend-017.md)复验。
- [24 域复审](frontend-017-coverage.md)核对 1,442 个 F、7,152 个生效 W、8,388 条关联。21,890 个实现引用全部有定位，旧记录中的 2,699 项部分验证、9 项差距未因定位成功而销号。较起点另查实矮窗长回复遮挡、保存后焦点、身份重试、批次锁定、图片占位和附件提示跳动等缺口。新旧 Web 保持独立构建和资源边界。没有按后端语言拆分业务分支。

### 当前候选构建

本地锁定依赖生产构建与 `fe13_lab.py prepare` 的 B 投影 dist 逐文件相同，`verify` 通过。116 个公开文件，Brotli 与 gzip 各 85。公开清单 SHA-256 为 `2231e1bb23e0428dacbce0f17abd368a9c900144ab2a7a360d77afb88ceb4fb6`，压缩清单为 `0774c2e637d26478bd6935787135bb08a442fdecdc6b18204f22c98dff73ca0e`。

相同后端下分别以原版与新版配置运行 Devtool 的 `build test-integration`，均从干净的独立检出构建并核对五份任务回执、快照、公开资源和单文件。首次启动、HTTPS/WSS、改密及重启均通过。

| 组合 | Devtool run | frontendSha256 | 单文件 SHA-256 | HTTPS 响应 |
| --- | --- | --- | --- | ---: |
| A | `20261231T211330Z-c394dabd5aa14a13b605c40cdb277be2` | `0187dac47ce44838d9384d9b130c2b4a660239892ee9c6d21df064e8eefe20bd` | `3ef1ce958137c1492cab38673c6a92a5e791241c751719f207bb96a8359b9029` | 221 |
| B | `20261231T211612Z-89cad92cc18545d5b2da31fdf0876e74` | `554523384ce16c733271dd1cc1dcc69c11b4d54dd31d692470aa91e26a233dcb` | `934bd4dc86fde71b3ee5b3f077a98bd196e648bd3d3b64beeb5d08c9e4c67fb8` | 286 |

用同一临时库、浏览器、用户和设备另做 A → B → A，入口从 `index-CbG0RSSP.js` 到 `index-DJf4oEXR.js` 再回到原入口。设置读回修订 0、1、2，旧资源仍在缓存却未被新页面误用。没有页面错误、外域请求或私有 API 缓存项。真实库未参与。

### 当前候选验证

23 个工程入口均退出 0，另有 `test:matrix`、160 项 FE13 脚本测试、旧版配对、共享登录与终端、操作回执及双端配对探针。列表 311、领域 67、交互 141、身份协调 11、HTTP 64、恢复 17、运行时 60 项通过。未修改预算或等待上限。[性能及资源数据](frontend-017-performance.md)与[覆盖复核](frontend-017-coverage.md)单列。

最后以 `c40f7d9c` 的测试代码复核两份修订脚本的 Node 语法，以及工程格式、类型、架构、列表 311 项、FE13 脚本 160 项、Ruff 与当前映射。均通过。产品源码、公开资源、构建配置及依赖锁与 `5e171cf3` 相同。Python、原版 Web、OpenAPI、事件和统一清单与 `8e1e7347` 相同。

### 三种浏览器与视觉复核

每种内核执行 18 个浏览器入口。所有统计使用 `5e171cf3` 的生产代码。原 FE13 Firefox 第 237 项缺少一行，单独重放 6 次有 1 次同样失败。按 [W09-215 的换绑时序](frontend-017-followup.md)明确扣留新目录、核验旧行撤下、再释放当前标题后，保留 8 秒断言。三核各 3 项定向检查通过，Firefox 再单独复跑 6/6。以下另列整套复跑。

| 入口 | Chromium | Firefox | WebKit |
| --- | ---: | ---: | ---: |
| test:fe13 首次 | 446/446 | 442/443 | 443/443 |
| test:fe13 修订夹具后 | 446/446 | 443/443 | 443/443 |
| test:workspace:domains | 701/701 | 698 通过、3 跳过 | 698 通过、3 跳过 |
| test:operations | 120/120 | 120/120 | 120/120 |
| test:conversation | 60/60 | 60/60 | 60/60 |
| test:tasks | 70/70 | 70/70 | 70/70 |
| test:task-review | 28/28 | 28/28 | 28/28 |
| test:usage | 25/25 | 25/25 | 25/25 |
| test:delta | 16/16 | 16/16 | 16/16 |
| test:review | 34/34 | 34/34 | 34/34 |

其余 9 个入口为 `baseline-ui`、`browser`、`accessibility`、`rail-focus`、`breakpoints`、`landscape`、`settings-accessibility`、`workspace-resources` 和 `workspace-boundaries`。这些脚本均退出 0。各套件有交叉，不合计为互不重复的业务项。Firefox 和 WebKit 的全域第 503、504 项需要直接读取 Service Worker，第 513 项需要 CDP 触摸注入，均已在 Chromium 实测。

按 `test:baseline-ui` 的原始 PNG 对比首轮和本次产品。每版三核各 8 张桌面、12 张触摸模拟。每组的视口、行数、消息数相同，页面横向溢出均为 0。60 对样本中 58 对 RGB 完全相同。Chromium 桌面 1280 × 800 列表有 4 个像素不同，单通道最大相差 6，触摸 390 × 844 列表有 23 个像素不同，单通道最大相差 1。样本不能代表全部交互及实体设备。

### 体积与长测状态

46 项体积预算均通过，非终端非任务原始大小 1,449,365 → 1,442,736 字节，工作台 gzip 182,051 → 182,481 字节，完整产物 3,300,131 → 3,296,931 字节。偏好模块 gzip 仅余 19 字节。桌面与触摸模拟各完成一小时、357 轮切换重连。按要求暂停本版双端长测，最后完整样本为第 508 轮约 86 分钟，未达到两小时。两端未观测到错误订阅或额外写入，GC 后堆仍有增长。各场次与目录长帧见[分版实测](frontend-017-performance.md)。

### 新候选的服务配对

下表按独立脚本场次统计。页面和服务检查分别计数，同一项目复跑只取一场。追加复验只替换首轮失败项，未把首败中的局部通过、重复执行或 P1 加测计入总数。所有 B、D 配对逐份核对公开资源和压缩资源的数量与摘要。

| 输入 | 原始脚本 | 首轮通过场的页面 / 服务检查 | 修订用例后合计 | 页面 / 服务检查 |
| --- | ---: | ---: | ---: | ---: |
| B，Python `8e1e7347` | 33/34 | 544 / 12 | 34/34 | 566 / 12 |
| D，Rust `b00e167a` 调试程序 | 29/30 | 510 / 4 | 30/30 | 526 / 5 |

- B 的 `ssh_forms` 在 W06-004 后误用了旧卡片的状态回包。首败和三次复现均保留。用 `bfc4fb4a` 起的详情夹具验证首个新请求，三次各 22 项通过。D 另过 22 项。
- D 的 `fe11_creation/paths` 仍期望一个空标识。按联调 `8042f7d3` 的过滤断言在隔离副本核对 W10-019，桌面 16 项页面及 1 项服务检查通过，另核对模拟触摸。固定 B 继续用原断言。后续 Python `100b6b2e` 源码另测过滤、导入及恢复，133 项单测、79 项页面和 6 项服务检查与两次合成库升级见[增量复核](frontend-017-followup.md)。没有替换固定版 Python 的单文件。
- B 的三项 P1 以三种内核、桌面和模拟触摸各自运行。INT-008 每场 83 项，INT-009 每场 8 项，INT-044 撤权每场 10 项，合计 18 场全部通过。INT-035 收到回执即刷新、渲染后刷新 12/12。Chromium 桌面首次登录前曾有一次静态资源错误并自动恢复，另做 20 次登录先导有 2 次同类中断，INT-072 原因仍待确认。
- **INT-060 原时限 4/6**。取消导航并切断额度正文后，Chromium 和 WebKit 两种视口通过，Chromium 触摸再跑 3/3。Firefox 两场均在 11 项检查后停于 `F16-011.send`，原 10 秒内未见额度恢复。保留 200 头之后断流的证据。另用 `--observe-reconnect` 测到重读间隔 38,694 和 38,676 ms，均通过 16 项页面及 4 项服务检查。按 [W20-057](../product-inventory/interactions/W20.md#w20-057) 从发起时起至少间隔 30 秒。需独立联调核对断流语义与原断言，断线对照不抵销首败。

### 工作树与清理

开始时从 `7b4db3e5` 快进检查，无本地分叉或应当删除的开发分支、stash 和工作树。远端修剪仅移除已消失的跟踪引用。首次清理前后整个工作树均约 1.1 TiB，56 份旧组件缓存所在目录从 226,410,496 降至 12,288 字节。最终清理单独测量本轮隔离目录，避免把新增的报告和构建混入首次口径。

| 路径范围 | 清理前字节 | 清理后字节 | 减少字节 |
| --- | ---: | ---: | ---: |
| 本轮 `.local/fe017-*` | 92,796,674,048 | 82,494,210,048 | 10,302,464,000 |

清理前整个工作树为 1,265,415,983,104 字节。对 72 份隔离依赖，校验锁文件、目录边界、逐文件内容、链接和使用状态，移除 61 份确认冗余的 `node_modules`。保留其余 11 份、仓库依赖、离线副本、共享浏览器、回执、截图及所有历史证据。清理后重新核对文件与 60 张当前候选基线截图。

## 017 基线与首轮候选 ccd9bafd

以下各节到“独立联调复验顺序”为止，均保留首轮产品与当时测试输入。

| 输入 | Git 提交或目录 |
| --- | --- |
| 初始分支与历史产品 | `7b4db3e5813535fbcc1c5051c3af9742be019591`、`622b30619b1193ba8b018ed0fb907b541629dc52` |
| 产品规则、原版 Web、Python | `8e1e7347c34440738a87baf6ce4a6781f71cebd7`，含 [017-rules] |
| 主线单向合入 | `38cb19c2bda2cf4f4de4ef6b324a93bf102c0510` |
| A、B 共同的 backend 树 | `aca9d05e2eaba0ca718fb2a8beb79e684c3e0a2c` |
| 新版 Web 产品 | `ccd9bafd3ec196a4e1fb6555db15182a5ec62c09` 的 `rust-frontend/` |
| 本次定位与复验脚本 | `16de3677d4dae2ce3bbc9ef6bafa22205b7deb79`。与产品提交的差异限验收定位、测试和文档 |
| D 的 Rust 参考 | `15b1ce44002c1a71281f67bda630b2513491b96c` 的 `rust/`，独立导出 |
| 问题与决策 | [468e1543](https://github.com/wanguo99/codex-rc/tree/468e1543/docs/issues) 仅供查阅 |

前端工作树更新时无分叉。清理前后整个工作树按显示精度均约 1.1 TiB。保留原有约 712 GiB 的 FE13 与 351 GiB 的 FE11 资料、所有在用分支、工作树、依赖和共享浏览器。清除已退出测试进程的 56 份缓存，组件缓存占用 226,410,496 → 12,288 字节。该读数为新一轮测试前的清理结果，后续新构建、隔离环境和浏览器测试另有占用。未更改主线、Rust 后端、独立联调分支、产品版本或线上服务。

## 功能、体验和代码复审

- 017 共 67 项，其中 7 项在基准时已关闭。新版在 60 项未销号问题中承担 32 项，其中独立 5 项、共同 27 项，P1 三项、P2 二十九项。[逐项台账](frontend-017.tsv)保留原始归属、F/W、接口、停止点及观察，右侧给出本分支修改、专项提交、局部结论与复验条件。原判列是 017 当时的判定。
- INT-003 修正排队、首页刷新与续页共享的 12 秒截止和底部重试。INT-028 读取成功只清同一内容的旧读取错误。INT-030 写请求超时提示「请求超时，结果待核对」。INT-044 按暂时不能执行、主动关窗、撤权三类分别验证草稿。其余问题含旧预期、异步时序、未复现与仍有差异的情形，不能按 32 个产品修复统计。
- `7dfd8fa5` 落实两项额外决策。FE13-I113 保留普通方向键移动与 Shift 加方向键调整长宽，每步 24 像素，补测输入保护、尺寸记忆、归焦及边界。FE13-I114 修复旧检查错误与最近保存错误同时出现，冲突后保留输入，版本变化后要求确认，无自动重复提交。
- [24 个交互域](frontend-017-coverage.md)按 1,442 个 F、7,152 个有效 W 和 8,388 条关联复核。21,890 处源码引用均已定位。保留历史部分验证、九项原差距的后续抽样及无直接 W 的独立功能证据。最新规则还涉及身份重试、无效模型、归档批次不可核实及保存后的焦点。导入、持久化和后端拒绝需要双方服务端证据。
- 桌面与触摸视口发现折叠审批挡住执行记录和回到底部按钮，避让后另发现矮窗的长回复进度条没有可拖动高度。分别按 `afab5920`、`9e2d8e9e` 修正。`5f95f0e6` 恢复普通窗口两按钮右对齐，并解决矮窗百分比截获按钮边缘点击。`ccd9bafd` 修正双列 99+ 未读裁切，合并重复方向键与百分比处理。三核共 60 张最终截图无页面横向溢出。保留[修正前](../images/frontend-017/before.png)和[修正后](../images/frontend-017/after.png)的同场景对照。
- 删除两处无引用的 `--shadow-card`，用户资料改用共用弹窗，去掉不需要补读时间的观察器。配合构建插件复用高频属性键。未发现可安全删除的正式兼容分支。保留部署校验、短时恢复、设备 WSS、终端子协议、各自的历史定位与阅读状态。未引入原版页面依赖或按后端语言选择行为。大工作台的状态清退顺序和事件回调异常仍是维护重点。
- [性能与体积](frontend-017-performance.md)保留全部 46 项预算。非终端非任务原始大小 1,449,365 → 1,442,043 字节，工作台 gzip 182,051 → 182,440 字节，完整产物 3,300,131 → 3,295,822 字节。2,000 行目录拖动有单场 P95 146.9 ms，交替对照无法稳定归因到本轮样式。大目录长帧仍需关注。

## 独立构建与切换

两份独立检出均先核对仓库 Devtool 的 SHA-256。A 在主线提交使用 `config-origin-backend-origin-frontend`，B 在产品提交使用 `config-origin-backend-rust-frontend`。执行 `./devtool build test-integration -b "$profile" --jobs 4`。两份构建记录均为干净检出，前端与后端回执中的 Web 摘要相同。

| 组合 | Devtool run | frontendSha256 | 整包结果 |
| --- | --- | --- | --- |
| A | `20261231T192717Z-334e0f363edd4ff7b7b8ae558b84c4e9` | `0187dac47ce44838d9384d9b130c2b4a660239892ee9c6d21df064e8eefe20bd` | 221 个 HTTPS 响应，首次启动、HTTPS/WSS、修改密码和重启通过 |
| B | `20261231T193025Z-af79ac4932914d19998e3ddc7c6a5b51` | `faffb69fb2cd5f76ae1c220fb4e62964f173b7c5a67b71af2c40e4be9962472a` | 286 个 HTTPS 响应，同项通过 |

对应的单文件 SHA-256 分别为 A `3ef1ce958137c1492cab38673c6a92a5e791241c751719f207bb96a8359b9029`、B `7f3e78e5bf857994038c6077881a79aafd5f357d993522e325fd61a85205a200`。

另用 `fe13_lab.py prepare` 和 `verify` 单独装配 A、B。B 的独立生产构建与投影 dist 逐文件比较没有差异。B、D 取自同一份投影，116 个公开文件、85 份 Brotli 和 85 份 gzip。公开清单 SHA-256 为 `35274b1016706307243f3c440827b98777b5f65598d8eb41af8533872279c624`，压缩清单为 `1abd76a9c02741ea62d04438c45cfb69315aaba3e6851f83cf31f70ad2daff73`。清单按公开路径及内容计算，和 Devtool 回执的树摘要分开比对。

以当前脚本 `fe13_web_switch.py` 再测同一临时库与浏览器，原版 `index-CbG0RSSP.js` → 新版 `index-C-n7W4yA.js` → 原版原入口。三次读回修订依次 0、1、2，落盘为 1、2、2。单次登录，用户与设备一致，设置保留，无外域请求、页面异常或 API 缓存。旧静态文件仍在缓存，页面未误用旧脚本。这是服务换包与回退验证，未验证正式安装器、真实旧库迁移或故障恢复演练。

## Rust 服务边界

在独立目录用 Rust 参考提交的 `scripts/verify-rust-container.sh --dist` 传入 B 的完整产物，容器内执行 `cargo build --locked`。核对镜像 ID 及工具锁，调试二进制 SHA-256 为 `02632b5549cd28b46877582d3f3245eadc0bd627b02e15cb68fca878a7680ed5`，静态依赖的 286 个相对路径与 B 一致。通过 `--rust-binary` 运行，按实际 HTTPS 交付资源查验摘要。首轮将新版前端锁用作构建镜像校验输入被拒，之后使用镜像对应的原始工具锁并单独提供 B 资源，未改工具摘要。首轮运行环境将系统 SSH 公钥文件的所有者映射为 nobody，启动核验拒绝。保持信任检查并在保留实际文件属主的环境用临时 HOME、合成目标、回环服务复验。D 为调试构建的专项证据。

- D 早期三项失败中，旧计划题要求缺少上报 ID，旧排序题要求 H114 返回 405，旧工作线程题要求历史安装路径 404。保留这三项原观察。当前计划入口用 `fe13_plan_pair`，排序使用 017 的 `current_order` 校验脚本，工作线程在 `65c9d29b` 统一按 W24-351 的注册和缓存正向要求核验。
- **INT-037 有实际差异。** 在 `9e2d8e9e` 原脚本要求 H114 拒绝，停在 W09-211.blocked。对 `9e2d8e9e`、`5f95f0e6` 和最终 `ccd9bafd` 均另跑现行正向条件。按 `468e1543:integration/current_order.py` 的 `ranks-temporary` 校验两个脚本摘要并在独立副本选择现行成功条件。D 实际完成 W09-209、211、098，随后在等待首次原生账号确认后的偏好读取时超时，未到 W09-212。下表另列的 `ranks-retired` 诊断确认 D 返回 `codex_account_changed` 并清退旧代次，未写回临时选择。B 的同代次可写偏好回读与临时排序清退 W09-212 通过。D 的诊断未满足保留连接的规则。未修改前端生产路径。
- Rust 参考提交中的 OpenAPI 快照与主线对工程目录版本相关字段的声明仍有差异。使用主线类型。两端合成上传可用，仍应在独立联调检验 H086、H101 目录变更与拒绝。INT-016 的导入证明、INT-042 的损坏样本需对应后端及迁移环境。不能依靠 UI 证明其服务端策略。

## B 组业务与优先级

三项 P1 使用 `ccd9bafd` 实际构建、主线 Python 与临时注册表。每题在 Chromium、Firefox、WebKit 各跑桌面和触摸模拟，18 份报告均命中固定公开资源清单。各场检查含重复步骤，不按断言数计独立功能。

| 问题 | 入口 | 场次 | 每场检查 | 复验重点 |
| --- | --- | ---: | ---: | --- |
| INT-008 | `fe11_uploads_pair.py` | 6/6 | 83 | 合成 SFTP、合法目录与根目录、普通附件和上传中移除、写入与取消、主动重试 |
| INT-009 | `fe11_pending_pair.py --case delivery` | 6/6 | 8 | 同键新修订可读可关闭，未重放旧值。另一题的排队答复仅交付一次 |
| INT-044 | `fe13_goal_scope_pair.py --case revoke` | 6/6 | 10 | 同一浏览器的另一目标同号会话仍可用，撤权后清退窗口、草稿和历史定位。临时资格、主动关窗和换号由 `access-boundaries.test.mjs` 整页模拟 API 验证 |

首轮 B 未发现仍可稳定复现并阻止进入收录评估的前端 P0/P1。此结论限于合成目标及现有验证。历史 I080 的目录保护与 I084 的终端边界见[复审记录](frontend-017-coverage.md)。INT-008、009 的首败缺逐项轨迹，不能推断历史环境发生的完整原因。独立联调应按固定候选重新检查 32 项和 I113、I114。

## 固定产物的专项检查

Chromium 合成目标，使用 `scripts/frontend_acceptance/` 下的对应 `*_pair.py`。表中斜线后为用例或触摸视口。`/touch` 表示传入 `--narrow`，其余按脚本默认视口。`runtime` 同时检查 1360×840 和 390×844，`ssh_forms` 同时检查鼠标和模拟触摸。B 首轮 33/34，触摸分页在首项之后停止。下表 B 的触摸分页使用修订脚本的六项复验，其余沿用同包首轮，合计 34 场、566 次检查。D 共 30 场、526 次检查。另外六场 Rust 调试构建复核共 163 次检查，与表内有重复。每份均核对公开与压缩文件计数、清单摘要及检查记录。数字为该次返回的检查数，包含共用页面守卫。空格用破折号表示本组未在此批执行。D 的临时排序仅复核清退现象。

| 脚本和用例 | B | D |
| --- | ---: | ---: |
| `worker` | 40 | 40 |
| `catalog_scan` | 15 | 15 |
| `catalog_scan/touch` | 8 | 8 |
| `fe11_activity/history` | 55 | 55 |
| `fe11_clients` | 15 | 15 |
| `fe11_creation/directories` | 8 | 8 |
| `fe11_creation/paths` | 16 | 16 |
| `fe11_creation/receipts` | 7 | 7 |
| `fe11_pending/delivery` | 8 | 8 |
| `fe11_uploads` | 83 | 83 |
| `fe13_account_change` | 5 | 5 |
| `fe13_blank/immediate` | 14 | — |
| `fe13_goal_scope/revoke/touch` | 10 | — |
| `fe13_lifecycle/rejected` | 14 | — |
| `fe13_paging` | 6 | 6 |
| `fe13_paging/touch` | 6 | 6 |
| `fe13_plan/limits` | 32 | 32 |
| `fe13_plan/report` | 8 | 8 |
| `fe13_plan/stages` | 13 | 13 |
| `fe13_plan/timeout` | 9 | 9 |
| `fe13_plan_keyboard` | 14 | 14 |
| `fe13_plan_restore` | 6 | 6 |
| `fe13_plan_restore/touch` | 6 | 6 |
| `fe13_preference` | 10 | 10 |
| `fe13_prompt/touch` | 6 | 6 |
| `fe13_upload_expiry` | 2 | 2 |
| `goal_usage` | 10 | 10 |
| `interaction_answers` | 35 | 35 |
| `plan_return/immediate` | 9 | 9 |
| `prompts` | 20 | 20 |
| `runtime` | 46 | 46 |
| `ssh_forms` | 22 | 22 |
| `temporary_order` | 6 | 6（清退诊断） |
| `windows_copy/touch` | 2 | — |

## 首败及复验

- `9e2d8e9e` 的 FE13 首轮 Chromium 443/443，Firefox 440/440，WebKit 439/440。WebKit 第 24 项的启动目录刷新提前消耗了身份模拟响应。`5a313d36` 隔离此通知再测原包，Firefox、WebKit 各 440/440。Chromium 第 57 项在改密登录后等「项目 A」首次出现超过 6 秒，442/443，尚未执行终端断言。同一时限原题 3/3，邻近三文件 36/36，全套再跑 443/443，首次超时未定因。
- 随后工作台第 383 项检查普通桌面长回复时暴露两按钮右缘差异。对齐后增加端点实点、最大数字及最窄分列，详见[复现与坐标测量](frontend-017-coverage.md)。此前样本未覆盖相应条件，重新固定产品并对受影响路径复验。
- INT-035 / INT-060 的中间版本、原时限失败、独立的断线对照与新增分段观测见[导航复验](frontend-017.md)。这些记录不与最终产品混算。
- `ccd9bafd` 首轮 Chromium FE13 第 30 项等目录响应超时，444/445。原请求缺事件标记。同一产品在隔离测试重现较早的控制读取被取消而新读取成功，按页面收到目标修订绑定第一笔回执。修订见 `4740b4d4`，三核各 30/30，保留缺失、错序回执和原超时。
- INT-003 的 B 触摸初次停在 FE13.paging.late。出现启动刷新与首笔续读交错时，旧脚本拿到了过早的首页游标。`16de3677` 将参考锁定在派发前同目标的最后一份有效首页。即使返回 200，错误旧游标也会失败。固定产物复测 B、D 各三核两视口，共 12/12，时限未放宽。
- INT-035 在 `ccd9bafd` 立即刷新和显示后刷新共 12/12。INT-060 原组合为 3/6，保留 Chromium 触摸和 Firefox 两场失败。Chromium 触摸登录完成时已有两次文档安装，取消期间无新安装。Firefox 原 10 秒内无第二次额度请求，另测断线恢复为 38,833 和 38,871 ms。独立联调需保留两类观察，核定导航条件与额度最短刷新间隔，不能用断线结果替代。

## 工程验证

`ccd9bafd` 的独立源码副本使用锁定依赖，设置完整产品提交为构建标识。除 Devtool 两组整包外，`npm run build` 与 B 投影的 dist 完全一致。以下 22 个 npm 入口返回成功。另过 `test:build-dependencies`。第 24 个入口 `test:matrix` 依赖 Git 历史。此前归档目录执行时缺少历史锁文件，本次在完整工作树重放冻结 FE11/12 矩阵通过。

- `format:check`、`typecheck`、`quality:types`、`quality:architecture`、`quality:budget`。
- `test:domain` 67、`test:session-list` 307、`test:interactions` 141、`test:auth-coordinator` 11、`test:http` 64、`test:recovery` 17、`test:runtime` 60。身份预算 `test:auth-inventory` 为 16 处 18 项。
- `test:assets` 12、`test:fixture-assets`、`test:performance-limits` 8、`test:timeline`、`test:auth-baseline`、`quality:performance`、`test:interaction-performance`、`test:interaction-latency`、`test:catalog-pressure`。

Python 的 `pair_legacy.py`、`test-shared-login.py --terminal`、`probe-browser-receipts.py` 6 项和 `pair_probe.py --frontend rust-frontend` 4 项通过，包含合成 SSH PTY 回显、重开和服务端退出。内存终端另测选择、粘贴顺序、替换及触摸键盘。键盘题初跑桌面遇到脚本要求触摸的断言，按 `--simulation --narrow` 执行通过。服务端 `test_plan_history` 9 项包含冷重启。历史清单与原窗清理用当前的 `fe13_plan_restore_pair`。服务重启与合成原生卸载来自两套独立夹具。

补充的脚本检查通过 OBS03 5 项、FE13 160 项与提示词读写约束 2 项。修改的 Python 文件通过 Ruff 与格式检查，修改的 JavaScript 验收脚本通过 Node 语法检查。复验未改变产品版本、构建预算和原始时限。

### 三核浏览器测试

从 `ccd9bafd` 各导出独立副本，沿用同一 dist 和预算图。设置 `PLAYWRIGHT_BROWSER` 分别执行下列 18 个 npm 入口。`test:fe13` 另用 `4740b4d4` 脚本复跑，产品相同，补一题。斜线前为通过数，斜线后为该套件枚举总数。相同脚本会跨入口重复，不累加成独立功能数。

| 入口 | Chromium | Firefox | WebKit |
| --- | ---: | ---: | ---: |
| test:fe13 首轮 | 444/445 | 442/442 | 442/442 |
| test:fe13 修订后 | 446/446 | 443/443 | 443/443 |
| test:workspace:domains | 698/698 | 695/698 | 695/698 |
| test:operations | 118/118 | 118/118 | 118/118 |
| test:conversation | 60/60 | 60/60 | 60/60 |
| test:tasks | 70/70 | 70/70 | 70/70 |
| test:task-review | 28/28 | 28/28 | 28/28 |
| test:usage | 25/25 | 25/25 | 25/25 |
| test:delta | 16/16 | 16/16 | 16/16 |
| test:review | 34/34 | 34/34 | 34/34 |
| test:baseline-ui | 20 张 | 20 张 | 20 张 |
| test:browser | 通过 | 通过 | 通过 |
| test:accessibility | 通过 | 通过 | 通过 |
| test:rail-focus | 通过 | 通过 | 通过 |
| test:breakpoints | 通过 | 通过 | 通过 |
| test:landscape | 通过 | 通过 | 通过 |
| test:settings-accessibility | 通过 | 通过 | 通过 |
| test:workspace-resources | 通过 | 通过 | 通过 |
| test:workspace-boundaries | 通过 | 通过 | 通过 |

Firefox 和 WebKit 全域套件各跳过第 502、503、512 项，前两项复用从 `/central/` 与 `/central/login` 进入的通知工作台，夹具需要直接获取运行中的 Service Worker。后一项从头像滑动、返回后长按文字排序，需要 CDP 触摸注入。三项均在 Chromium 运行。三核都实际通过了第 383 项的长回复对齐与跳转。FE13 修订后的三组均无跳过、无取消。

## 独立联调复验顺序

1. 按本文开头的固定候选分别检出 A 和 B，先核对后端树、产品提交和依赖锁。再以两套原配置独立构建。B 产品只取 `5e171cf3`，不要用更新后的交接提交号充当产品构建标识。验证压缩与公开摘要，保留原版回退输入。
2. 使用含完整 Git 历史的 `c40f7d9c` 执行[定位检查](frontend-017-coverage.md)。以 `.venv/bin/python -B scripts/frontend_acceptance/fe13_lab.py --lab .local/fe017-recheck-5e171cf3 prepare --frontend rust --commit 5e171cf3fdb9611659f601d4475c4cf67cd09461` 装配 B。目录必须是仓库 `.local/` 内的未用路径。保留同一个 `--lab` 参数，用 `verify` 代替 `prepare` 及其后参数复核投影。在测试副本使用 `c40f7d9c` 的脚本和夹具，特别是 `ssh_detail.mjs` 与换号排序用例。分页脚本与终端夹具产品提交内已有。复用经核对的 dist。不要在原投影上覆盖文件。
3. 优先重测三项 P1、W12 矮窗与长回复、W23 撤权和换代、续页超时、工作计划键盘和自动更新错误。INT-060 保留 `fe13_blank_pair.py --case immediate --cancel-reload --cut-limits-body --reload-ms 950` 的原判及分段计数，另测 `--observe-reconnect`。触摸模拟另加 `--narrow`。
4. D 的构建独立传入同一 B 资源。在独立副本按 `8042f7d3` 使用 `ranks-temporary` 正向断言。`directory_018.py` 主入口只接受冻结的 018/019 输入。对新 Python 与 Rust，在独立测试副本按其 `install`、`assess` 规则复核过滤后的模型。另在缺证导入路径检查列表和详情。交接记录里的专项没有改变统一清单的状态。

## 复验边界与剩余工作

- Linux x64 上的 B 可独立测试。SSH、SFTP 和 Windows 注册指引使用合成宿主和固定测试身份，未访问真实 Linux/Windows 账号、共享后台、真实终端和现有 Codex 会话。永久删除只使用模拟场景。终端接入和跨端审批仍须在正式验收授权的隔离目标中独立核验。
- Chromium、Firefox、WebKit 使用自动化桌面和触摸视口。软键盘、系统配色、可见性、安全区和通知使用模拟事件。未做 Android、iOS 实机、系统软键盘、系统后台冻结、真实推送和弱网专项。长回复滑动的浏览器触摸注入与真实触摸须分开。真实设备没有通过记录。
- Windows 和 Apple Silicon 服务端不在本轮范围。未运行正式安装器升级、历史用户库迁移、生产回退或真实运维验收。未修改正式版本号、统一清单、端口或 7002 部署。
- 独立联调先以所列 A、B 复核，再在 Rust 方面可用时分别复验 C、D。本分支未构建新 C 的整套验收。B 和 D 均需复核未销号项，特别保留 INT-060 的原始时限。最终跨分支关闭以独立联调的台账为准。
