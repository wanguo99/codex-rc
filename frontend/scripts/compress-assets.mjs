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
  const gzip = gzipSync(bytes, { level: 9 })
  if (bytes.length - gzip.length < 96) continue
  const brotli = brotliCompressSync(bytes)
  await writeFile(path + '.gz', gzip)
  if (bytes.length - brotli.length >= 96) await writeFile(path + '.br', brotli)
}
