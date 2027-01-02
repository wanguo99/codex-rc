export type SshPlatform = 'linux' | 'windows'
export type Endpoint = { address: string; port: number; linuxUser: string }
export type Registration = Endpoint & { label: string; socketPath: string }
export type Pending = Registration & { id: string }
export type Approval = Pending & { hostFingerprint: string }
export type SshInput =
  | { method: 'password'; password: string; remember: boolean }
  | { method: 'private_key'; privateKey: string; passphrase: string | null }
export type HostInspection =
  | { platform: SshPlatform }
  | { platform: SshPlatform | 'unknown'; confirmationId: string; fingerprint: string }
export type DirectRegistration = Endpoint & {
  label: string
  platform: SshPlatform
  confirmationId?: string
  fingerprint?: string
  credential: SshInput
}
export type EnrollmentDirectory = {
  approvals: Approval[]
  pending: Pending[]
  requestsUnavailable: boolean
  selfService: boolean
  windowsAvailable: boolean
  firstUseAvailable: boolean
  canRememberPassword: boolean
}
export interface EnrollmentPort {
  directory(signal: AbortSignal): Promise<EnrollmentDirectory>
  inspect(endpoint: Endpoint, signal: AbortSignal): Promise<HostInspection>
  enroll(input: DirectRegistration, signal: AbortSignal): Promise<{ ready?: string; createFirst: boolean }>
  register(input: Registration, signal: AbortSignal): Promise<string | null>
  claim(id: string, signal: AbortSignal): Promise<void>
  cancel(id: string, signal: AbortSignal): Promise<void>
  failure(error: unknown): { expired: boolean; message: string }
}
