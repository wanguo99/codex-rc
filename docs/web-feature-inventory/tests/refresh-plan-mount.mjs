// TaskProgress normally owns this per-window map. Make it in the same realm as Vue.
export const mountPlan = (page, props, events = []) =>
  page.evaluate(
    ([props, events]) =>
      window.mount('workspace/TaskPlan.vue', { ...props, expansion: new Map() }, {}, events),
    [props, events],
  )
