import type { PlanToolsPort } from '../../ports/planTools'

export const planToolsPort: PlanToolsPort = {
  settings: () => import('./planTool'),
  release: () => import('./planRelease'),
}
