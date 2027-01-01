export type PromptSnapshot = { revision: number; items: string[] }
export interface PromptPort {
  readonly restoredEvent: string
  read(signal: AbortSignal): Promise<PromptSnapshot>
  save(snapshot: PromptSnapshot): Promise<PromptSnapshot>
}
