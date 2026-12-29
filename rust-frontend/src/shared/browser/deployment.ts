import { inject, type InjectionKey } from 'vue'

export const terminalEnabled: InjectionKey<boolean> = Symbol()
export const useTerminalEnabled = () => inject(terminalEnabled, false)
