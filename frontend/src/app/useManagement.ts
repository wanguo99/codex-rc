import { connectionPort } from '../adapters/v2/connections'
import { enrollmentPort } from '../adapters/v2/enrollment'
import { administrationPort } from '../adapters/v2/administration'
import { useAdministration, type AdministrationContext } from '../features/administration'

// Wire the lazy management panel here so its ports stay outside the login shell.
export function useManagement(context: AdministrationContext, expired: () => void) {
  const administration = useAdministration(administrationPort, context, expired)
  return { administration, enrollmentPort, connectionPort }
}
