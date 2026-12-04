import type { SessionRef } from './domain/scope'
import type { Pending } from './domain/session'

export type RequestScopeStatus = 'ready' | 'waiting' | 'done' | 'gone'

export type RequestSource = {
  scope: SessionRef
  title: string
  environment?: string
  keys: readonly string[]
  revision: number
}

export type RequestWindowSnapshot = {
  pending: Pending[]
  needsAttention: boolean
  permitted: boolean
  messagePermitted: boolean
  complete: boolean
  blocked: boolean
}

export type PendingDraft = {
  values: Record<string, string>
  candidates: Record<string, string>
  choice?: string
}
