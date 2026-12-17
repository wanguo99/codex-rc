import { limits } from './domain/composer'
const rasterTypes = ['image/png', 'image/jpeg', 'image/webp']
export function pastedImages(data: DataTransfer | null) {
  if (!data) return []
  const items = Array.from(data.items ?? [])
    .filter((item) => item.kind === 'file' && item.type.startsWith('image/'))
    .map((item) => item.getAsFile())
    .filter((file): file is File => !!file)
  // Some browsers expose clipboard files only via DataTransfer.files.
  return items.length ? items : Array.from(data.files).filter((file) => file.type.startsWith('image/'))
}

export async function readComposerClipboard(allowImages: boolean) {
  const clipboard = navigator.clipboard
  if (allowImages && clipboard?.read) {
    try {
      const items = await clipboard.read()
      const images: Blob[] = []
      for (const item of items) {
        const type =
          rasterTypes.find((candidate) => item.types.includes(candidate)) ??
          item.types.find((candidate) => candidate.startsWith('image/'))
        if (type) images.push(await item.getType(type))
        // Read at most one extra item to report the attachment count limit.
        if (images.length > limits.imageCount) break
      }
      if (images.length) return { text: '', images }
      const plain = items.find((item) => item.types.includes('text/plain'))
      if (plain) return { text: await (await plain.getType('text/plain')).text(), images }
    } catch {
      // Text-only clipboard access may still work if rich reads are denied.
    }
  }
  if (!clipboard?.readText) throw new Error('Clipboard unavailable')
  return { text: await clipboard.readText(), images: [] as Blob[] }
}
