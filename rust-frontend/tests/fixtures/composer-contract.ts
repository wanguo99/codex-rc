// Keep generated wire types at the test boundary. The domain's configurable
// limits and the prompt port must still match both sides of the v2 contract.
import type { components, paths } from '../../src/generated-api-v2'
import type { limits } from '../../src/domain/composer'
import type { PromptSnapshot } from '../../src/ports/prompts'

type Compatible<A, B> = [A, B] extends [B, A] ? true : false
type Check<T extends true> = T
type Prompts = paths['/api/v2/prompts']

export type ComposerContract = [
  Check<Compatible<typeof limits, components['schemas']['MessageLimits']>>,
  Check<Compatible<PromptSnapshot, Prompts['get']['responses'][200]['content']['application/json']>>,
  Check<Compatible<PromptSnapshot, Prompts['put']['requestBody']['content']['application/json']>>,
  Check<Compatible<PromptSnapshot, Prompts['put']['responses'][200]['content']['application/json']>>,
]
