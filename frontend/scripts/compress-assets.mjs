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
  if (bytes.length < 1024) continue
  await Promise.all([
    writeFile(path + '.gz', gzipSync(bytes, { level: 9 })),
    writeFile(path + '.br', brotliCompressSync(bytes)),
  ])
}
