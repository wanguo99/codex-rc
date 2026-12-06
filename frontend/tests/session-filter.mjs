// Adapt the test actions to the two-stage filter. Legacy archive tests can
// continue to operate their original independent selectors.
export function sessionFilter(page, kind, legacyLabel) {
  if (legacyLabel) return page.getByLabel(legacyLabel, { exact: true })
  const type = page.getByLabel('筛选类型', { exact: true })
  const value = page.getByLabel('筛选值', { exact: true })
  return {
    async selectOption(option) {
      if ((await type.inputValue()) !== kind) await type.selectOption(kind)
      return value.selectOption(option)
    },
    async inputValue() {
      return (await type.inputValue()) === kind ? value.inputValue() : kind === 'status' ? 'all' : ''
    },
  }
}
