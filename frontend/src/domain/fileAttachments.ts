import { limits } from './composer'

export type FileAttachment = { name: string; content: string }

const invalidName = /[\\/\u0000-\u001f\u007f]/
const binaryContent = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/
const binaryFormat = /\.(?:pdf|docx?|xlsx?|pptx?|od[tsp]|zip)$/i
const encoder = new TextEncoder()

export function attachmentSize(file: FileAttachment) {
  return encoder.encode(file.content).length + encoder.encode(file.name).length
}

export async function readTextAttachment(file: {
  name: string
  size: number
  arrayBuffer(): Promise<ArrayBuffer>
}): Promise<FileAttachment> {
  if (file.size > limits.textFileBytes) throw new RangeError('文件超过附件大小限制。')
  const name = file.name.trim()
  if (!name || Array.from(name).length > 120 || invalidName.test(name)) throw new Error('文件名无效。')
  if (binaryFormat.test(name)) throw new Error('请选择 UTF-8 文本文件。')
  let content: string
  try {
    content = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
  } catch {
    throw new Error('请选择 UTF-8 文本文件。')
  }
  if (!content.trim() || binaryContent.test(content)) throw new Error('请选择非空的 UTF-8 文本文件。')
  return { name, content }
}

export function formatFileAttachment(file: FileAttachment) {
  return `文件附件 ${file.name}\n${file.content}`
}
