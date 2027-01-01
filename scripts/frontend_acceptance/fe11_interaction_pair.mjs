// Require delivery of every synthetic prompt. A missing native response fails the positive gate.
import { narrow, pair } from './registry_fixture.mjs'
import { client } from './interaction_pair.mjs'

const { verify } =
  process.env.RC_TEST_SYNTHETIC_PANEL === 'topics'
    ? await import('./interaction_async_pair.mjs')
    : await import('./interaction_async_answers_pair.mjs')
await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b, true))))
