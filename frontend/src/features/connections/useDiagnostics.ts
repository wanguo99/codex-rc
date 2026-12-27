import { inject, computed, type Ref } from 'vue'
import { conversationHealth, connectionStages } from '../../connectionHealth'
import type { ManagedTarget, ConnectionStatus } from '../../ports/connections'

export const errors: Record<string, string> = {
  ssh_host_identity: 'SSH 主机指纹不匹配，请联系部署者复核。',
  ssh_authentication: 'SSH 认证失败，请核对目标账号的密码或已授权公钥。',
  ssh_connection: '无法连接 SSH 服务，请检查设备是否在线。',
  ssh_socket_unavailable: 'SSH 已连接，无法打开 Codex Socket。请检查后台和路径权限。',
  ssh_daemon_start_failed:
    '已尝试启动 Codex 共享后台，但默认 Socket 仍不可用，请检查目标账号的 CLI 和后台状态。',
  ssh_windows_proxy_unavailable: 'Windows Codex 代理不可用，请检查 Codex CLI 及同账号的默认后台。',
  ssh_windows_codex_unavailable:
    '该 SSH 账号无法运行 cmd.exe /d /c codex --version，请检查 Codex CLI 安装和 SSH 的 PATH。',
  ssh_windows_daemon_unverified:
    'Codex CLI 可以运行，但默认后台状态查询失败。请核对 CLI 版本、Windows 账号和 CODEX_HOME。',
  ssh_windows_daemon_start_failed:
    '已尝试启动 Windows Codex 共享后台，但后台未就绪。请用同一账号在非管理员 PowerShell 中检查 Codex 后台。',
  ssh_windows_proxy_handshake: 'Windows 默认 Codex 后台可以访问，但通过 SSH 的代理握手失败。',
  codex_handshake: 'Codex Socket 握手失败。',
  codex_verification: '无法读取目标 Codex 会话目录。',
  codex_initialize_timeout: 'Codex 初始化超时。',
  codex_initialize_failed: 'SSH 已连接，但 Codex 初始化失败。',
  codex_catalog_timeout: 'Codex 已初始化，但读取目录超时。',
  codex_catalog_rejected: '目标 Codex 未接受会话目录查询。',
  codex_account_changed: '目标 Codex 账号已变化，请核对账号后重新连接。',
  codex_connection_lost: 'Codex 连接已断开，请核对设备及凭据后重新连接。',
  codex_recovery_exhausted: '自动重连后连接仍不稳定，请检查 Codex 后台再重新连接。',
  authorization_changed: '连接授权已变化，请刷新。',
}

export function useDiagnostics(props: { target: ManagedTarget }, status: Ref<ConnectionStatus | null>) {
  const health = inject(conversationHealth, undefined)
  const diagnostics = computed(() => {
    const snapshot = status.value
    if (!snapshot) return
    const [ssh, codex] = connectionStages(snapshot)
    const current = snapshot.state === 'online' && health?.(props.target.id, snapshot.connectionEpoch)
    return [
      ['SSH', ssh],
      ['Codex 后台', codex],
      ['实时消息', current ? current.live : '未监测'],
      ['历史读取', current ? current.history : '未监测'],
    ]
  })
  const connectionState = computed(() => props.target.connectionState ?? status.value?.state ?? 'offline')
  const recovering = computed(() => status.value?.state === 'connecting' && !!status.value.errorCode)
  const canDisconnect = computed(
    () => connectionState.value === 'online' || connectionState.value === 'connecting',
  )

  return { diagnostics, connectionState, recovering, canDisconnect }
}
