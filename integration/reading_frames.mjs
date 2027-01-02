  await latest.evaluate((button) => {
    button.addEventListener(
      'click',
      () => {
        const node = document.querySelector('.transcript')
        const frames = []
        const measure = () => {
          const height = node.scrollHeight
          const top = node.scrollTop
          const viewport = node.clientHeight
          return [height - top - viewport, height, top, viewport]
        }
        const state = (window.tailSampling = { measure, frames, stop: false })
        const step = () => {
          if (state.stop || frames.length >= 360) return
          frames.push(measure())
          requestAnimationFrame(step)
        }
        step()
      },
      { once: true, capture: true },
    )
  })
