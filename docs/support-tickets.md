# 项目反馈与旧工单说明

所有登录用户都可以在「系统设置 → 更新与反馈」打开[已有问题](https://github.com/wanguo99/codex-rc/issues)、[提交问题](https://github.com/wanguo99/codex-rc/issues/new/choose)、[更新日志](https://github.com/wanguo99/codex-rc/releases)或[仓库](https://github.com/wanguo99/codex-rc)。管理更新仍需相应权限。

问题区公开可见。仅使用合成或脱敏示例，安全问题按 [SECURITY.md](../SECURITY.md) 私下报告。复制诊断信息只将版本、浏览器与系统类别写入本机剪贴板，浏览器识别仅供参考。RC 不附加日志、主机名、会话内容或账号信息，不代为提交。

## 从内置工单切换

2026-12-20 起，内置工单页面、会话能力字段 `supportTickets` 和 `/api/v2/support/tickets` 及其子资源已撤下。旧页面请在保存未提交内容后刷新。第三方调用方应移除对应请求。账号邀请和找回凭证接口保持不变。

状态库仍为 v24。保留历史工单和事件表，不迁移、不公开、不再提供在线读写入口。如需回退，按[部署流程](shared-release.md)校验并恢复上一版 v24 程序，保留现有库和新写入，不用旧快照覆盖当前库。
