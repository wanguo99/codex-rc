import { check } from './check.mjs'

export async function install(path, stored, calls) {
  if (path !== '/') return
  const entry = 'W24-350'
  const text = await stored.get('/').clone().text()
  check(
    entry,
    [[...stored.keys()], calls.slice(0, 2), text.includes('data-codex-startup') && text.includes('id="app"')],
    [
      ['/'],
      [
        ['fetch', '/', 'no-store'],
        ['put', '/'],
      ],
      true,
    ],
  )
  const icons = 'W24-352'
  check(icons, calls.slice(2), [
    ['add', '/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png'],
    'skip',
  ])
}

export async function rejected(response, calls, stored) {
  const text = await response.text()
  const id = !response.ok
    ? 'W24-353'
    : response.headers.get('content-type') !== 'text/html'
      ? 'W24-356'
      : text.includes('id="app"')
        ? 'W24-354'
        : text.includes('data-codex-startup')
          ? 'W24-355'
          : null
  if (!id) return
  check(id, [stored.size, calls], [0, [['fetch', '/', 'no-store']]])
}

export function activate(calls) {
  const retire = 'W24-358'
  check(retire, calls.filter(Array.isArray), [
    ['retire', 'codex-rc-static-before'],
    ['retire', 'codex-rc-static-other'],
  ])
  const claim = 'W24-359'
  check(claim, [calls.length, calls.indexOf('claim')], [3, 2])
}

export function bypass(path, calls, result) {
  const id = {
    'https://other.invalid/assets/module.js': 'W24-361',
    '/assets/file.js': 'W24-362',
    '/api/v2/notifications': 'W24-363',
    '/api/v2/auth/session': 'W24-363',
    '/login': 'W24-364',
    '/other': 'W24-365',
    '/central/': 'W24-365',
    '/assets/boot.js?rev=1': 'W24-366',
    '/manifest.webmanifest': 'W24-367',
  }[path]
  if (!id) return
  check(id, [result, calls], [undefined, []])
}

export async function network(path, suffix, stored, calls) {
  if (path !== '/') return
  const id = suffix ? 'W24-369' : 'W24-368'
  const cached = stored.get(path).clone()
  check(
    id,
    [
      calls.slice(-2),
      [...stored.keys()],
      cached.status,
      (await cached.text()).includes('data-codex-startup'),
    ],
    [
      [
        ['fetch', path + suffix, undefined],
        ['put', path],
      ],
      [path],
      200,
      true,
    ],
  )
}

export async function fallback(path, fail, cached, stored, calls) {
  let id
  try {
    const response = fail()
    id = response.status === 503 ? 'W24-374' : 'W24-375'
  } catch {
    id = 'W24-376'
  }
  const body = await cached.text()
  check(
    id,
    [cached.status, body === (await stored.get(path).clone().text()), calls.at(-1), [...stored.keys()]],
    [200, true, ['fetch', path + 'login', undefined], [path]],
  )
}

export async function asset(path, type, stored, calls, count, hit) {
  const id = path.includes('.js')
    ? 'W24-379'
    : path.endsWith('.css')
      ? 'W24-380'
      : path.startsWith('/icons/')
        ? 'W24-381'
        : 'W24-382'
  check(
    id,
    [hit.status, hit.headers.get('content-type'), await hit.text(), calls.length, stored.has(path)],
    [200, type, path, count, true],
  )
  const first = 'W24-383'
  check(first, calls.slice(-2), [
    ['fetch', path, undefined],
    ['put', path],
  ])
  if (path.includes('?')) {
    const query = 'W24-384'
    check(query, await Promise.all(['/assets/a.js', path].map((key) => stored.get(key).clone().text())), [
      '/assets/a.js',
      path,
    ])
  }
}
export function invalid(path, result, stored, calls) {
  const id = {
    '/assets/a.js': 'W24-386',
    '/assets/b.css': 'W24-387',
    '/icons/icon.svg': 'W24-388',
    '/assets/font.woff': 'W24-389',
  }[path]
  check(
    id,
    [calls.slice(-2), result.status, result.headers.get('Cache-Control'), stored.has(path)],
    [
      [
        ['delete', path],
        ['fetch', path, undefined],
      ],
      502,
      'no-store',
      false,
    ],
  )
}

export function icons({ apple, images }) {
  const small = 'W24-344'
  check(small, images[0], ['/icons/icon-192.png', 192, 192, 'image/png', 'any', '192x192'])
  const large = 'W24-345'
  check(large, images[1], ['/icons/icon-512.png', 512, 512, 'image/png', 'any maskable', '512x512'])
  const home = 'W24-346'
  check(
    home,
    [apple, images.find(([path]) => path === apple)?.slice(1, 4)],
    ['/icons/icon-192.png', [192, 192, 'image/png']],
  )
}
