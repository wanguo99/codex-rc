import { limits } from '../../domain/composer'
const rasterTypes = ['image/png', 'image/jpeg', 'image/webp']
export function pastedFiles(data: DataTransfer | null) {
  if (!data) return []
  // Prefer one list so browsers exposing both do not attach each file twice.
  if (data.files?.length) return Array.from(data.files)
  return Array.from(data.items ?? [])
    .filter((item) => item.kind === 'file')
    .map((item) => item.getAsFile())
    .filter((file): file is File => !!file)
}

export async function readComposerClipboard(allowFiles: boolean) {
  const clipboard = navigator.clipboard
  if (allowFiles && clipboard?.read) {
    try {
      const items = await clipboard.read()
      const files: Blob[] = []
      let plain: Blob | undefined
      for (const item of items) {
        const type =
          rasterTypes.find((candidate) => item.types.includes(candidate)) ??
          item.types.find((candidate) => candidate.startsWith('image/')) ??
          (item.types.includes('text/plain') ? 'text/plain' : item.types[0])
        if (!type) continue
        const blob = await item.getType(type)
        if (blob instanceof File || type.startsWith('image/')) files.push(blob)
        else if (type === 'text/plain') plain ??= blob
        if (files.length > limits.imageCount + limits.fileCount) break
      }
      if (files.length) return { text: '', files }
      if (plain) return { text: await plain.text(), files }
    } catch {
      // Text-only clipboard access may still work if rich reads are denied.
    }
  }
  if (!clipboard?.readText) throw new Error('Clipboard unavailable')
  return { text: await clipboard.readText(), files: [] as Blob[] }
}
