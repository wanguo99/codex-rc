import assert from 'node:assert/strict'

// Synthetic clipboard only: realistic PNG raster, no live clipboard contents.
const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC'

export async function pasteImage(input, type = 'image/png', tooLarge = false) {
  assert.equal(
    await input.evaluate(
      (element, { png, type, tooLarge }) => {
        const files = new DataTransfer()
        const data = tooLarge
          ? new Uint8Array(tooLarge === 'corrupt' ? 12 : 20_000_001)
          : Uint8Array.from(atob(png), (c) => c.charCodeAt(0))
        files.items.add(new File([data], 'fixture-image', { type }))
        files.items.add('clipboard image metadata', 'text/plain')
        const event = new ClipboardEvent('paste', { clipboardData: files, bubbles: true, cancelable: true })
        // Firefox strips synthetic files from the native ClipboardEvent constructor.
        // Supply the same isolated DataTransfer explicitly to exercise the handler.
        if (!event.clipboardData?.files.length)
          Object.defineProperty(event, 'clipboardData', { value: files })
        return element.dispatchEvent(event)
      },
      { png, type, tooLarge },
    ),
    false,
    'Image paste must intercept the native text/URL fallback',
  )
}

// The workspace must preserve the draft and keep images local until a send.
export async function assertClipboardImageDraft(page) {
  const input = page.getByLabel('会话消息输入')
  const attachment = page.locator('.attachment-preview')
  const thumbnails = attachment.locator('.attachment-thumb')
  const before = await input.inputValue()
  await pasteImage(input, 'image/svg+xml')
  await page.getByText('图片仅支持 PNG、JPEG、WebP。', { exact: true }).waitFor()
  assert.equal(await thumbnails.count(), 0)
  await pasteImage(input, 'image/png', 'corrupt')
  await page.getByText('无法解码图片，请检查文件。').waitFor()
  await pasteImage(input, 'image/png', true)
  const offer = page.getByRole('dialog', { name: '附件超限' })
  await offer.getByText(/原图超过大小限制/).waitFor()
  await offer.getByRole('button', { name: '取消' }).click()
  assert.equal(await thumbnails.count(), 0)
  await pasteImage(input)
  await page.getByRole('button', { name: '预览图片 1', exact: true }).waitFor()
  assert.equal(await input.inputValue(), before)
  // Also exercise explicit Paste when the browser allows rich clipboard reads.
  await page.evaluate((data) => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        read: async () => [
          {
            types: ['image/png'],
            getType: async () =>
              new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type: 'image/png' }),
          },
        ],
      },
    })
  }, png)
  try {
    await page.getByRole('button', { name: '粘贴文字、图片或文件', exact: true }).click()
    await page.getByRole('button', { name: '预览图片 2', exact: true }).waitFor()
    assert.equal(await input.inputValue(), before)
  } finally {
    await page.evaluate(() => delete navigator.clipboard)
  }
  for (let i = 3; i <= 10; i++) {
    await pasteImage(input)
    await thumbnails.nth(i - 1).waitFor()
  }
  await pasteImage(input)
  await offer.getByText(/图片最多 10 张/).waitFor()
  await offer.getByRole('button', { name: '取消' }).click()
  assert.equal(await thumbnails.count(), 10)
  for (let i = 10; i > 2; i--)
    await attachment.getByRole('button', { name: '移除', exact: true }).last().click()
  await attachment.getByRole('button', { name: '移除', exact: true }).last().click()
  await page.getByRole('button', { name: '预览图片 2', exact: true }).waitFor({ state: 'detached' })
  assert.equal(await thumbnails.count(), 1)
}
