// Exercise the current contract on both backends, leaving the e568f091 gap probe available.
import { client, verify } from './interaction_pair.mjs'
import { narrow, pair } from './registry_fixture.mjs'

await pair(() => client(false, (a) => client(narrow, (b) => verify(a, b, true))))
