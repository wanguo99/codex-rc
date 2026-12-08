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
  async function snapshot(directory) {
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
    await collect(directory)
    if (!files.has('/index.html')) throw new Error('Build frontend before running browser tests.')
    return files
  }
  let files = await snapshot(root)
  const requests = []
  const server = createServer((request, response) => {
    const path = new URL(request.url, 'http://127.0.0.1').pathname
    const name = path === '/' || path === '/central/' ? '/index.html' : path.replace(/^\/central\//, '/')
    let body = files.get(name)
    if (!body) return response.writeHead(404).end()
    const ext = name.slice(name.lastIndexOf('.'))
    const contentType = mime[ext] || 'application/octet-stream'
    let encoding = ''
    if (/^\/assets\/[A-Za-z0-9_-]+-[A-Za-z0-9_-]{8,}\.(?:js|css)$/.test(name)) {
      response.setHeader('Cache-Control', 'public, max-age=31536000, immutable')
      response.setHeader('Vary', 'Accept-Encoding')
      const accepted = (request.headers['accept-encoding'] || '').split(',').map((item) => item.trim())
      for (const [suffix, value] of [
        ['br', 'br'],
        ['gz', 'gzip'],
      ]) {
        if (!accepted.includes(value) || !files.has(name + '.' + suffix)) continue
        body = files.get(name + '.' + suffix)
        encoding = value
        response.setHeader('Content-Encoding', encoding)
        break
      }
    } else {
      response.setHeader('Cache-Control', 'no-store')
    }
    requests.push({ path, encoding, contentType })
    response.setHeader('Content-Type', contentType)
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
    requests,
    async switchBuild(path) {
      files = await snapshot(path)
    },
    close: () =>
      new Promise((resolve, reject) => server.close((error) => (error ? reject(error) : resolve()))),
  }
}
