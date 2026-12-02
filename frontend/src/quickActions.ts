export const ACTIONS = [
  { id: 'search', title: '查找消息', hint: '在已经加载的聊天中查找或进入历史搜索' },
  { id: 'copyId', title: '复制会话 ID', hint: '复制原生 Thread ID' },
  { id: 'resume', title: '复制终端恢复命令', hint: '只复制文字，不执行命令' },
  { id: 'details', title: '查看会话详情', hint: '概览、模型和上下文、目标与执行摘要' },
  { id: 'pin', title: '置顶 / 取消置顶', hint: '只调整组织偏好' },
  { id: 'manageSession', title: '会话管理 / 隐藏', hint: '打开现有会话管理浮窗' },
  { id: 'pending', title: '处理待交互', hint: '打开人工交互选项；不自动确认' },
  { id: 'queue', title: '原生消息队列', hint: '查看或手动管理待执行消息' },
  { id: 'latest', title: '回到最新消息', hint: '恢复最新消息阅读位置' },
  { id: 'operations', title: '操作记录', hint: '核对未知结果，避免重复提交' },
] as const
export type QuickActionId = (typeof ACTIONS)[number]['id']
