// Freeze the tested public build for the entire browser lifetime. This prevents
// a concurrent local build from changing a reload midway through a regression.
import { createServer } from 'node:http'
import { readdir, readFile } from 'node:fs/promises'
import { join } from 'node:path'

const mime = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.webmanifest': 'application/manifest+json',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.ico': 'image/x-icon',
}

export async function createFixtureAssetServer(root) {
  const files = new Map()
  async function collect(dir, prefix = '') {
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const file = join(dir, entry.name)
      const name = prefix + '/' + entry.name
      if (entry.isDirectory()) await collect(file, name)
      else if (entry.isFile()) files.set(name, await readFile(file))
      else throw new Error('Unexpected fixture asset: ' + name)
    }
  }
  await collect(root)
  if (!files.has('/index.html')) throw new Error('Build frontend before running browser tests.')
  const server = createServer((request, response) => {
    const path = new URL(request.url, 'http://127.0.0.1').pathname
    const name = path === '/' || path === '/central/' ? '/index.html' : path
    const body = files.get(name)
    if (!body) return response.writeHead(404).end()
    const ext = name.slice(name.lastIndexOf('.'))
    response.setHeader('Content-Type', mime[ext] || 'application/octet-stream')
    response.end(body)
  })
  await new Promise((resolve, reject) => {
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      server.off('error', reject)
      resolve()
    })
  })
  return {
    origin: 'http://127.0.0.1:' + server.address().port,
    close: () =>
      new Promise((resolve, reject) => server.close((error) => (error ? reject(error) : resolve()))),
  }
}
