"""Manual attribution of batch 007 evidence. A suite name denotes scope, never a passing feature."""

# ID | classification | approved scripts | Rust method locations | separate receipts | scope | limits
# "-" has no linked evidence of this kind. The generated review adds current exits on both sides.
REVIEW = """
F01-002|部分验证|-|config.rs:689|direct native|主线默认目录及空值，C 的显式目录要求|安装入口仍需决定独立目录选择，不能默认复用旧库
F01-010|环境受限|-|-|direct|Linux 普通用户和模拟高权限拒绝|U0995 跳过，缺 Windows 提升令牌和 Apple Silicon 实机
F01-011|部分验证|-|platform/mod.rs:232 platform/mod.rs:248|direct|Linux 目录及文件权限、过宽权限拒绝，Rust 另核替换|Windows 保护和旁文件未核
F01-049|环境受限|-|-|-|Windows 条件用例 U0993 跳过|私有路径和卷类型待 Windows 实机
F01-050|环境受限|-|-|-|Windows 条件用例 U0992、U0994、U0997、U0998 跳过|句柄、权限继承和旁文件待 Windows 实机
F01-051|环境受限|-|platform/mod.rs:151 listener.rs:137|-|Linux 的进程锁及部分监听失败后的释放|U0990、U0996 跳过，无 Windows 排他结果
F01-052|部分验证|startup|listener/drain.rs:30 listener/drain.rs:78|direct|Python 服务容量及代理选项，Rust 排空和停服|仅核对夹具覆盖的限制，未逐个单文件复刻实际代理链
F02-003|部分验证|registration recovery_browser|-|direct|主线注册、保持、共享和找回政策字段，服务侧注册与恢复入口|缺逐能力开关在四组的页面对照
F02-009|部分验证|login_guards|auth/kdf.rs:69|-|登录准入、等待和运行中取消对工作槽的影响|没有 Python 同时序的逐槽观察，未做持续负载
F02-032|部分验证|-|-|engineering-A|A 网页工程套件含 tab-sessions.mjs 的身份切换及重新进入|只有套件回执，无四组服务同序独立事件计数
F04-003|部分验证|scopes|-|direct|主线隔离用户分别读工作区，专项含成员和角色变更|未逐组核对工作区变更后每种列表
F05-016|部分验证|target_policy|-|-|批准与目标额度、重复领取、达到和超过上限|不包含四组同时操作时的页面反馈
F05-038|部分验证|-|trust/budget.rs:65 trust/budget.rs:97|-|用户和全局槽位、滚动窗口及取消释放|未按完整服务观察限额后的网络计数
F06-011|部分验证|key_limits|vault/key_inputs.rs:168 vault/key_inputs.rs:195|-|用户和服务预算，两个工作槽占用期间撤回授权|方法测试的等待时序不覆盖完整服务全部情况
F08-023|部分验证|delivery|-|-|操作响应内容异常后的未知状态和不重发|未单独核对并行正常会话收到通知的情况
F09-054|部分验证|attachment_order|-|direct|主线虚拟时钟 5 秒，服务侧核对冷却、重试及手动恢复|缺逐设备重扫后的完整恢复序列
F11-002|部分验证|directory_admission|-|-|服务专项中的空白会话目录与未发首条消息条件|blank 另列页面结果，不能从目录专项推出首条消息刷新正常
F11-006|部分验证|directory_admission|-|-|目录复用、移除后失效及账号切换的服务场景|blank 的页面结果另列，跨账号换绑仍有边界
F11-029|部分验证|project_boundary|operations/project.rs:479|direct|主线按目标和全局限制并发，Rust 方法核对四槽及释放|未以五路真实上传核验全局限额
F14-002|部分验证|workspace_frames|events.rs:498|direct|主线三级上限和释放，服务专项含最后一格竞争|握手 HTTP 拒绝与建连后的关闭码分开，未做长稳
F16-019|部分验证|history_merge|-|direct|主线补回失败尾轮，服务侧核对分页和已有同轮不重复|未逐组核对浏览器每轮渲染
F16-045|部分验证|reading_position|-|engineering-A|A 的 reading-positions.mjs 和服务侧修订、换代、账号切换|工程套件与服务分别运行，页面定位的全部时序未核
F18-017|部分验证|plan_history|-|maintenance rust-queue|主线队列方法 4 项及 Rust 隔离片段 5 项，另有个人库受阻时的服务专项|Rust 测试替换了保存依赖，正式服务未并发建立 129 个会话
F19-007|未通过|models capabilities|-|direct models|H065 和 H097 在四组正常及回环符合，空名称各保留一项，主线方法同样失败|INT-036，仍需明确空名称规则并复验，未选中空项
F19-014|部分验证|capabilities plan_tool|-|direct|正常翻页、旧版提示、回环及五页上限|仅合成能力集，未测全部设备版本和入口
F21-092|部分验证|push_delivery|events/feed.rs:500|direct preference-retention|排序、静音变化与修订分离，旧形态偏好保留另测|未接实际通知供应方，未核跨设备系统提醒
F21-108|部分验证|session_menus|-|-|菜单数据异常时读写拒绝及原修订保留|只覆盖当前隔离库输入，页面恢复另验
F22-044|部分验证|notifications|notifications/provider.rs:317|-|Rust 解析响应状态和业务返回码，专项含输入拒绝|未连接外部推送服务或验证真实投递
F22-046|部分验证|-|-|maintenance|主线队列单次投递异常后的后续处理|没有 Rust 同序故障及事件不中断证据
F23-022|部分验证|admission|-|direct|主线四个在途时拒绝第五个，专项含同号复查及不同目标隔离|主线登记测试会回滚，不代表执行了完整写入
F24-030|部分验证|doctor|-|maintenance|四组零残留，A/B version 返回 0.0.5，C/D --version 返回 codex-rc 0.0.4|入口及输出格式不同，旧工具须另查
F24-032|部分验证|doctor|-|-|诊断停服、可达、就绪和超时|无各平台同条件完整输出对照
F24-056|部分验证|key_status|store/key_status.rs:239|-|离线状态、修订及查询前后不变，方法另核错误元数据|限隔离库及合成输入
F24-058|部分验证|package_info|-|matrix|核对各组合的程序与资源来源，专项历次退出分列|多来源构建保留旧断言失败，不据适配结果判兼容
F24-059|部分验证|public_assets|-|-|专项的完整资源导出和拒绝覆盖|未把服务读响应当作全部单文件导出证明
F24-077|部分验证|-|-|native|Rust 独立受管探针 5 项|未在正式托管部署逐份程序核对全部资源
F24-079|仅静态|-|-|local-helpers|检查发布入口脚本的目标路径、检查与复制顺序|未安装或切换实际服务
F24-093|未测试|-|-|-|主线 scripts/codex-daemon-sign-in.cjs 单独入口|无真实登录或进程退出证据，网页入口不能替代
F24-094|部分验证|-|-|matrix engineering-A|四份集成构建和 A 的独立工程构建|未覆盖全部缓存、歧义目录和异常中断
F24-099|待核对|-|-|-|独立包的历史资源保留需另有同批记录|服务读取和升级脚本不能替代前版资源逐项计数
F24-102|部分验证|-|-|engineering-A native|A 的框架检查，Rust 附加 releaseChain 8 项含分流|合成回执，无正式标签、上传或发布
F24-103|未通过|-|-|engineering-A engineering-B engineering-C engineering-D|A/B 五套验证完成，C/D 后端可信审计未完成，各退出 2|INT-018，其他工程阶段通过不能抵消审计缺口
F24-104|部分验证|v2_contract|-|engineering-A engineering-B engineering-C engineering-D|四组工程契约检查，HTTP 样本另见 protocols|成功样本不代表逐字段、错误分支和持久化全部一致
F24-106|未测试|-|-|-|主线 scripts/verify-isolated-ssh.py 单独入口|未接触真实目标，不用合成证据替代
F24-107|部分验证|browser_receipts|-|engineering-A|工程套件与服务侧回执脚本分列|不从单个脚本推出浏览器和终端全部组合完成
F24-108|部分验证|fleet_diagnostics|-|-|服务就绪与单目标投递分别检查|主线独立探针没有同批回执
F24-111|部分验证|platform_package|-|-|平台打包专项记录首测、复测和适配|Linux 不能替代 Windows 或 Apple Silicon 实机
F24-112|部分验证|transfer|-|personal|隔离传递，另有 C/D 个人库各 7 种条件|同机副本，未跨系统实机移交
F24-115|旧窗口|-|-|-|当前候选不分发旧桌面控制窗|仅限该窗口，首次启动的命令行显示仍应单测
F24-116|旧窗口|-|-|-|旧 Windows 图形安装器不属于本批 CLI|Windows CLI 及目标实机条件仍在
F24-130|仅静态|-|-|local-helpers|独立客户端服务单元与配置模板检查|未启动客户端、隧道或实际服务
F24-131|部分验证|-|-|local-helpers|开发入口在隔离合成解释器下核对 27 个参数及选择条件|只测 Python 开发入口，没有启动真实工具
F24-132|部分验证|managed_updates update_polling|-|-|临时单元和定时参数，页面虚拟时钟及手动检查|没有启用宿主定时器，退避完整时序待验
F24-133|部分验证|-|-|native|独立 releaseChain 8 项及合成分流|未使用发行密钥、签发真实清单或发布
F24-134|部分验证|-|-|engineering-A|A 网页套件含 live-transcript.mjs 链接与普通文本区分|无该断言独立三内核记录
F24-135|部分验证|-|-|engineering-A|A 网页套件含 JavaScript 和 TypeScript 高亮等待|未单独构造依赖冲突
F24-136|部分验证|-|-|engineering-A|A 资源套件含 katex-metrics.mjs 精简版与原版对照|未验证实机字体回退
F24-137|部分验证|-|-|matrix|四组构建完成，主线 frontend/vite.config.ts 含作用域检查|正常构建未触发标识冲突
F24-138|部分验证|-|-|matrix quality|A/C 资源 221 个，B/D 资源 275 个，预算另核|数量无法证明首次打开终端的加载顺序
F24-139|未测试|-|-|-|主线登录助手有账户读取入口|无真实助手执行和原生次数
F24-140|未测试|-|-|-|主线登录助手有完成回查入口|未运行登录及回查生命周期
F24-141|未测试|-|-|-|主线登录助手有取消分支|超时及主动取消后的回收未验证
F24-153|部分验证|upgrade_rehearsal|-|migration-offline|升级演练与同批离线迁移条件分开核对|未在正式候选覆盖所有旧库及异常退出
F24-154|部分验证|-|-|native|合成 releaseChain 的两个 0.0.5 历史标签选择|替身提交仅限测试进程，没有实际标签发布
F24-155|部分验证|-|-|versions matrix quality|两套声明和锁定均为 Vite 7.3.8、Terser 5.51.4、Vue 插件 6.0.10|未另行下载和检验归档内容
F24-156|部分验证|-|-|engineering-A|A 工程 Python 审计入口及主线脚本中的环境解析|没有模拟多环境和错误版本表达式，Rust 审计另核
F24-159|仅静态|-|-|matrix|Python 单文件构建、模块排除及归档扫描属于主线配方|摘要不能证明所有格式可用，Rust 图像行为另核
""".strip()

# Historical backend status is copied unchanged. These are review judgments, never acceptance results.
LEGACY = """
F01-002|保留差异|direct native|-|Python 默认目录与 Rust 显式目录要求不同，安装入口必须明确状态去向
F02-016|仍适用|-|login|人工初始化仍可用，随机初始化不能替代受信监听、来源和监听变更条件
F05-062|仍适用|native|-|历史标记读取在两端各核 5 项，不能因当前安装流程不同排除旧库判定
F24-089|有条件适用|-|-|需要旧受管源码部署退场路径，离线导入不验证服务单元切换
F24-095|原版专用|matrix|-|Python 预置 SQLite 校验留在原构建，Rust 的锁和实际链接来源另核
F24-113|旧窗口|-|-|旧桌面窗口的设置持久化不进入本批 CLI
F24-114|旧窗口|-|-|仅退出旧窗口进程管理，服务启动、停服和可用性仍须核对
F24-115|旧窗口|-|-|旧窗口的一次口令清除不适用于当前 CLI，首次启动显示另核
F24-116|旧窗口|-|-|旧安装器及窗口配方退出发行，Windows CLI 和目标实机要求保留
F24-126|部分适用|-|service_exit|原脚本封装归主线，Rust 仍须核对诊断、退出和失败反馈
F24-129|托管部署适用|-|-|主线 examples/usr-local 和 examples/linux 面向不同运行目录和重试策略，未启用实际托管部署
F24-130|独立运维|local-helpers|-|模板有静态检查，真实隧道和服务联动未验
F24-131|原版专用|local-helpers|-|开发解释器选择和参数转发归 Python 入口，合成解释器核对 27 项
F24-156|原版专用|engineering-A|-|Python 锁按当前解释器环境解析，Rust 依赖另核
F24-157|部分适用|engineering-A engineering-C engineering-D|-|Python JSON 格式归原版，证据完整性两端均需，C/D 审计缺口保留
F24-158|原版专用|engineering-A|-|指定 Python 依赖的截止条件按实际构建时间判断
F24-159|原版专用|matrix|-|PyInstaller 排除参数仅针对 Python，Rust 图片行为另核
F24-160|原版专用|matrix|package_info|PYZ 与外层归档检查属 Python，Rust 包元数据不能代替
""".strip()
