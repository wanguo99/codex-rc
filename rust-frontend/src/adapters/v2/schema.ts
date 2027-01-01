import type { components } from '../../generated-api-v2'
export type ApiSchema<T extends keyof components['schemas']> = components['schemas'][T]
