// Local engineering guard. Only inspect a clean Vite dist, not retained
// production assets from older clients.
import assert from 'node:assert/strict'
import { readdir, stat } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../dist/', import.meta.url))
const assetDir = join(root, 'assets')
const names = await readdir(assetDir)
const mathFonts = names.filter((name) => name.startsWith('KaTeX_'))
assert.ok(
  mathFonts.length > 0 && mathFonts.every((name) => name.endsWith('.woff2')),
  'Expected only WOFF2 math fonts',
)
const known = [
  'index',
  'theme-bootstrap',
  'startApp',
  'RcApp',
  'SessionWorkspace',
  'sessionPreferences',
  'composerStatus',
  'transcriptStore',
  'terminalControls',
  'mathRenderer',
  'SshTerminal',
  'TaskProgress',
  'SessionMenuEditor',
  'planControls',
  'PlanRelease',
  'DeleteCheck',
  'NotificationPanel',
  'FlowchartPreview',
  'ImageViewer',
  'ReplyNavigation',
  'flowchartWorker',
]
const groups = new Map()
let jsCssRaw = 0
for (const name of names.filter((name) => /\.(?:js|css)$/.test(name))) {
  const raw = (await stat(join(assetDir, name))).size
  const encoded = name + '.gz'
  const wire = names.includes(encoded) ? (await stat(join(assetDir, encoded))).size : raw
  const group = name === 'boot.js' ? 'boot' : (known.find((key) => name.startsWith(key + '-')) ?? name)
  const entry = groups.get(group) ?? { raw: 0, gzip: 0, js: 0 }
  entry.raw += raw
  entry.gzip += wire
  if (name.endsWith('.js')) {
    assert.ok(raw <= 507_000, name + ' exceeds the 507 kB raw JS chunk budget')
    entry.js++
  }
  groups.set(group, entry)
  jsCssRaw += raw
}
// Keep the shell, workspace, and on-demand renderers independently budgeted.
for (const key of ['boot', ...known]) {
  assert.equal(groups.get(key)?.js, 1, 'Expected one script for ' + key)
}
const sum = (keys) => keys.reduce((total, key) => total + groups.get(key).gzip, 0)
const html = (await stat(join(root, 'index.html'))).size
// The on-demand navigation chunk includes the existing jump controls.
// Allow 3 kB for the slider in each aggregate that includes it.
const sliderAllowance = 3000
// Per-session popup exceptions, management and notification filtering.
// Swipe shortcut, mute indicator and approval focus after verification or modal changes.
const routingAllowance = 2500 + 1500 + 500
// Isolate the mode/clock row and the on-demand proposal/goal dialogs. Count
// both initial chunks together against the existing compressed workspace cap.
const composerAllowance = 8_000
// Creation choices, receipts, dated checklist, native usage refresh, and
// the idle-only revision editor (including original text and restore).
// Resize grip, saved dimensions and stage disclosures in the lazy plan window.
const progressAllowance = 28_000 + 4_800 + 4_000 + 1_700 + 1_200
// The sortable editor loads only on explicit customization. Keep its budget
// separate from the non-task workspace and the initial transfer caps.
const menuEditor = 10_500
// The existing menu, command journal, API adapter and their guards stay in
// the workspace. Bound their growth separately from the task components.
// Keep the release review lazy, outside the shared target setting and the
// initial workspace. Only the waiting status and manual restore need both.
// Also account for scoped checklist receipts, timeout recovery and regeneration.
const planControls = 8_700 + 350 + 1_700 + 2_300
// The short-screen review dialog, cancellation feedback and unload guidance
// are loaded only after opening the tool settings for an attached thread.
const planRelease = 5_000 + 2_000
// Guards, receipts, live wait, scoped history lookup and the synced stage order selector.
const planIntegration = 5_000 + 1_800 + 1_600 + 650
const planGrowth =
  composerAllowance + progressAllowance - 19_000 + planIntegration + planControls + planRelease
const nonTerminal = jsCssRaw - groups.get('SshTerminal').raw - groups.get('ImageViewer').raw
const mobileRailSwipe = 650 // Reuse the chat gesture handler, including the drawer and backdrop transitions.
// Account controls for the chat shortcuts and the swipe destination, including
// the inert plan preview. Keep all individual chunks and transfer caps fixed.
const chatPreferences = 1_600
// Project directory binding, per-file checks and the expired confirmation UI.
// INT-055/054 add 1,891 raw bytes and 502 gzip bytes over the original Web.
// Count this once per affected aggregate, keeping individual chunk limits.
const uploadConfirmation = 2_100
// Keep the read-only menu controller separate from the lazy terminal emulator.
const terminalInventory = 2_800
// The mobile keyboard ships only in SshTerminal. Keep the initial workspace
// and aggregate non-terminal caps unchanged.
const terminalKeyboard = 7_000
const terminalControls = 6_000 + terminalInventory + terminalKeyboard
const terminalList = 6_700
// Ordered WSS recovery, a bounded history window and reloadable page metadata.
const recoveryWindow = 11_800
// Mobile dock spacing and the independently bundled preference retry controller.
const mobilePreferenceRecovery = 1_500
const timelineAndDiagnostics = 6_000
// On-demand delete inspection, scoped image handoff and history recovery.
const deletionAndRecovery = 11_000
const additions =
  menuEditor +
  chatPreferences +
  progressAllowance +
  planControls +
  planRelease +
  composerAllowance +
  planIntegration +
  terminalControls +
  terminalList +
  recoveryWindow +
  mobilePreferenceRecovery +
  uploadConfirmation +
  timelineAndDiagnostics +
  deletionAndRecovery
// Local allowances for the checklist, compact mode and preserving the reading
// position on return. Pending writes in the controls also suspend swipe-back.
// None of these per-chunk allowances increase aggregate limits.
const planWindow = 3_000 + 700 + 1_000
const checks = {
  deleteCheckRaw: { actual: groups.get('DeleteCheck').raw, max: 5500 },
  deleteCheck: { actual: sum(['DeleteCheck']), max: 2900 },
  taskProgressRaw: { actual: groups.get('TaskProgress').raw, max: progressAllowance + planWindow },
  taskProgress: { actual: sum(['TaskProgress']), max: 13_100 + 400 + 1_400 + 400 + 400 + 150 },
  menuEditorRaw: { actual: groups.get('SessionMenuEditor').raw, max: menuEditor },
  menuEditor: { actual: sum(['SessionMenuEditor']), max: 4_900 },
  planControlsRaw: { actual: groups.get('planControls').raw, max: planControls + 250 },
  planControls: { actual: sum(['planControls']), max: 4_400 + 100 + 750 + 850 },
  planReleaseRaw: { actual: groups.get('PlanRelease').raw, max: planRelease },
  planRelease: { actual: sum(['PlanRelease']), max: 2_500 + 1_100 },
  composerStatusRaw: { actual: groups.get('composerStatus').raw, max: composerAllowance },
  nonTerminalWithoutTasksRaw: {
    actual:
      nonTerminal -
      groups.get('SessionMenuEditor').raw -
      groups.get('TaskProgress').raw -
      groups.get('composerStatus').raw -
      groups.get('planControls').raw -
      groups.get('PlanRelease').raw,
    max:
      1_430_000 -
      8679 +
      planIntegration +
      mobileRailSwipe +
      terminalList +
      recoveryWindow +
      uploadConfirmation,
  },
  replyNavigationRaw: { actual: groups.get('ReplyNavigation').raw, max: 4600 },
  replyNavigation: { actual: sum(['ReplyNavigation']), max: 2300 },
  bootstrap: { actual: html + sum(['boot', 'index', 'theme-bootstrap']), max: 10_000 },
  loginShell: { actual: html + sum(['boot', 'index', 'theme-bootstrap', 'startApp', 'RcApp']), max: 90_000 },
  workspace: { actual: sum(['SessionWorkspace', 'sessionPreferences', 'composerStatus']), max: 190_000 },
  sessionPreferencesRaw: { actual: groups.get('sessionPreferences').raw, max: 5_000 },
  sessionPreferences: { actual: sum(['sessionPreferences']), max: 2_300 },
  // These controllers load with the workspace. Keep the aggregate visible when
  // code moves between the independently budgeted chunks.
  workspaceWithControllers: {
    actual: sum([
      'SessionWorkspace',
      'sessionPreferences',
      'composerStatus',
      'transcriptStore',
      'terminalControls',
    ]),
    max: 200_000 + 500 + 500, // Preferences and project upload confirmation.
  },
  transcriptStoreRaw: { actual: groups.get('transcriptStore').raw, max: 21_500 },
  transcriptStore: { actual: sum(['transcriptStore']), max: 8_700 },
  terminalListRaw: { actual: groups.get('terminalControls').raw, max: terminalList },
  terminalList: { actual: sum(['terminalControls']), max: 3_100 },
  mathRenderer: { actual: sum(['mathRenderer']), max: 100_000 },
  terminal: { actual: sum(['SshTerminal']), max: 95_000 + 2_500 },
  terminalRaw: { actual: groups.get('SshTerminal').raw, max: 355_000 + terminalControls },
  notificationsRaw: { actual: groups.get('NotificationPanel').raw, max: 6_000 },
  notifications: { actual: sum(['NotificationPanel']), max: 3_300 },
  // The gesture viewer is fetched only on thumbnail activation. Budget it separately
  // while keeping the previous aggregate limits for all other modules.
  imageViewerRaw: { actual: groups.get('ImageViewer').raw, max: 5_000 },
  imageViewer: { actual: sum(['ImageViewer']), max: 2_800 },
  nonTerminalRaw: {
    actual: nonTerminal,
    max:
      1_396_000 +
      menuEditor +
      mobileRailSwipe +
      chatPreferences +
      sliderAllowance +
      routingAllowance +
      progressAllowance +
      planControls +
      planRelease +
      composerAllowance +
      planIntegration +
      terminalList +
      recoveryWindow +
      mobilePreferenceRecovery +
      uploadConfirmation +
      timelineAndDiagnostics +
      deletionAndRecovery,
  },
  pageJsCssRaw: {
    actual: jsCssRaw - groups.get('flowchartWorker').raw,
    max:
      1_660_000 +
      planGrowth +
      chatPreferences +
      terminalList +
      recoveryWindow +
      mobilePreferenceRecovery +
      uploadConfirmation +
      terminalInventory +
      terminalKeyboard +
      menuEditor,
  },
  flowchartWorkerRaw: { actual: groups.get('flowchartWorker').raw, max: 155_000 },
  flowchart: { actual: sum(['FlowchartPreview', 'flowchartWorker']), max: 68_000 },
  jsCssRaw: { actual: jsCssRaw, max: 1_755_000 + sliderAllowance + routingAllowance + additions },
  otherJsCssRaw: {
    actual: jsCssRaw - groups.get('ImageViewer').raw,
    max: 1_750_000 + sliderAllowance + routingAllowance + additions + 200, // Restored plan overview.
  },
}
async function countBytes(dir) {
  let total = 0
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) total += await countBytes(path)
    else if (entry.isFile()) total += (await stat(path)).size
    else throw new Error('Unexpected build entry: ' + entry.name)
  }
  return total
}
checks.cleanDist = { actual: await countBytes(root), max: 3_400_000 }
console.log(JSON.stringify(checks, null, 2))
for (const [name, { actual, max }] of Object.entries(checks)) {
  assert.ok(actual <= max, name + ' exceeds its local build budget')
}
console.log('PASS local clean-build size budgets')
