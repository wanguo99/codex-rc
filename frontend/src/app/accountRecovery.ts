export function invitationLink(username: string, code: string) {
  const url = new URL('/', location.origin)
  url.hash = new URLSearchParams({ account: 'invite', ...(username ? { username } : {}), code }).toString()
  return url.href
}
