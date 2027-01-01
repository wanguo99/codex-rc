import { getWhenAvailable, request } from '../http/client'
import type { EnvironmentScope, SessionRef } from '../../domain/scope'

export const get = <T>(path: string, signal: AbortSignal) =>
  request<T>('/api/v2' + path, undefined, 'GET', signal)
export const getWorkspace = <T>(
  path: string,
  signal: AbortSignal,
  onBusy?: () => void,
  onFirstDispatch?: () => void,
) => getWhenAvailable<T>('/api/v2' + path, signal, onBusy, onFirstDispatch)
export const targetPath = (target: string) => '/targets/' + encodeURIComponent(target)
export const threadPath = (ref: SessionRef) =>
  targetPath(ref.target) + '/threads/' + encodeURIComponent(ref.threadId)
export function matchesEnvironment(scope: EnvironmentScope, value: { targetId: string; epoch: string }) {
  return value.targetId === scope.target && value.epoch === scope.epoch
}
export function checkThread(
  ref: SessionRef,
  value: { targetId: string; epoch: string; threadId: string },
  message = '会话连接已变化。',
) {
  if (!matchesEnvironment(ref, value) || value.threadId !== ref.threadId) throw new Error(message)
}
