import type { Pending } from '../../../domain/session'

export function isApprovalRequest(request?: Pending): request is Pending {
  return (
    !!request &&
    [
      'item/commandExecution/requestApproval',
      'item/fileChange/requestApproval',
      'item/permissions/requestApproval',
      'mcpServer/elicitation/request',
    ].includes(request.method)
  )
}

// Only bounded presentation text. The actual Pending object stays complete
// and is independently compared against fresh upstream approval data.
export function approvalSummary(request?: Pending): string {
  if (!isApprovalRequest(request)) return ''
  if (request.contextIncomplete) return '审批上下文不完整，不能同意。'
  let truncated = false
  let remaining = 440
  const parts: string[] = []
  function append(prefix: string, value?: string) {
    if (!value) return
    if (remaining <= 0) {
      truncated = true
      return
    }
    const fragment = (prefix + value.slice(0, remaining)).slice(0, remaining)
    if (prefix.length + value.length > remaining) truncated = true
    parts.push(fragment)
    remaining -= fragment.length
  }
  if (request.approvalKind === 'mcpTool') append('', request.title)
  append('命令：', request.command)
  append('文件：', request.fileChanges)
  append('写入范围：', request.grantRoot)
  // Don't serialize a potentially large permission object just for a preview.
  if (request.networkContext) {
    append('', '网络访问请求')
    truncated = true
  }
  if (request.permissions) {
    append('', '权限申请')
    truncated = true
  }
  append('目录：', request.cwd)
  append('原因：', request.reason)
  const chars = Array.from(parts.join(' · ').replace(/\s+/g, ' '))
  return truncated || chars.length > 110 || request.diff
    ? chars.slice(0, 110).join('') + '… · 查看详情'
    : chars.join('')
}

export const negative = (value: string) => value === 'decline' || value === 'cancel'

// Never carry an affirmative selection into an incomplete approval.
export function offered(request: Pending, value: string) {
  return request.options.includes(value) && (!request.contextIncomplete || negative(value))
}
