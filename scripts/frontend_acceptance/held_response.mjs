// The listener must be armed before the action. If the action itself fails,
// closing the page can reject the wait before its caller reaches the await.
export function heldResponse(promise) {
  const outcome = promise.then(
    (response) => ({ response }),
    (error) => ({ error }),
  )
  return async () => {
    const result = await outcome
    if ('error' in result) throw result.error
    return result.response
  }
}
