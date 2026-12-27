// Keep the public import stable while feature modules migrate to their own ports.
import type { components } from './generated-api-v2'
export type ApiSchema<T extends keyof components['schemas']> = components['schemas'][T]
export * from './adapters/http/client'
