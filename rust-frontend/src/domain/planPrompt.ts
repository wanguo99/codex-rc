// Preserve the exact two intents. Only the existing message command sends this text.
export function planPrompt(plan: boolean, hasPlan: boolean, active: boolean, regenerate = false) {
  return plan
    ? `请根据已讨论的需求和反馈${hasPlan ? '修订' : '生成'}方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。`
    : (regenerate
        ? '请按已确认的需求、方案和实际进度重新生成计划，可重新划分阶段。'
        : '请按已确认的方案和实际进度核对计划，保持阶段原顺序。') +
        '请调用 update_plan，每个阶段一项，一次上报完整清单，即使进度未变也请重新上报。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
        (active ? '从当前进度继续，每完成一个阶段就更新完整清单。' : '只核对进度，不启动开发。') +
        '工具不可用时请说明并在对话中列出进度。'
}
