// Compress only Vite's public, fingerprinted JS/CSS assets; never API responses.
import { readdir, readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { brotliCompressSync, gzipSync, gunzipSync } from 'node:zlib'
import { gzipAsync } from '@gfx/zopfli'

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
  // Spend extra build time only on the largest static bundles. This is
  // standard gzip, with no additional code or decoder on the client.
  if (bytes.length >= 128 * 1024) {
    const packed = await gzipAsync(bytes, { numiterations: 3 })
    if (!gunzipSync(packed).equals(bytes)) throw new Error('Invalid compressed asset: ' + name)
    if (packed.length < gzip.length) gzip = packed
  }
  if (bytes.length - gzip.length < 96) continue
  const brotli = brotliCompressSync(bytes)
  await writeFile(path + '.gz', gzip)
  if (bytes.length - brotli.length >= 96) await writeFile(path + '.br', brotli)
}
