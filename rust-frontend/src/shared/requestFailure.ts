import { connectionText } from '../connectionText'

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly operationId?: string,
    public readonly transientRead = false,
    public readonly code?: string,
    public readonly requestId?: string,
    public readonly phase?: string,
    public readonly nextAction?: string,
    public readonly retryAfterMs?: number,
    public readonly stub = false,
  ) {
    super(
      [
        connectionText(message),
        operationId && ([0, 409].includes(status) || status >= 500) ? '（操作 ID：' + operationId + '）' : '',
        requestId ? '（请求 ID：' + requestId + '）' : '',
      ].join(''),
    )
  }
}

// Only H091 can revoke the selected thread during answer preflight.
// A control, operation receipt or submission failure has a different scope.
export class InteractionDenied extends ApiError {}

// A status alone cannot distinguish validation from an unavailable post-write receipt.
export function definitelyNotSent(error: unknown) {
  return (
    error instanceof ApiError &&
    error.phase === 'before_dispatch' &&
    error.nextAction === 'correct' &&
    !!error.code &&
    error.code !== 'OPERATION_ID_CONFLICT'
  )
}

export function temporaryTranscriptFailure(error: unknown): error is ApiError {
  return (
    error instanceof ApiError &&
    !error.stub &&
    (error.transientRead || error.status === 429 || error.status >= 500)
  )
}

// A full Web rate window also returns 429. Only read-slot contention
// carries a short, explicit retry interval.
export function readRetryDelay(error: unknown) {
  if (!(error instanceof ApiError) || error.status !== 429 || error.stub) return
  const wait = error.retryAfterMs
  return wait && wait <= 3000 ? wait : undefined
}
