export function tableTsv(rows: string[][]): string {
  // Keep copied cells inert when pasted into a spreadsheet.
  return rows
    .map((row) =>
      row
        .map((value) => {
          const text = value.replace(/[\t\r\n]+/g, ' ')
          return /^\s*[=+\-@]/.test(text) ? "'" + text : text
        })
        .join('\t'),
    )
    .join('\n')
}
