import type { Deployment, DeploymentPort } from '../../ports/deployment'

type Startup = {
  probe: DeploymentPort
  unavailable: (error: unknown) => void
  prepare: () => Promise<(deployment: Deployment) => void>
}

// One shell, one in-flight probe pair and one mount for the page's lifetime.
// The public shell may load while the deployment is offline. Never publish
// capabilities from a timed out probe or retry a failed UI import here.
export function createStartup({ probe, unavailable, prepare }: Startup) {
  let startup: Promise<void> | undefined
  async function run() {
    const shell = prepare().then(
      (mount) => ({ mount }),
      (error: unknown) => ({ error }),
    )
    let delay = 500
    let ready: Deployment
    for (;;) {
      const controller = new AbortController()
      const timeout = setTimeout(() => controller.abort(), 12000)
      try {
        ready = await probe(controller.signal)
        controller.signal.throwIfAborted()
        break
      } catch (error) {
        unavailable(error)
      } finally {
        controller.abort()
        clearTimeout(timeout)
      }
      await new Promise<void>((resolve) => setTimeout(resolve, delay))
      delay = Math.min(5000, delay * 2)
    }
    const result = await shell
    if ('error' in result) throw result.error
    result.mount(ready)
  }
  return () => (startup ??= run())
}
