// Keep the normal browser journeys on the full v2 response. Malformed and
// previous-version responses are supplied only by their individual tests.
export function fixtureDeployment({
  sshTerminal = false,
  coreSessionsOnly = false,
  messageLimits = {},
} = {}) {
  return {
    apiVersion: 2,
    sshTerminal,
    coreSessionsOnly,
    messageLimits: {
      messageChars: 64000,
      imageCount: 10,
      imageSourceBytes: 20_000_000,
      fileCount: 10,
      textFileBytes: 1024 ** 2,
      projectFileBytes: 1024 ** 3,
      ...messageLimits,
    },
  }
}
