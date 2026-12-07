import type { components } from '../generated-central-api'

export type RecoveryMethod = components['schemas']['ConfigureRecovery']['method']
export type RecoveryQuestion = NonNullable<components['schemas']['ConfigureRecovery']['question']>

export const recoveryMethods: Record<RecoveryMethod, string> = {
  code: '仅恢复码',
  question: '仅辅助问题',
  both: '恢复码和辅助问题',
}
export const recoveryQuestions: Record<RecoveryQuestion, string> = {
  'imaginary-place': '我给想象中的地方写了什么暗语？',
  'imaginary-character': '我给虚构角色编了什么暗语？',
  'personal-phrase': '我为找回账号写下的私密短语是什么？',
}

export type AccountFlow = 'invite' | 'admin-recovery' | 'register' | 'recover'
export type AccountSeed = { flow: AccountFlow; username?: string; code?: string }

export function invitationLink(username: string, code: string) {
  const url = new URL('/central/', location.origin)
  url.hash = new URLSearchParams({ account: 'invite', ...(username ? { username } : {}), code }).toString()
  return url.href
}
