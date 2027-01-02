// All writes are confined to a new disposable registry. Credentials never enter reports.
const scenarios = {
  account: () => import('./account_pair.mjs'),
  // Extra delivery-only scenarios have independent reports. The original cases
  // still require timeout handling, delayed delivery and malformed reply recovery.
  'link-entry': () => import('./account_links_pair.mjs').then((m) => m.linkEntry()),
  'invite-delivery': () => import('./invitation_pair.mjs').then((m) => m.delivery()),
  'recovery-delivery': () => import('./issued_recovery_pair.mjs').then((m) => m.delivery()),
  links: () => import('./account_links_pair.mjs').then((m) => m.full()),
  invitations: () => import('./invitation_pair.mjs').then((m) => m.full()),
  administration: () => import('./administration_pair.mjs'),
  members: () => import('./admin_members_pair.mjs'),
  recovery: () => import('./issued_recovery_pair.mjs').then((m) => m.full()),
  deadline: () => import('./recovery_deadline_pair.mjs'),
}
const scenario = scenarios[process.env.RC_FE11_REGISTRY]
delete process.env.RC_FE11_REGISTRY
await scenario()
