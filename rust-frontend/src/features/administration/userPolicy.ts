import type { ManagedUser } from '../../ports/administration'

// UI availability only. The service rechecks the acting administrator,
// the target account and the last usable administrator on every write.
export function userPolicy(
  users: () => ManagedUser[],
  access: {
    canOffboard: boolean
    accountRecovery: boolean
    accountTickets: boolean
  },
) {
  const hasOtherReadyAdmin = (user: ManagedUser) =>
    users().some(
      (other) =>
        other.id !== user.id &&
        !other.departed &&
        other.enabled &&
        other.platformRole === 'admin' &&
        !other.mustChangePassword,
    )
  const canDisrupt = (user: ManagedUser) => user.platformRole === 'user' || hasOtherReadyAdmin(user)
  return {
    hasOtherReadyAdmin,
    canToggleAccount: (user: ManagedUser) => !user.departed && (!user.enabled || canDisrupt(user)),
    canDeleteAccount: (user: ManagedUser) => access.canOffboard && !user.departed && canDisrupt(user),
    canResetAccount: (user: ManagedUser) =>
      access.accountRecovery && user.enabled && !user.departed && canDisrupt(user),
    canIssueRecovery: (user: ManagedUser) =>
      access.accountTickets && user.enabled && !user.departed && user.platformRole === 'user',
    canChangeRole: (user: ManagedUser) =>
      !user.departed &&
      user.enabled &&
      (user.platformRole === 'user' ? !user.mustChangePassword : hasOtherReadyAdmin(user)),
  }
}
