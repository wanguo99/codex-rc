# 源码覆盖与遗漏检查

<a id="int-054-preflight"></a>

## INT-054 · 610d865a

[增量表](../exports/source-delta.csv)新增 1 份文件的对象和摘要。区分上传确认前的普通刷新与点击后的逐件复核，补记 H086 的直接读取和目录版本签发。 [专项核对](verification.md#int-054-preflight)仅覆盖本次修改。

<a id="int-048"></a>

## INT-048 · c2b71612

[增量表](../exports/source-delta.csv)新增 4 份文件的对象和摘要。重新接入后退出 Plan 遇到目标冲突时，延迟的旧目录不能清空本次目标草稿。 [专项核对](verification.md#int-048)仅覆盖本次修改。

<a id="int-054-budget"></a>

## INT-054 · bbe2dd90

[增量表](../exports/source-delta.csv)新增 2 份文件的对象和摘要。核对原版上传目录复核及确认界面的体积增量，按实测调整合计预算，保留单块上限。 [专项核对](verification.md#int-054-budget)仅覆盖本次修改。

<a id="int-006"></a>

## INT-006 · 098a0445

[增量表](../exports/source-delta.csv)新增 3 份文件的对象和摘要。常用提示词的保存回执只收起仍未改变的原编辑，继续输入时保留文字和焦点。 [专项核对](verification.md#int-006)仅覆盖本次修改。

<a id="int-054"></a>

## INT-054 · a8653eed

[增量表](../exports/source-delta.csv)新增 6 份文件的对象和摘要。页面已经观察到的工作目录变化立即使旧选件失效，每件写前复读控制快照。 [专项核对](verification.md#int-054)仅覆盖本次修改。

<a id="int-055"></a>

## INT-055 · 909da767

[增量表](../exports/source-delta.csv)新增 22 份文件的对象和摘要。工程上传使用选件时的目录版本，服务拒绝失效条件并核对发布结果。 [专项核对](verification.md#int-055)仅覆盖本次修改。

## d8721926 构建工具

[增量表](../exports/source-delta.csv)新增 10 份文件的对象与摘要，覆盖工具、工作流、快照、联调和验证记录。[F24-094](../features/F24.md#f24-094) 的调用和检查位置未移动。

## a7006493 联调夹具

[增量表](../exports/source-delta.csv)加入 5 份文件的对象与摘要。[F24-094](../features/F24.md#f24-094)补充联调准备和两项回归定位。[位置对照](../sources/relocations.jsonl)补充 1 处移动位置。

## db5371f1 托管 CI

[增量表](../exports/source-delta.csv)加入 CI 工作流、工作流回归和构建进度三份文件的对象与摘要。[F24-103](../features/F24.md#f24-103)记录宿主条件和检查位置。原测试的定位不变。

## eeeaea9b 构建框架

本轮登记 40 笔提交、177 条文件版本，涉及 84 个路径。另在删除提交中列出 4 个移除的路径，删除后没有新的文件对象。按[提交与文件](../sources/delta.jsonl)或[表格](../exports/source-delta.csv)回查 Git 对象、字节数、摘要、用途与直接引用。移除的 `Makefile`、`scripts/build-update.sh`、`scripts/container-build.sh`、`scripts/container-job.sh` 在[提交记录](../changes/main-commits.jsonl)中标明，旧证据仍按原提交读取。

[位置对照](../sources/relocations.jsonl)为共用的浏览器与传输夹具、平台探针及单文件检查补充 188 个区间。未修改的场景保留原始提交及结论。新配置和专用脚本的使用范围见[专项核对](verification.md#build-framework)。

## 6cf115d1 手机交互浮窗和偏好读取

[增量文件](../sources/delta.jsonl)和[表格](../exports/source-delta.csv)补充本次 17 个文件的来源和用途。前端位置与等待策略、后端身份核对与慢读计时分别列出，[验证范围](verification.md#mobile-preferences)只覆盖实际检查的场景。

## d2da14d9 及此前五次产品变更

[增量文件](../sources/delta.jsonl)和[表格](../exports/source-delta.csv)按提交与路径列出本次 58 条记录，共 34 个文件。每条记录包含 Git 对象、字节数与 SHA256。直接引用说明改动所涉及的功能或交互，具体验收条件见[逐次核对](verification.md#plan-delta)。同一路径在多次提交中修改时分别保留，各版本的行号不能互换。

## ee625a36 变更文件

此前 [增量文件与摘要](../sources/delta.jsonl)（[CSV](../exports/source-delta.csv)）覆盖两次产品提交的 37 个变更文件。参见[左滑与按钮控件](../contracts/chat-controls.jsonl)、[阶段排序控件](../contracts/plan-order.jsonl)与[旧位置](../changes/prior-pointers.jsonl)。未对现版本重新生成全量控件探针或逐行扫描。以下是 `014c2f5e` 的固定全量审计。

[清单首页](../README.md) · [文件索引](../exports/source-files.csv) · [事件绑定](../exports/web-bindings.csv) · [计数底稿](../sources/totals.json) · [运行结果](verification.md)

核对提交为 `014c2f5eda702034bb99d0baa256d1490f14c9c3`。范围是该提交 Git 树中的全部 746 份文件，含配置、脚本、资料、工具和测试。当前新增的清单文档在范围之外。计数以静态位置为单位，一个控件可以产生多个位置，同一行也可以有多个不同的调用。

## 从文件到功能

| 检查项 | 结果 |
|---|---:|
| 有提取单元的文件 | 676 |
| 按文件用途归类的资料、资产与辅助文件 | 70 |
| 调用、定义、模板、数据与其他单元 | 124,346 |
| 有功能编号的单元 | 107,552 |
| 有单独用途说明的单元 | 16,794 |
| 未说明用途 | 0 |
| 前端文件与连续职责分段 | 332 份，1,284 段 |
| 生效交互在分段索引中的记录 | 7,144 |
| 功能有直接检查定位 | 1,338 |
| 功能未登记直接检查定位 | 102 |

先核对各 F 的实现、依赖和验收，再核对 W 所在的触发、控制与服务路径。只有分支专项检查的位置按提交区分。没有直接检查定位的功能保留验收要求，不能从共用测试推断验证通过。测试声明共 1,457 处，静态断言 11,019 处。同一声明可能展开多项，重复运行另计。

1. 用固定 Git 对象还原白名单，复用后端分支的 Python AST、TypeScript 和 Vue 扫描器。以路径、移动后的行号、单元类型及符号信息复核旧分配。改写行依照变更和调用语义重新归类。公共代码可保留多个功能。
2. 前端用独立 Vue 编译器索引复查。全部模板与页面有 638 处操作节点，含 1 处页面自身入口、637 处 Vue 原生入口。另有 121 处组件转发节点和 182 处状态节点。624 处直接绑定加 212 处转发绑定等于 836 处事件与双向绑定。另一份全前端扫描统计 933 处控件、143 处网络操作，口径含框架标签和非模板文件。运行观察以原生入口为单位。
3. 重新以独立校验器直接读取 Git 对象。对 Python 使用独立 AST 遍历，对模板标签和事件用文本扫描，对测试登记用声明匹配。另用前端索引逐行比较 Vue 绑定数。共比对 43,084 个标记，集中在 34,051 个文件、行号及类别组合中，差集为零。

| 独立核对类别 | 数量 |
|---|---:|
| Python 函数、类及测试定义 | 3,739 |
| Python 调用及断言 | 36,936 |
| Python 匿名函数 | 309 |
| 参数、命令和子命令登记 | 113 |
| 数据库迁移编号 | 25 |
| Vue 事件和双向绑定 | 836 |
| 独立表达式识别的原生标签子集 | 677 |
| 前端测试直接声明 | 449 |

## 服务、协议和数据

从装饰器和静态挂载反查 [125 个入口](../contracts/interfaces.jsonl)。114 个 v2 HTTP 操作与 OpenAPI 方法路径一一对应，另有 8 个公共页面或资源、两条 WebSocket、一个静态挂载。Rust 单独扩展另列。扫描器的 126 个 route 单元包括打包探针自己的两条模拟路由，静态挂载由独立校验器提取。两种统计可复算到同一个生产路由集合。

[消息及控制](../contracts/websocket.jsonl)按通道与方向列 66 条，含握手、关闭和错误处理。[原生协议](../contracts/protocol.jsonl)列 76 条，包括探测和仅声明的能力。反向索引标出 270 处 RPC 相关出现点、104 处 SQL 结构、37 处浏览器存储、61 处工作线程或移交和 931 处生命周期或异步挂接。权限、重连、超时和回滚按相关 F 的前置条件与失败要求验收。个人库 plan_preferences 与[主库迁移](../contracts/migrations.jsonl)分别检查。

## 排除和修订

| 用途 | 单元数 |
|---|---:|
| 专用 | 58 |
| 文档 | 7 |
| 测试辅助 | 8515 |
| 辅助 | 8214 |

[文件级排除](../sources/no-units.jsonl)解释没有结构化单元的每份材料。另见[历史、测试与类型辅助区间](../sources/exclusions.jsonl)。旧本机通道和旧工单表仅作历史核对。测试模拟受控目标、构造匿名请求或预置故障，均无独立生产入口。辅助区间保留原始位置，以便发现新的业务调用。

- [62 处跨层差异](../changes/site-review.jsonl)逐项比对源码职责与界面操作。复核后[调整 44 条关联](../changes/link-review.jsonl)。24 个事件在两套职责中有了共同业务编号。其余 38 个保留不同职责并列说明，例如子页面上报失效和顶层撤回工作台，不把同一行的所有动作互相合并。
- [四条跨行指针](../changes/expanded.jsonl)补齐待核准申请取消与三种凭据复制。八处旧位置撤下，新的工作区处理、确认层和超时常量都可在[移动记录](../sources/relocations.jsonl)的 replacement 中找到。
- [待核对边界](../mappings/review.jsonl)保留实际外部服务、触屏焦点和异步时序等问题。全部可识别记录已有归属，仍可能存在静态分析无法展开的运行组合，尤其是原生环境、外部提供方和真实设备差异。

## 反查格式

[文件表](../sources/files.jsonl)的 groups 按归属和单元类型合并，lines 记录起始行，波浪号连接连续行，逗号分开区间，total 保留同一行多次出现的次数。[用途表](../sources/attribution.jsonl)的 A 编号仅用于本次反查，按 features 或 reason 解析。[符号和入口](../sources/landmarks.jsonl)的 sites 各列依次为起始行、终止行、类别、用途号、可公开的符号或标签。未标注名称时直接按区间定位。

[Web 分段](../sources/web-sections.jsonl)连续覆盖前端各文件。图标二进制按一个资产处理。interactions 记录区段内可追踪的行为，空数组表示该区段只有配置、样式或辅助用途。[节点表](../sources/web-sites.jsonl)按组件与行号识别原生、状态及转发节点。refs 表明源区间相交，可能包含相邻操作。选择具体开发任务应以[正式业务映射](../mappings/interaction-feature.jsonl)为准。
