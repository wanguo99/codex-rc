import { check } from './check.mjs'

export async function selected(p, key) {
  const [id, name] = {
    ArrowLeft: ['W24-484', 'Tailscale'],
    ArrowRight: ['W24-485', 'Linux 平台'],
    Home: ['W24-486', 'Linux 平台'],
    End: ['W24-487', 'Tailscale'],
    ArrowDown: ['W24-488', 'Linux 平台'],
  }[key]
  const current = p.getByRole('tab', { selected: true })
  check(
    id,
    [
      await current.innerText(),
      await current.evaluate((el) => el === document.activeElement && el.tabIndex === 0),
      await p.getByRole('tabpanel', { name, exact: true }).isVisible(),
    ],
    [name, true, true],
  )
  if (key === 'Home')
    await p.evaluate(() =>
      document.addEventListener(
        'keydown',
        (e) => {
          window.guideKey = [e.key, e.defaultPrevented]
        },
        { once: true },
      ),
    )
  if (key === 'ArrowDown') {
    check(id, await p.evaluate(() => window.guideKey), ['ArrowDown', false])
  }
}

export async function chapter(platform, block, index, title, text, words) {
  const section = {
    Linux: [
      ['W24-489', 'Ubuntu / Debian', 'Fedora / RHEL', '设备 IP'],
      ['W24-490', 'SSH 密码', 'authorized_keys'],
      ['W24-491', '共享后台恢复会话'],
      ['W24-492', '查看会话', '主机指纹'],
      ['W24-493', 'SSH', '后台'],
    ],
    Windows: [
      null,
      ['W24-512', 'authorized_keys', '核对主机指纹'],
      ['W24-513', '共享后台恢复会话'],
      ['W24-514', '验证并连接', '查看会话'],
      ['W24-515', 'SSH', '后台'],
    ],
    FRP: [
      null,
      ['W24-534', 'frps.toml', 'frps verify'],
      ['W24-535', 'frpc.toml', 'frpc verify'],
      ['W24-536', 'systemd', 'SSH 授权'],
    ],
    Tailscale: [null, ['W24-554', 'Serve', 'CA'], ['W24-555', 'HTTPS']],
  }[platform][index]
  if (!section) return
  const [id, ...signs] = section
  const heading = await block.getByRole('heading').innerText()
  check(
    id,
    [
      await block.isVisible(),
      heading.trim().endsWith(title),
      [...words, ...signs].filter((word) => !text.includes(word)),
    ],
    [true, true, []],
  )
}

export async function external(p, anchor, name, target, traffic) {
  const platform = (await p.getByRole('tab', { selected: true }).innerText()).trim()
  const id = {
    'Linux 平台': {
      'Codex CLI 官方安装说明': 'W24-508',
      'Codex RC 项目文档': 'W24-509',
      'OpenSSH 官方安装文档': 'W24-510',
    },
    'Windows 平台': {
      '微软 Windows SSH 密钥配置文档': 'W24-529',
      'Codex CLI 官方安装说明': 'W24-530',
      'Codex RC 项目文档': 'W24-531',
      'OpenSSH 官方安装文档': 'W24-532',
    },
    FRP: { 'FRP 官方下载': 'W24-549', 官方安装: 'W24-550', 配置与校验: 'W24-551', 'TLS 配置': 'W24-552' },
    Tailscale: {
      'Tailscale 官方下载': 'W24-563',
      'Linux 安装': 'W24-564',
      'Serve 配置': 'W24-565',
      'HTTPS 证书': 'W24-566',
      访问控制: 'W24-567',
    },
  }[platform][name]
  check(
    id,
    [
      await anchor.isVisible(),
      await anchor.evaluate((el) => [el.getAttribute('href'), el.target, Array.from(el.relList).sort()]),
      traffic,
    ],
    [true, ['https://' + target, '_blank', ['noopener', 'noreferrer']], []],
  )
}

export async function failure(p, status, trigger) {
  const id = 'W24-571'
  check(
    id,
    [await status.innerText(), await trigger.textContent(), await p.locator('textarea').count()],
    ['复制失败，请手动选择文字', '复制', 0],
  )
}
export async function observeFallback(p) {
  await p.evaluate(() => {
    const copy = document.execCommand
    document.execCommand = function (action) {
      const el = document.activeElement
      window.temporary = [el.tagName, el.readOnly, el.selectionStart, el.selectionEnd]
      document.execCommand = copy
      return copy(action)
    }
  })
}
export async function fallback(p, trigger, code) {
  const legacy = 'W24-570'
  const text = await code.textContent()
  check(
    legacy,
    [
      await p.evaluate(() => [window.temporary, window.legacyCopy]),
      await p.locator('textarea').count(),
      await trigger.evaluate((el) => el === document.activeElement),
    ],
    [[['TEXTAREA', true, 0, text.length], text], 0, true],
  )
  const copied = 'W24-569'
  check(
    copied,
    [await trigger.textContent(), await trigger.getAttribute('aria-label')],
    ['已复制', '复制示例命令'],
  )
}
export async function reset(trigger) {
  const id = 'W24-569'
  check(id, [await trigger.textContent(), await trigger.getAttribute('aria-label')], ['复制', '复制示例命令'])
}
export function diagnostics(info, ua, touch) {
  const [browser, system] = {
    'Windows Chrome Safari Edg': ['Edge', 'Windows'],
    'Linux Firefox': ['Firefox', 'Linux'],
    'iPhone Safari FxiOS': ['Firefox', 'iOS'],
    'Linux Android Chrome Safari': ['Chrome', 'Android'],
    'iPad CriOS Safari': ['Chrome', 'iOS'],
    'Linux Chromium': ['Chrome', 'Linux'],
    'Macintosh Safari': ['Safari', touch > 1 ? 'iOS' : 'macOS'],
    sample: ['其他', '其他'],
  }[ua]
  const client = 'W24-585'
  check(client, [info[1], info.join('').includes('fixture-only')], ['浏览器：' + browser, false])
  const os = 'W24-586'
  check(os, [info.length, info[2]], [3, '系统：' + system])
}
