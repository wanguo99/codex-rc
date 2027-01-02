// The other device can receive H070 and H091 before it renders the next question.
// Keep the fixture's locator deadline and require the exact text on the front card.
export async function nextLabel(label, title) {
  const expected = label.page().getByText(title, { exact: true })
  try {
    return await label.filter({ visible: true }).and(expected).innerText()
  } catch (error) {
    // A stale card must fail the current W check, even when no next card appeared.
    if (error.name === 'TimeoutError') return null
    throw error
  }
}
