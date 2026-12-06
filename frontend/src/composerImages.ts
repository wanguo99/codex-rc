// Clipboard and file picker attachments share the same limits. The server still
// validates and re-encodes the actual raster data before forwarding anything.
export const MAX_DRAFT_IMAGES = 2
const MAX_IMAGE_BYTES = 1_000_000
const rasterTypes = ['image/png', 'image/jpeg', 'image/webp']
export const imageLimitMessage = '每条消息最多附带两张图片。'
export const imageTypeMessage = '仅支持不超过 1 MB 的 PNG/JPEG/WebP 图片。'

export function validDraftImage(image: Blob) {
  return image.size > 0 && image.size <= MAX_IMAGE_BYTES && rasterTypes.includes(image.type)
}

export function readDraftImage(image: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(new Error('图片读取失败，请重新选择。'))
    reader.readAsDataURL(image)
  })
}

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
        if (images.length > MAX_DRAFT_IMAGES) break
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
