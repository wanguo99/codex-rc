// Each observer watches one element. A single callback can contain both the
// departure and return of that element during a scroll or a layout change.
export function observeVisibility(
  element: Element,
  update: (visible: boolean) => void,
  options?: IntersectionObserverInit,
) {
  const observer = new IntersectionObserver((entries) => {
    const latest = entries.at(-1)
    if (latest) update(latest.isIntersecting)
  }, options)
  observer.observe(element)
  return observer
}
