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
  let handleApi
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1:' + server.address().port)
    const path = url.pathname
    if (handleApi && path.startsWith('/api/')) {
      try {
        const chunks = []
        for await (const chunk of request) chunks.push(chunk)
        const payload = Buffer.concat(chunks)
        await handleApi({
          request: () => ({
            url: () => url.href,
            method: () => request.method,
            headers: () => request.headers,
            postDataBuffer: () => payload,
            postDataJSON: () => JSON.parse(payload.toString('utf8')),
          }),
          fulfill: async ({ status = 200, json, body }) => {
            response
              .writeHead(status, {
                'Cache-Control': 'no-store',
                'Content-Type': json === undefined ? 'text/plain' : 'application/json',
              })
              .end(json === undefined ? body : JSON.stringify(json))
          },
          beginPartialJson: () => {
            response.writeHead(200, { 'Content-Type': 'application/json', 'Content-Length': '100' })
            response.write('{"authenticated":')
          },
          abort: async () => response.destroy(),
        })
      } catch (error) {
        response.destroy(error)
      }
      return
    }
    const name = ['/', '/login', '/central/', '/central/login'].includes(path)
      ? '/index.html'
      : path === '/central/sw.js'
        ? '/sw.js'
        : path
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
    serveApi(handler) {
      handleApi = handler
    },
    async switchBuild(path) {
      files = await snapshot(path)
    },
    close: () =>
      new Promise((resolve, reject) => server.close((error) => (error ? reject(error) : resolve()))),
  }
}
