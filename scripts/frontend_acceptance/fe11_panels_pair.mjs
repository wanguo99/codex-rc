// Require complete approval contexts and current question versions on both services.
import { narrow, pair } from './registry_fixture.mjs'
import { client } from './interaction_pair.mjs'

const { verify } =
  process.env.RC_FE11_PANEL === 'forms'
    ? await import('./interaction_forms_pair.mjs')
    : await import('./interaction_context_pair.mjs')
await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b, true))))
