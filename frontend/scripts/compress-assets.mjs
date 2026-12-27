// Compress only Vite's public, fingerprinted JS/CSS assets; never API responses.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { brotliCompressSync, gzipSync } from 'node:zlib'

const directory = fileURLToPath(new URL('../dist/assets/', import.meta.url))
for (const name of await readdir(directory)) {
  if (!/^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*-[A-Za-z0-9_-]{8,}\.(js|css)$/.test(name)) continue
  const path = join(directory, name),
    bytes = await readFile(path)
  // Small shared modules can compress well. Require enough savings for
  // Content-Encoding and the extra files in the embedded build.
  // Different deflate block sizes suit repetitive CSS and compact JS.
  // Keep the existing encoding unless an alternative is strictly shorter.
  let gzip = gzipSync(bytes, { level: 9 })
  if (bytes.length >= 16384) {
    for (const memLevel of [6, 7, 9]) {
      const encoded = gzipSync(bytes, { level: 8, memLevel })
      if (encoded.length < gzip.length) gzip = encoded
    }
  }
  if (bytes.length - gzip.length < 96) continue
  const brotli = brotliCompressSync(bytes)
  await writeFile(path + '.gz', gzip)
  if (bytes.length - brotli.length >= 96) await writeFile(path + '.br', brotli)
}
