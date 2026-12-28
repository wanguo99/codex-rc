// W18-712. The previous west history can be in either the old or new east batch.
// Keep the original test and exercise both orders with explicit publication barriers.
import assert from 'node:assert/strict'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'
import { withWorkspaceFixture } from '../../frontend/tests/workspace/fixture.mjs'
import { loginWorkspace } from '../../frontend/tests/workspace/login.mjs'

const base = '/api/v2/targets'
const detail = '**/targets/west/threads/shared/interactions'
const tick = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))

function barrier() {
  const gate = Promise.withResolvers()
  let blocked = false
  return {
    async hold() {
      blocked = true
      await gate.promise
    },
    async entered() {
      const signal = AbortSignal.timeout(9000)
      while (!blocked) await delay(10, undefined, { signal })
    },
    observed: () => blocked,
    wait: gate.promise,
    release: gate.resolve,
  }
}

async function verified(page, target, resource, epoch) {
  const reply = await page.waitForResponse(
    (r) =>
      r.request().method() === 'GET' && new URL(r.url()).pathname === base + '/' + target + '/' + resource,
  )
  assert.equal(reply.status(), 200)
  const body = await reply.json()
  assert.equal(body.targetId, target)
  assert.equal(body.epoch, epoch)
  if (resource !== 'preferences')
    assert.equal(
      body.threads.some((t) => t.id === 'shared'),
      true,
    )
}

for (const overlap of [false, true]) {
  for (const status of [403, 404]) {
    test(`W18-712 · west ${status} · east changes ${overlap ? 'during' : 'before'} the held directory`, () =>
      withWorkspaceFixture(
        async (ctx) => {
          const { page, controls, versions, sessionRow } = ctx
          page.setDefaultTimeout(9000)
          await Promise.all([
            verified(page, 'east', 'threads', versions.east.epoch),
            verified(page, 'west', 'threads', versions.west.epoch),
            loginWorkspace(ctx),
          ])
          const row = sessionRow('项目 B')
          const peer = sessionRow('项目 A')
          const card = page.locator('.reader-inline-interaction .request-card')
          const input = page.getByLabel('会话消息输入', { exact: true })
          const previous = barrier()
          const stale = barrier()
          const replacement = barrier()
          const fresh = barrier()
          const east = barrier()
          const preferences = barrier()
          let denied = false
          let switched = false
          await page.route(
            /\/api\/v2\/targets(?:\/(?:east|west)\/(?:active-threads|threads|preferences|pending))?(?:\?|$)/,
            async (route) => {
              const path = new URL(route.request().url()).pathname.slice(base.length)
              if (route.request().method() === 'GET') {
                if (denied && !path) await replacement.hold()
                else if (denied && path === '/west/active-threads') await fresh.hold()
                else if (denied && path.startsWith('/west/')) await fresh.wait
                else if (path === '/west/active-threads' && overlap) await previous.hold()
                else if (path === '/west/threads' && switched) await stale.hold()
                else if (path === '/east/active-threads' && switched) await east.hold()
                else if (path === '/east/preferences' && switched) await preferences.hold()
              }
              return route.fallback()
            },
          )

          async function verifyPeer() {
            await east.entered()
            assert.equal(await peer.count(), 0)
            const current = ['active-threads', 'threads'].map((name) =>
              verified(page, 'east', name, versions.east.epoch),
            )
            east.release()
            await Promise.all([...current, preferences.entered()])
            // The first ordering read cannot keep current rows hidden indefinitely.
            await peer.waitFor()
            assert.equal(await peer.count(), 1)
            const read = verified(page, 'east', 'preferences', versions.east.epoch)
            preferences.release()
            await read
            await tick(page)
            assert.equal(await peer.count(), 1)
          }
          const warning = page.getByText('会话授权已变化，正在重新核对目录。', { exact: true })
          async function isolated() {
            assert.equal(await row.count(), 0)
            assert.equal(await card.count(), 0)
            assert.equal(await warning.isVisible(), true)
            assert.equal(await input.count(), 0)
            assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
            assert.equal(controls.liveSelection?.scope ?? null, null)
            assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
          }
          try {
            // The first WSS publication starts a refresh in the old east epoch.
            const prior = verified(page, 'east', 'threads', versions.east.epoch)
            const west = overlap ? previous.entered() : verified(page, 'west', 'threads', versions.west.epoch)
            ctx.publish()
            await Promise.all([prior, west])
            await row.locator('.thread-row').click()
            await card.waitFor()
            await controls.waitForLiveSelection('west', 'shared')
            await input.fill('此草稿必须随撤权清理')
            assert.equal(await peer.count(), 1)
            switched = true
            versions.east.epoch = 'east-two'
            ctx.publish()
            await peer.waitFor({ state: 'detached' })
            previous.release()
            await stale.entered()
            if (!overlap) await verifyPeer()
            assert.equal(await input.inputValue(), '此草稿必须随撤权清理')
            await page.route(detail, (route) => {
              denied = true
              return route.fulfill({ status, json: { detail: 'denied' } })
            })
            const refused = page.waitForResponse(
              (r) => r.url().endsWith('/west/threads/shared/interactions') && r.status() === status,
            )
            versions.west.revision++
            ctx.publish()
            assert.equal((await refused).status(), status)
            await warning.waitFor()
            assert.equal(await row.count(), 0)
            stale.release()
            // A simultaneous operations check also calls GET /targets. Observe only
            // the post-denial request, then require the replacement west projection.
            await replacement.entered()
            await tick(page)
            await isolated()
            if (overlap) {
              assert.equal(east.observed(), false)
              assert.equal(preferences.observed(), false)
              assert.equal(await peer.count(), 0)
            } else assert.equal(await sessionRow('项目 A').count(), 1)
            replacement.release()
            await fresh.entered()
            if (overlap) await verifyPeer()
            await tick(page)
            await isolated()
            assert.equal(await sessionRow('项目 A').count(), 1)
            await page.unroute(detail)
            const restored = ['active-threads', 'threads'].map((name) =>
              verified(page, 'west', name, versions.west.epoch),
            )
            fresh.release()
            await Promise.all(restored)
            await row.waitFor()
            await warning.waitFor({ state: 'detached' })
            assert.equal(await page.evaluate(() => !!history.state?.codexRcOpenSession), false)
            await row.locator('.thread-row').click()
            await card.waitFor()
            assert.equal(await input.inputValue(), '')
            assert.deepEqual([ctx.commandWrites, ctx.interactionWrites], [[], []])
          } finally {
            for (const gate of [previous, stale, replacement, fresh, east, preferences]) gate.release()
          }
        },
        { holdVersions: () => true, personal: { revision: 1, settings: { autoInteractionPopup: false } } },
      ))
  }
}
