import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useSecretDelivery } from './useSecretDelivery'
import type { AdministrationContext } from './context'
import type { AdministrationPort, ManagedUser, Ticket } from '../../ports/administration'
import { invitationLink } from './invitationLink'
import { userPolicy } from './userPolicy'

export const userTabs = [
  { id: 'list', label: '用户列表' },
  { id: 'create', label: '创建用户' },
] as const

export function useAdministration(
  port: AdministrationPort,
  props: AdministrationContext,
  expired: () => void,
) {
  const users = ref<ManagedUser[]>([])
  const tickets = ref<Ticket[]>([])
  const unavailable = ref<string[]>([])
  const userTab = ref<'list' | 'create'>('list')
  const policy = userPolicy(() => users.value, props)
  const { canToggleAccount, canResetAccount, canDeleteAccount, canChangeRole, canIssueRecovery } = policy
  const visibleTickets = computed(() =>
    tickets.value.filter((ticket) =>
      userTab.value === 'create' ? ticket.purpose === 'invite' : ticket.purpose === 'recovery',
    ),
  )
  const resetUser = ref<ManagedUser | null>(null)
  const temporaryPassword = ref('')
  const createMode = ref<'manual' | 'random' | 'invite'>('manual')
  const createRole = ref<'admin' | 'user'>('user')
  const inviteDuration = ref(86400)
  const inviteDurations = [
    { seconds: 300, label: '5 分钟' },
    { seconds: 900, label: '15 分钟' },
    { seconds: 3600, label: '1 小时' },
    { seconds: 21600, label: '6 小时' },
    { seconds: 86400, label: '24 小时' },
    { seconds: 259200, label: '3 天' },
    { seconds: 604800, label: '7 天' },
    { seconds: 2592000, label: '30 天' },
  ]
  const username = ref('')
  const password = ref('')
  const error = ref('')
  const loading = ref(false)
  const busy = ref(false)
  const locked = busy

  let lifetime = new AbortController()
  let read: AbortController | undefined

  function current(signal: AbortSignal) {
    return (
      !signal.aborted &&
      props.admin &&
      props.panel === 'users' &&
      props.identityCurrent(props.identity, signal)
    )
  }
  const delivery = useSecretDelivery(
    props,
    current,
    () => lifetime.signal,
    (message) => {
      error.value = message
    },
  )
  const { hideSecret, showSecret } = delivery

  function clearDirectory() {
    users.value = []
    tickets.value = []
    unavailable.value = []
    hideSecret()
    password.value = ''
    startReset(null)
  }
  function fail(cause: unknown) {
    const failure = port.failure(cause)
    if (failure.inaccessible || failure.expired) clearDirectory()
    if (failure.expired) expired()
    else error.value = failure.message
  }
  async function refresh() {
    read?.abort()
    const controller = (read = new AbortController())
    const signal = AbortSignal.any([lifetime.signal, controller.signal, AbortSignal.timeout(15000)])
    if (!current(signal)) return
    loading.value = true
    try {
      const result = await port.directory(props.accountTickets, signal)
      if (!current(signal)) return
      users.value = result.users
      tickets.value = result.tickets
      unavailable.value = result.unavailable
      if (resetUser.value) {
        const latest = users.value.find((user) => user.id === resetUser.value?.id)
        if (!latest || !canResetAccount(latest)) startReset(null)
        else resetUser.value = latest
      }
    } catch (cause) {
      if (current(signal)) fail(cause)
    } finally {
      if (read === controller) loading.value = false
    }
  }
  async function mutate(work: (signal: AbortSignal) => Promise<unknown>, revokeCurrent = false) {
    const { signal } = lifetime
    if (busy.value || !current(signal)) return
    busy.value = true
    error.value = ''
    try {
      if (!props.identityWriteReady(props.identity, signal))
        throw new Error('连接状态待核对，请恢复后重新操作。')
      await work(signal)
      if (!current(signal)) return
      if (revokeCurrent) {
        clearDirectory()
        expired()
      } else await refresh()
    } catch (cause) {
      if (current(signal)) fail(cause)
    } finally {
      if (!signal.aborted) busy.value = false
    }
  }
  function selectUserTab(tab: 'list' | 'create') {
    if (tab === userTab.value || locked.value) return
    userTab.value = tab
    hideSecret()
    password.value = ''
    startReset(null)
    error.value = ''
  }
  function clearCredentials() {
    hideSecret()
    password.value = ''
    if (createMode.value === 'invite') createRole.value = 'user'
  }

  function revokeTicket(id: string) {
    void mutate(async (signal) => {
      await port.revoke(id, signal)
      if (current(signal)) hideSecret()
    })
  }
  async function issueTicket(name: string, purpose: 'invite' | 'recovery', signal: AbortSignal) {
    hideSecret()
    const result = await port.issue(
      purpose === 'invite' ? { username: name, expiresInSeconds: inviteDuration.value } : { username: name },
      signal,
    )
    const link = purpose === 'invite'
    await showSecret(
      signal,
      link ? invitationLink(result.username, result.code) : result.code,
      link,
      result.expiresAt,
    )
  }
  function startReset(user: ManagedUser | null) {
    temporaryPassword.value = ''
    resetUser.value = user
  }
  async function forceTemporaryPassword() {
    const user = resetUser.value
    const value = temporaryPassword.value
    if (!user || !canResetAccount(user) || busy.value || value.length < 12) return
    if (!window.confirm(`重设 ${user.username} 的密码并撤销其所有登录设备？`)) return
    temporaryPassword.value = ''

    await mutate(async (signal) => {
      await port.temporaryPassword(user.id, value, signal)
      if (current(signal)) startReset(null)
    }, user.username === props.name)
  }
  function recovery(user: ManagedUser) {
    if (window.confirm('为此账号签发 15 分钟有效的恢复码？'))
      void mutate((signal) => issueTicket(user.username, 'recovery', signal))
  }
  async function createUser() {
    const name = username.value.trim()
    const value = password.value
    const role = createMode.value === 'invite' ? 'user' : createRole.value
    if (
      busy.value ||
      !props.admin ||
      userTab.value !== 'create' ||
      (createMode.value !== 'invite' && !name) ||
      (createMode.value === 'manual' && value.length < 12)
    )
      return
    if (
      role === 'admin' &&
      !window.confirm('创建新的平台管理员？该账号可管理 Web 用户，但不会获得他人的连接权限。')
    )
      return
    password.value = ''

    await mutate(async (signal) => {
      hideSecret()
      if (createMode.value === 'invite') await issueTicket(name, 'invite', signal)
      else if (createMode.value === 'random') {
        const password = await port.generate({ username: name, platformRole: role }, signal)
        await showSecret(signal, password)
      } else await port.create({ username: name, platformRole: role, password: value }, signal)
      if (!current(signal)) return
      username.value = ''
      createRole.value = 'user'
    })
  }
  function offboard(user: ManagedUser) {
    if (!canDeleteAccount(user)) return
    if (
      window.prompt(
        '删除账号将永久关闭账号、撤销设备与连接授权并移除已保存的目标凭据，不删除 Codex 会话历史。输入用户名确认。',
      ) !== user.username
    )
      return
    void mutate((signal) => port.offboard(user.id, signal), user.username === props.name)
  }
  function selectUserAction(user: ManagedUser, event: Event) {
    const select = event.currentTarget as HTMLSelectElement
    const action = select.value
    select.value = ''
    if (locked.value || !props.admin || user.departed) return
    switch (action) {
      case 'toggle':
        if (canToggleAccount(user)) changeUser(user)
        break
      case 'delete':
        if (canDeleteAccount(user)) offboard(user)
        break
      case 'recovery':
        if (canIssueRecovery(user)) recovery(user)
        break
      case 'reset':
        if (canResetAccount(user)) startReset(user)
        break
    }
  }
  function changeRole(user: ManagedUser, event: Event) {
    const select = event.currentTarget as HTMLSelectElement
    const role = select.value
    // Keep the server-confirmed role visible until a successful refresh. A
    // cancelled confirmation or rejected update must not look like success.
    select.value = user.platformRole
    if (
      busy.value ||
      !props.admin ||
      !canChangeRole(user) ||
      (role !== 'admin' && role !== 'user') ||
      role === user.platformRole
    )
      return
    const label = role === 'admin' ? '平台管理员' : '普通用户'
    if (
      !window.confirm(
        `将 ${user.username} 设为${label}？该账号需重新登录和设置找回方式，原邀请及恢复码将失效；连接归属不变。`,
      )
    )
      return
    void mutate((signal) => port.changeRole(user.id, role, signal), user.username === props.name)
  }
  function changeUser(user: ManagedUser) {
    if (busy.value || !props.admin || !canToggleAccount(user)) return
    if (!window.confirm(user.enabled ? '禁用此账号并撤销其登录设备？' : '重新启用此账号？')) return
    void mutate(
      (signal) => port.setEnabled(user.id, !user.enabled, signal),
      user.enabled && user.username === props.name,
    )
  }

  watch(
    [
      () => props.panel,
      () => props.admin,
      () => props.identity,
      () => props.accountTickets,
      () => props.accountRecovery,
      () => props.randomPassword,
    ],
    () => {
      lifetime.abort()
      lifetime = new AbortController()
      read = undefined
      clearDirectory()
      busy.value = loading.value = false
      username.value = error.value = ''
      userTab.value = 'list'
      createMode.value = props.randomPassword ? 'random' : 'manual'
      createRole.value = 'user'
      inviteDuration.value = 86400
      if (props.panel === 'users' && props.admin) void refresh()
    },
    { immediate: true },
  )
  onBeforeUnmount(() => {
    lifetime.abort()
    clearDirectory()
  })
  return {
    ...policy,
    props,
    userTab,
    users,
    busy,
    loading,
    locked,
    error,
    unavailable,
    selectUserTab,
    changeRole,
    selectUserAction,
    resetUser,
    temporaryPassword,
    startReset,
    forceTemporaryPassword,
    username,
    password,
    createMode,
    createRole,
    clearCredentials,
    createUser,
    inviteDuration,
    inviteDurations,
    ...delivery,
    visibleTickets,
    revokeTicket,
  }
}
