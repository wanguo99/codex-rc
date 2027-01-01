# IT500 · 017 决策实施核查

按[原决定和验收边界](recheck-rules.tsv)逐行对照[提交、原报与复验依据](recheck.tsv)。主线映射来自 8e1e7347，019～023 主线输入为 100b6b2e。表中的批次只证明对应组及输入。后续修订不能倒填原结果。交叉问题参见[新增台账](018-new.tsv)。

|决定|已有依据|未达到或待补|
|---|---|---|
|INT-016|[021 B/D](../acceptance/021/import.md)缺证保持离线、提示、人工重连及重启恢复。[023 D](../acceptance/023/import.md)原21个输入通过|补 C、两版提示、所有者与绑定、回退。保留第五次超时，[限额反例](../acceptance/023/import-delta.md)没有直接取得 429|
|INT-037|[019 服务](../acceptance/019/service.md)首次确认专项恢复，[023 D](../acceptance/023/import.md)换号未继承授权|INT-071 的 Python H029 交错仍有旧计数，独立核临时排序、偏好清退及正式回读|
|INT-044|[018 C/D](../acceptance/018/goal.md)重接和撤权，[022 B](../acceptance/022/plan.md)失去开工资格与撤权分测|编辑器中直接注销、真实重新授权和两种创建路径待补。首轮未执行项单列|
|INT-003|[020 B/D](../acceptance/020/README.md)续页、超时、重试、清错及先导共24项通过|[019 A](../acceptance/019/scroll.md)重试后无新手势续读，另追 INT-077，C 须独立查明|
|INT-028|[019 四组](../acceptance/019/web.md)重读后旧读取错误消失|A/C 仍有预检警告。补跨作用域、迟到输入及真实执行失败保留|
|INT-030|[019 A/C](../acceptance/019/web.md)各七种截止与三种普通断网区分，保留主动重提|补服务端已收到操作且客户端超时的无重复写入验证|
|INT-031|[019 A/C](../acceptance/019/web.md)缺字段、429 和明确匿名分查，无写重放|补真实限流及重复联网后单次重读，不外推到未跑组合|
|INT-036|[019 四组](../acceptance/019/service.md)过滤和显示回退，[023 D](../acceptance/023/service-delta.md)仍提前拒绝|INT-099 需按有效可见项计数，补 C/D 两入口的499、500和回环|
|INT-042|[022 四组](../acceptance/022/integrity.md)旧损坏样本拒绝，[023 D](../acceptance/023/restart.md)非法待确认启动后仍拒绝|INT-089、090 对 A/B 的非法待确认与空白设备仍开放，核实合法未知状态不被清退|
|INT-019|[018 A](../acceptance/018/focus.md)原按钮有效可回焦，主动移焦未被抢回|每核15个旧失败中14个原控件已移除，余下 W03-128.short 已回焦，[两批均在屏外](../acceptance/023/rail-hit.md)|
|INT-020|[018 A](../acceptance/018/focus.md)键盘保存三次各一笔 H016，修订生效但焦点留在 body|[019 A 六项通过](../acceptance/023/rail-hit.md)，补按钮重建、失败和其他内核|
|FE13-I113|023 前端 f37e0895 的 PlanWindow.vue 第89～109行实现 Home、方向移动、Shift 调整及24像素步长|[三核专项通过](../acceptance/023/fe13-review.md)，原生下拉弹窗未验|
|FE13-I114|7dfd8fa5 已包含在 023 前端，UpdatePolicy.vue 第31～43、136行按修订判过期，提交前撤成功提示|[即时反馈和换版符合](../acceptance/023/fe13-review.md)，H006 在途重现旧错误，另记 INT-104|

## IT518 · 三项交付决定

- S1 原版继续作为在用和回退入口。[A/B 对照](../acceptance/018/frontend-assessment.md)与原版问题继续保留，尤其是 INT-028、060、077、081。新版本通过的输入不能抵扣回退风险。
- S2 [A/B](../acceptance/018/frontend-assessment.md)先独立评估，再做 [C/D](../acceptance/018/rust-assessment.md)。023 仅 B/D 定向。两阶段均仍缺同候选完整复验。
- S3 [018 工程](../acceptance/018/engineering.md)及[打包](../acceptance/018/package.md)只覆盖现有 Linux x64 条件。真实 Linux 与 Windows SSH 目标尚缺，Windows、Apple Silicon 服务端另立专项。

追加决定另看 [019](019-decisions.md) 和 [023](023-decisions.md)。INT-069、070 及 INT-060、100 已有决定，待整改及同批验证。核查范围内未发现需要重复裁决的规则。
