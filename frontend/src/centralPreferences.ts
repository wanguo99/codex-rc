import { useScopedPreferences } from './workspace/preferencesStore'
import { centralPreferences } from './adapters/central'

export const useCentralPreferences = () => useScopedPreferences(centralPreferences)
