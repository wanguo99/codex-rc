import type { LifecyclePort } from '../../ports/lifecycle'

// Expose only the scoped directory actions used by the picker. Wire
// parameters and return types stay with the lifecycle port.
export interface DirectorySource {
  read: LifecyclePort['readDirectories']
  browse: LifecyclePort['browseDirectories']
  mkdir: LifecyclePort['createDirectory']
  notSent(error: unknown): boolean
}
