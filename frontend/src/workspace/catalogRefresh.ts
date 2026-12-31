import { mergeCatalogPage, type CatalogPage } from '../domain/environment'
export async function runCatalogRefresh(
  allowed: ReadonlySet<string>,
  priority: string | undefined,
  currentRefresh: () => boolean,
  readTarget: (target: string) => Promise<void>,
) {
  const queue = [...allowed].sort((a, b) => Number(b === priority) - Number(a === priority)).values()
  const worker = async () => {
    for (const target of queue) {
      if (!currentRefresh()) return
      await readTarget(target)
    }
  }
  await Promise.all(Array.from({ length: Math.min(3, allowed.size) }, worker))
}
export async function continueCatalog(
  page: CatalogPage,
  count: number,
  read: (page: CatalogPage, cursor: string) => Promise<CatalogPage | undefined>,
  publish: (page: CatalogPage) => void,
  current: () => boolean,
) {
  const seen = new Set<string>()
  for (let i = 1; i < count && page.nextCursor; i++) {
    const cursor: string = page.nextCursor
    if (seen.has(cursor)) throw new Error('会话分页未推进')
    seen.add(cursor)
    const next = await read(page, cursor)
    if (!next || !current()) return
    page = mergeCatalogPage(page, next)
    publish(page)
  }
}
