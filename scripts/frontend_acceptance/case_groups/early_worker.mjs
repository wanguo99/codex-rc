import { check } from './check.mjs'

const list = ['list', { type: 'window', includeUncontrolled: true }]
const message = (ticket) => ['message', { type: 'rc-open-notice', ticket }]
const verify = (ticket = '') => [
  'get',
  '/api/v2/notifications' + (ticket ? '/open/' + ticket : ''),
  {
    cache: 'no-store',
    credentials: 'same-origin',
    headers: ticket
      ? { 'X-RC-Device': 'fixture', 'X-RC-Notification-Check': 'display' }
      : { 'X-RC-Device': 'fixture' },
    redirect: 'error',
  },
]
const show = (body, ticket = '') => [
  'show',
  'Codex RC',
  { body, icon: '/icons/icon-192.png', tag: ticket || 'test', data: { ticket } },
]

export function display(calls, body, ticket) {
  const id = 'W24-414'
  check(id, calls[0], verify(ticket))
  const event = 'W24-418'
  check(event, calls.slice(1), [show(body, ticket)])
}

export function testNotice(calls) {
  const id = 'W24-415'
  check(id, calls[0], verify())
  const event = 'W24-419'
  check(event, calls.slice(1), [show('测试通知已送达')])
}
export function opened(calls, origin) {
  const id = 'W24-435'
  check(id, calls.slice(2), [['close'], list, ['open', origin + '/']])
}

export function invalid(value, calls) {
  const id =
    'body' in value
      ? 'W24-409'
      : 'device' in value
        ? 'W24-410'
        : typeof value.ticket !== 'string'
          ? 'W24-411'
          : 'W24-412'
  check(id, calls, [])
}
export function malformed(calls) {
  const id = 'W24-413'
  check(id, calls, [])
}
export function denied(calls, sample) {
  const id = 'W24-416'
  check(id, calls, [verify(sample), verify()])
}

export function reused(path, current, calls, ticket) {
  const first = 'W24-424'
  check(first, calls.slice(0, 2), [['close'], list])
  const id = { '/': 'W24-425', '/login': 'W24-426' }[path]
  if (!id) return
  check(id, calls.slice(2), [['closed'], ['focus', current], message(ticket)])
}
export async function excluded(service, ticket) {
  // Each invalid window alone must yield to the next eligible entry.
  for (const [id, path, attributes] of [
    ['W24-429', 'https://external.invalid/', {}],
    ['W24-430', '/outside', {}],
    ['W24-431', '/login', { frameType: 'nested' }],
    [
      'W24-432',
      '/',
      {
        focus: async () => {
          throw Error('closed')
        },
      },
    ],
  ]) {
    const { calls, add, click } = service()
    add(path, attributes)
    add('/login?next=1')
    add('/?older')
    await click(ticket)
    check(id, calls, [['close'], list, ['focus', '/login?next=1'], message(ticket)])
  }
}
