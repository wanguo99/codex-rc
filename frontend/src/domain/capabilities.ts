export type Permission = 'read' | 'message' | 'approve' | 'manage' | 'model' | 'delete' | 'devices'
export type FeatureAvailability =
  { kind: 'hidden' } | { kind: 'disabled'; reason: string } | { kind: 'enabled' }

// Only verified deployment capabilities and permissions can expose a control.
// A supported and authorized control can remain visible during disconnection.
export function availability(
  supported: boolean,
  permitted: boolean,
  disabledReason?: string,
): FeatureAvailability {
  if (!supported || !permitted) return { kind: 'hidden' }
  if (disabledReason) return { kind: 'disabled', reason: disabledReason }
  return { kind: 'enabled' }
}
