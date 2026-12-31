import type { ModelCatalog, ModelOption, PermissionCatalog, SettingsCommand } from './usage'

const named = (id: unknown) => typeof id === 'string' && id.trim().length > 0

// A catalog may come from an independent reader. Check the fields the form
// uses to construct commands before exposing any option from that reader.
export function modelOptions(catalog: ModelCatalog) {
  if (!Array.isArray(catalog?.items)) throw new Error('模型目录不可用。')
  const items = catalog.items.filter((item) => named(item?.model))
  const valid =
    (catalog.available === undefined || catalog.available === true || !catalog.items.length) &&
    items.every(
      (option) =>
        (option.supportedReasoningEfforts == null ||
          (Array.isArray(option.supportedReasoningEfforts) &&
            option.supportedReasoningEfforts.every((e) => named(e?.reasoningEffort)))) &&
        (option.serviceTiers == null ||
          (Array.isArray(option.serviceTiers) &&
            option.serviceTiers.every(
              (tier) => named(tier?.id) && (tier.name == null || typeof tier.name === 'string'),
            ))),
    )
  if (!valid) throw new Error('模型目录不可用。')
  return items.map((item) => (named(item.displayName) ? item : { ...item, displayName: item.model }))
}

export function permissionOptions(catalog: PermissionCatalog) {
  if (
    !Array.isArray(catalog?.items) ||
    (catalog.current != null && !named(catalog.current)) ||
    !catalog.items.every((p) => named(p?.id) && typeof p.allowed === 'boolean') ||
    new Set(catalog.items.map((p) => p.id)).size !== catalog.items.length
  )
    throw new Error('权限模式不可用。')
  return catalog
}

export const fastOption = (model?: ModelOption) =>
  model?.serviceTiers?.find(
    (tier) => ['fast', 'priority'].includes(tier.id.toLowerCase()) || tier.name?.toLowerCase() === 'fast',
  )
export const supportsEffort = (model: ModelOption | undefined, effort: string) =>
  !!model?.supportedReasoningEfforts?.some((entry) => entry.reasoningEffort === effort)

// An absent tier preserves the server choice. Only a change to empty clears
// it. Never send permission, collaboration or unsupported reasoning fields.
export function modelSettings(
  option: ModelOption,
  effort: string,
  tier: string,
  initialTier: string,
): Extract<SettingsCommand, { model: string }> {
  const changed = tier !== initialTier && (!tier || tier === fastOption(option)?.id)
  return {
    kind: 'settings',
    model: option.model,
    ...(effort && supportsEffort(option, effort) ? { effort } : {}),
    ...(changed ? { serviceTier: tier || null } : {}),
  }
}
