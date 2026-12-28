import type { StandaloneCatalogPort } from '../../ports/models'
import { deviceLifetime, request } from '../http/client'

export const standaloneCatalogs: StandaloneCatalogPort = {
  deviceLifetime,
  readModels: (base, signal) => request(base + '/models', undefined, 'GET', signal),
  readProfiles: (base, signal) => request(base + '/permission-profiles', undefined, 'GET', signal),
}
