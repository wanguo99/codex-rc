# 018 A 原版导航和设置焦点复验

2027-01-01 · [候选来源](../../../integration/batches/018.json) · [A 装配回执](matrix.json) · [010 原始失败](../010/performance.md#视口与焦点) · [确认规则](../../issues/017-decisions.md#第三组键盘与焦点) · [逐项证据](focus.jsonl)

**INT-020 的键盘保存回焦在原版页面仍失败。INT-019 的原统计混合了控件替换、返回焦点和可操作性，不能按 15 项回焦缺陷交接。** 两项均保留未关闭。请主线复查下列具体入口。

## 既有证据边界

[ui.json](ui.json) 中 `ui-focus` 使用 B。A 的 `ui-shared` 单独运行 `accessible-controls.mjs` 和 `interactions-settings.mjs` 时各有一项文件加载成功，两者只导出函数，没有调用对应的浏览器检查（INT-085）。不能拿这些 TAP 数作为回焦证据。

A 工程在线复验的私有日志 `registry-A.log`（SHA-256 `998914c34384dfa1633af757f4ca24aadb289bbaf40e609a42d7dca724a669ca`）第 1346～1361 行记录了 `test:accessibility` 和 `Verified panelApprovalFocus`。[原版调用入口](https://github.com/wanguo99/codex-rc/blob/69cb0b49e2230e78218e8c73926cf8b380e8880d/frontend/tests/workspace-accessibility.mjs)确实运行了[固定侧栏下连接管理、系统设置、使用教程三个触发器的键盘回焦](https://github.com/wanguo99/codex-rc/blob/69cb0b49e2230e78218e8c73926cf8b380e8880d/frontend/tests/workspace/accessible-controls.mjs#L97-L125)。该套件没有覆盖下述跨布局重建和两倍缩放保存。

## INT-019 · F21-054

证据第 2～4 行。Chromium 158.0.8127.18、Firefox 159.0 和 WebKit 27.2 各跑 25 项，旧判据均为 10 项通过、同样 15 项失败。390×820 触摸视口、1024×768 和 1025×300 之间切换，保留原先的 Enter、Esc、点击、轻触和主动移焦顺序。每次关闭仍检查 Esc 没有继续传播、导航抽屉已撤下，最后检查合成环境中的命令、交互、生命周期、环境和设备写入为零。三核均抵达最后的焦点失败汇总断言。

|关闭时观察|每核数量|可判断范围|
|---|---:|---|
|W24-206 同一可用按钮仍在，焦点回到原按钮。W24-192 在关闭事件中把焦点移至连接管理，关闭后保留该目标|2|符合这两个输入的回焦与不抢焦点要求|
|原按钮脱离文档，旧脚本期待的接替控件获得焦点并命中|4|W24-015、W24-017.list、W24-471、W24-595|
|原按钮脱离文档，焦点回到 body，接替控件未获焦|14|旧断言失败。其中 13 项接替控件可操作，W24-596.short 的目标未通过联合可用性检查|
|资料或添加连接流程按原脚本检查指定控件，未记录启动元素引用|5|4 项达标。W03-128.short 桌面账户控件已获焦，但尺寸、可见性和中心命中的联合检查失败|

14 项中包括 W24-016、014、W06-005、006、W24-470、472、596.collapsed、596.short、594、596.pinned、017.chat、473 和 W04-005、006。对已失效、替换的原按钮，F21-054 不要求强行聚焦替代按钮。主线仍需逐入口核对教程、版本和聊天返回等各自的目标控件要求，并排查短屏可操作性。W24-596.collapsed 涉及从手机抽屉切到折叠的桌面栏，不涵盖所有悬停收起路径。W24-192 使用关闭时的另一个按键处理器，不能代替真实输入法测试。

## INT-020 · F21-060、W24-767 / 768、H016

第 5 行按原 Chromium 390×844 触摸视口执行可访问性脚本。完成 12 次扫描后，在两倍缩放键盘保存、看到“已保存”之后，原第 103 行等待保存按钮获焦 30 秒超时。之后的退出操作未执行。

第 6～11 行分别启动独立夹具。每次在按 Enter 前监听 PUT，暂缓回执检查按钮禁用，再按同一请求对象接收响应。**六次各一次模拟 H016，均为 HTTP 200，修订 0 → 1，返回设置与提交一致，未发生命令或交互写入。** 回执后可见可用的保存按钮仍是原 DOM 元素。没有观察到按钮被替换。

|行|独立输入|结果|
|---|---|---|
|6、8、10|1280×800 原始及两倍缩放、390×844 两倍缩放|已保存可见，焦点留在 body，键盘回焦失败。直接 Esc 保留面板，重新进入外观标签后 Esc 正常关闭|
|7|桌面保存期间用 Shift+Tab 转到面板外|回执未将焦点抢回面板，Esc 保留面板，回到外观标签再 Esc 关闭|
|9、11|桌面和手机两倍缩放，在回执到达前将正文宽度改为 66|输入值和焦点保留，旧回执未给新输入显示已保存，面板内 Esc 正常关闭|

[018 原版 AppearancePanel.vue](https://github.com/wanguo99/codex-rc/blob/69cb0b49e2230e78218e8c73926cf8b380e8880d/frontend/src/AppearancePanel.vue#L65-L69)在保存后按编辑序号更新提示，保存函数没有恢复按钮焦点。[WorkspacePanel.vue](https://github.com/wanguo99/codex-rc/blob/69cb0b49e2230e78218e8c73926cf8b380e8880d/frontend/src/workspace/WorkspacePanel.vue#L24-L33)在面板内部处理 Esc。请主线补键盘保存后原按钮恢复启用时的回焦，再对按钮重建、用户移焦、面板关闭和保存失败分别反验。

## 来源与复跑

[驱动](../../../integration/supplement_018_focus.py)先核 A 的构建回执，分别在只读浏览器沙箱中提供 A 成品，串行运行，无外部网络。010 和 018 前端夹具中两个主脚本的摘要完全相同，使用 018 的配套依赖和合成接口。导航仅在私有脚本中增加启动元素引用和状态观测。原缩放脚本未修改。[分离输入](../../../integration/supplement_018_focus_save.py)使用真实浏览器和模拟 HTTP，没有调用 Python 后端或真实 SSH，不能推断数据库落盘或真机行为。

在私有虚拟环境中执行 `python -EsB integration/supplement_018_focus.py "$matrix" "$scratch/isolated"`，再以 `"$scratch/save" --save` 替换输出参数。使用仓库内 `.local` 下新建的私有父目录。原始外层沙箱拒绝创建 NETLINK_ROUTE 套接字，未执行浏览器，第 1 行单独记录该阻塞及随后两轮的共同来源。获准使用独立 bwrap 网络空间后才得到第 2～11 行。[本次导出器](../../../integration/supplement_018_focus_evidence.py)核对三个原始目录、脚本摘要与逐项日志，用法为 `python -EsB integration/supplement_018_focus_evidence.py "$scratch" "$new_output"`。其 `historical` 目录仅对应本次初始阻塞，不应为新复跑仿造。两次执行和本次导出都保留非零退出值。
