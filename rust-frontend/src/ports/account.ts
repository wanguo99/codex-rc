export type AccountSeed = {
  flow: 'invite' | 'admin-recovery' | 'register' | 'recover'
  username?: string
  code?: string
}

export type RecoveryMethod = 'code' | 'question' | 'both'
export type RecoveryQuestion = 'imaginary-place' | 'imaginary-character' | 'personal-phrase'
export type RecoverySettings = { method: RecoveryMethod | null; question: RecoveryQuestion | null }
export type RecoveryChoice =
  { method: 'code' } | { method: 'question' | 'both'; question: RecoveryQuestion; answer: string }

type Credentials = { username: string; password: string }
type Answer = { question: RecoveryQuestion; answer: string }

export interface AccountPort {
  changePassword(
    input: { currentPassword: string; newPassword: string; remember: boolean },
    signal: AbortSignal,
  ): Promise<void>
  register(input: Credentials, signal: AbortSignal): Promise<string>
  recover(
    input: Credentials & ({ code: string } | Answer | (Answer & { code: string })),
    signal: AbortSignal,
  ): Promise<void>
  consume(
    input: Credentials & { purpose: 'invite' | 'recovery'; code: string },
    signal: AbortSignal,
  ): Promise<void>
  recoverySettings(signal: AbortSignal): Promise<RecoverySettings>
  saveRecovery(input: RecoveryChoice, signal: AbortSignal): Promise<{ method: RecoveryMethod; code: string }>
  failure(error: unknown): { message: string; expired: boolean; rejected: boolean }
}
