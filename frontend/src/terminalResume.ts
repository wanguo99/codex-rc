export type ResumeEndpoint =
  { kind: 'unix'; path: string } | { kind: 'windows-default' } | { kind: 'macos-default' }
export type ResumeShell = 'bash' | 'powershell'

function shellArgument(value: string, shell: ResumeShell) {
  if (/^[A-Za-z0-9_./:@+\-]+$/.test(value)) return value
  // PowerShell also treats typographic single quotes as string delimiters.
  if (shell === 'powershell' && /[‘’‚‛]/.test(value)) throw new Error('参数包含 PowerShell 引号。')
  return "'" + value.replaceAll("'", shell === 'powershell' ? "''" : "'\\''") + "'"
}

export function terminalResumeCommand(
  threadId: string,
  endpoint: ResumeEndpoint,
  shell: ResumeShell = endpoint.kind === 'windows-default' ? 'powershell' : 'bash',
) {
  if (!threadId || /[\x00-\x1f\x7f]/.test(threadId)) throw new Error('会话 ID 无效。')
  const socketPath = endpoint.kind === 'unix' ? endpoint.path : ''
  if (endpoint.kind === 'unix' && (!socketPath.startsWith('/') || /[\x00-\x1f\x7f]/.test(socketPath)))
    throw new Error('连接的 Socket 路径无效。')
  const remote = shellArgument('unix://' + socketPath, shell)
  const id = shellArgument(threadId, shell)
  return 'codex resume --remote ' + remote + ' ' + (threadId.startsWith('-') ? '-- ' : '') + id
}
