export const sshKeyFileLimit = 16384

export async function readSshKeyFile(input: HTMLInputElement) {
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > sshKeyFileLimit) throw new Error('私钥文件超过 16 KB。')
  try {
    return await file.text()
  } catch {
    throw new Error('无法读取私钥文件。')
  }
}
