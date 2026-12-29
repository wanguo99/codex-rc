// Only publish deployment capabilities after the shared-login check succeeds.
export type Deployment = Readonly<{ messageLimits: unknown; sshTerminal: boolean }>
export type DeploymentPort = (signal: AbortSignal) => Promise<Deployment>
