import { limits } from '../../domain/composer'
import { attachmentSize, readTextAttachment, type FileAttachment } from '../../domain/fileAttachments'

const imageTypes = ['image/png', 'image/jpeg', 'image/webp']

// Bound each inline raster independently of the original-file upload limit.
// Decode serially and release the temporary pixels before processing the next file.
async function imageData(file: Blob) {
  if (file.size > limits.imageSourceBytes)
    throw new RangeError('原图超过大小限制（' + limits.imageSourceBytes / 1000000 + ' MB）')
  if (!imageTypes.includes(file.type)) throw new Error('图片仅支持 PNG、JPEG、WebP。')
  const img = await createImageBitmap(file).catch(() => {
    throw new Error('无法解码图片，请检查文件。')
  })
  const canvas = document.createElement('canvas')
  try {
    const w = img.width,
      h = img.height
    const max = Math.min(1_000_000, limits.imageSourceBytes)
    let ratio = Math.min(1, Math.sqrt(4_000_000 / (w * h)), 4096 / Math.max(w, h))
    let data: Blob = file
    if (ratio < 1 || file.size > max) {
      const ctx = canvas.getContext('2d')
      if (!ctx) throw new RangeError('无法压缩图片')
      for (let i = 0; i < 5; i++) {
        canvas.width = Math.max(1, Math.floor(w * ratio))
        canvas.height = Math.max(1, Math.floor(h * ratio))
        ctx.fillStyle = '#fff'
        ctx.fillRect(0, 0, canvas.width, canvas.height)
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
        const result = await new Promise<Blob | null>((resolve) =>
          canvas.toBlob(resolve, 'image/jpeg', i ? 0.8 : 0.9),
        )
        if (!result) throw new RangeError('无法压缩图片')
        data = result
        if (data.size <= max) break
        ratio *= 0.75
      }
      if (data.size > max) throw new RangeError('压缩后图片仍过大')
    }
    return await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(String(reader.result))
      reader.onerror = () => reject(new Error('图片读取失败'))
      reader.readAsDataURL(data)
    })
  } finally {
    img.close()
    canvas.width = canvas.height = 0
  }
}

export async function prepareAttachments(
  picked: Blob[],
  images: string[],
  files: FileAttachment[],
  replace: number | null,
  valid: () => boolean,
) {
  const overflow: { file: File; reason: string }[] = []
  let remaining = limits.textFileBytes - files.reduce((sum, file) => sum + attachmentSize(file), 0)
  let error = ''
  for (const blob of picked) {
    if (!valid()) break
    const file =
      blob instanceof File
        ? blob
        : new File([blob], 'paste-' + crypto.randomUUID() + '.' + blob.type.split('/')[1], {
            type: blob.type,
          })
    try {
      if (replace !== null || file.type.startsWith('image/')) {
        if (replace === null && images.length >= limits.imageCount)
          throw new RangeError('图片最多 ' + limits.imageCount + ' 张')
        const data = await imageData(file)
        if (replace === null) images.push(data)
        else images[replace] = data
      } else {
        if (files.length >= limits.fileCount) throw new RangeError('文本最多 ' + limits.fileCount + ' 个')
        const tooLarge =
          '文本附件合计超限（含文件名，最多 ' + limits.textFileBytes.toLocaleString() + ' 字节）'
        if (file.size > remaining) throw new RangeError(tooLarge)
        const text = await readTextAttachment(file)
        const bytes = attachmentSize(text)
        if (bytes > remaining) throw new RangeError(tooLarge)
        remaining -= bytes
        files.push(text)
      }
    } catch (e) {
      if (e instanceof RangeError && file.size && file.size <= limits.projectFileBytes)
        overflow.push({ file, reason: e.message })
      else
        error =
          file.size > limits.projectFileBytes
            ? '文件超过工程上传上限。'
            : e instanceof Error && !(e instanceof DOMException)
              ? e.message
              : '无法读取图片。'
    }
  }
  return { overflow, error }
}
