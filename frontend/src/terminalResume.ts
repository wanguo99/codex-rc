// Commands are only copied for manual execution. Quote untrusted strings
// rather than interpreting a target path or thread identifier as shell syntax.
function shellArgument(value: string) {
  return /^[A-Za-z0-9_./:@+\-]+$/.test(value) ? value : "'" + value.replaceAll("'", "'\\''") + "'"
}

export function terminalResumeCommand(threadId: string, socketPath = '') {
  if (!threadId || /[\x00-\x1f\x7f]/.test(threadId)) throw new Error('会话 ID 无效。')
  if (socketPath && (!socketPath.startsWith('/') || /[\x00-\x1f\x7f]/.test(socketPath)))
    throw new Error('运行环境的 Socket 路径无效。')
  const remote = shellArgument('unix://' + socketPath)
  const id = shellArgument(threadId)
  return 'codex resume --remote ' + remote + ' ' + (threadId.startsWith('-') ? '-- ' : '') + id
}
