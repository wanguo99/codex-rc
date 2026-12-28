// Load the concrete terminal protocol only with the authenticated workspace.
export { default } from '../workspace/SessionWorkspace.vue'
export { terminalPort as transport } from '../adapters/terminal/socket'
