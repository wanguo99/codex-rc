import { test, assert, active, button, component, mount } from './harness.mjs'
import { workbench, phone, gone } from './workbench.mjs'

const tab = (p, name) => p.getByRole('tab', { name, exact: true })
const tutorial = (p) => p.getByRole('dialog', { name: '使用教程', exact: true })

test('桌面从设置打开教程，焦点、切换和四种退出入口', () =>
  workbench(async ({ page: p }) => {
    await button(p, '固定侧栏').click()
    await button(p, '系统设置').click()
    const rail = button(p, '使用教程')
    await rail.click()
    const panel = tutorial(p)
    const close = button(panel, '关闭使用教程')
    await close.waitFor()
    // CHECK guide-desktop
    await active(close)
    assert.equal(await rail.getAttribute('aria-expanded'), 'true')
    assert.equal(await panel.getAttribute('aria-modal'), null)
    await gone(p.getByRole('dialog', { name: '系统设置' }))
    await tab(panel, 'FRP').click()
    await rail.click()
    // CHECK guide-toggle
    await gone(panel)
    await rail.press('Enter')
    await panel.getByRole('tab', { name: 'Linux 平台', selected: true }).waitFor()
    await close.click()
    // CHECK guide-close
    await active(rail)
    await rail.click()
    await tab(panel, 'Tailscale').press('Escape')
    // CHECK guide-esc
    await gone(panel)
    await rail.click()
    await panel.waitFor()
    await p.locator('.workspace-panel-scrim').click({ position: { x: 4, y: 4 } })
    // CHECK guide-mask
    await gone(panel)
  }))

test('手机教程在首尾循环焦点，返回触发按钮并兼容窄屏和横屏', () =>
  workbench(async ({ page: p }) => {
    const open = button(p, '展开导航侧栏')
    await open.tap()
    await button(p, '使用教程').tap()
    const panel = tutorial(p)
    const close = button(panel, '关闭使用教程')
    const last = panel.getByRole('link', { name: /OpenSSH 官方安装文档/ })
    await close.waitFor()
    // CHECK guide-mobile
    assert.equal(await panel.getAttribute('aria-modal'), 'true')
    await close.press('Shift+Tab')
    // CHECK guide-shift-tab
    await active(last)
    await p.keyboard.press('Tab')
    // CHECK guide-tab
    await active(close)
    for (const viewport of [
      { width: 320, height: 670 },
      { width: 712, height: 345 },
    ]) {
      await p.setViewportSize(viewport)
      await tab(panel, 'Tailscale').tap()
      const body = panel.locator('.workspace-panel-body')
      await body.locator('a').last().scrollIntoViewIfNeeded()
      // CHECK guide-scroll
      assert.ok(await body.evaluate((el) => el.scrollTop > 0 && el.scrollWidth <= el.clientWidth + 1))
      assert.ok(await close.isVisible())
    }
    await p.setViewportSize(phone.viewport)
    await close.tap()
    await gone(panel)
    // CHECK guide-mobile-close
    await active(open)
    await open.tap()
    await button(p, '使用教程').tap()
    await panel.waitFor()
    await p.locator('.workspace-panel-scrim').tap({ position: { x: 4, y: 4 } })
    // CHECK guide-mobile-mask
    await gone(panel)
  }, phone))

test('平台页签按左右键、首尾键切换焦点，内容关联当前选项', async (t) => {
  const p = await component(t)
  await mount(p, 'app/ConnectionTutorial.vue')
  const tabs = p.getByRole('tablist', { name: '教程平台' })
  assert.equal(await tabs.getByRole('tab').count(), 4)
  const selected = async (name) => {
    const current = tab(tabs, name)
    await active(current)
    assert.equal(await current.getAttribute('aria-selected'), 'true')
    assert.equal(
      await current.getAttribute('aria-controls'),
      await p.getByRole('tabpanel').getAttribute('id'),
    )
    assert.equal(
      await current.getAttribute('id'),
      await p.getByRole('tabpanel').getAttribute('aria-labelledby'),
    )
    assert.equal(await tabs.locator('[tabindex="0"]').count(), 1)
    assert.equal(await tabs.locator('[tabindex="-1"]').count(), 3)
  }
  await tab(tabs, 'Linux 平台').press('ArrowLeft')
  // CHECK guide-left
  await selected('Tailscale')
  await p.keyboard.press('ArrowRight')
  // CHECK guide-right
  await selected('Linux 平台')
  await p.keyboard.press('End')
  // CHECK guide-end
  await selected('Tailscale')
  await p.keyboard.press('Home')
  // CHECK guide-home
  await selected('Linux 平台')
  await p.keyboard.press('ArrowDown')
  // CHECK guide-ignore
  await selected('Linux 平台')
})

// No shell or network commands are executed. Compare the stub clipboard with the displayed text.
async function openPlatform(t, name, commandCount, linkCount) {
  const p = await component(t)
  const traffic = []
  p.on('request', (req) => {
    const url = new URL(req.url())
    if (url.pathname.startsWith('/api/') || url.origin !== new URL(p.url()).origin) traffic.push(url.pathname)
  })
  await p.evaluate(() => {
    window.copied = []
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async (text) => {
          window.copied.push(text)
        },
      },
    })
  })
  await mount(p, 'app/ConnectionTutorial.vue')
  if (name === 'Linux 平台') await tab(p, 'Windows 平台').click()
  await tab(p, name).click()
  const body = p.getByRole('tabpanel', { name, exact: true })
  await body.waitFor()
  assert.equal(await body.locator('.tutorial-command').count(), commandCount)
  assert.equal(await body.getByRole('link').count(), linkCount)
  const copy = async (label) => {
    const trigger = button(body, '复制' + label + '命令')
    const card = body.locator('.tutorial-command').filter({ has: button(p, '复制' + label + '命令') })
    assert.equal(await trigger.getAttribute('type'), 'button')
    await trigger.click()
    assert.equal(await trigger.textContent(), '已复制')
    assert.ok(
      await card
        .locator('code')
        .evaluate((el) => el.textContent.length > 0 && window.copied.at(-1) === el.textContent),
    )
  }
  const link = async (name, target) => {
    const anchor = body.getByRole('link', { name: name + ' ↗', exact: true })
    assert.equal(await anchor.getAttribute('href'), 'https://' + target)
    assert.equal(await anchor.getAttribute('target'), '_blank')
    assert.equal(await anchor.getAttribute('rel'), 'noopener noreferrer')
  }
  const finish = async () => {
    assert.equal(await p.evaluate(() => window.copied.length), commandCount)
    assert.deepEqual(traffic, [])
  }
  return { copy, link, body, finish }
}

test('Linux 平台 的每个章节、命令卡片及外部文档', async (t) => {
  // CHECK guide-linux-open
  const { body, copy, link, finish } = await openPlatform(t, 'Linux 平台', 14, 3)
  const sections = body.locator('.tutorial-section')
  assert.equal(await sections.count(), 5)
  const section = async (index, title, words) => {
    const block = sections.nth(index)
    assert.ok((await block.getByRole('heading').innerText()).includes(title))
    const text = await block.innerText()
    for (const word of words) assert.ok(text.includes(word), word)
  }
  // CHECK guide-linux-part-1
  await section(0, '安装与启动 SSH', ['已有 SSH', 'VPN'])
  // CHECK guide-linux-part-2
  await section(1, '配置 SSH 身份验证', ['无需以 root', '不要覆盖', '核对主机指纹'])
  // CHECK guide-linux-part-3
  await section(2, '配置 Codex 共享后台', ['Unix Socket', '不会自动迁移', '自定义 CODEX_HOME'])
  // CHECK guide-linux-part-4
  await section(3, '登记并连接设备', ['ssh_known_hosts', '等待部署者核准', '无需再次输入 Web 密码'])
  // CHECK guide-linux-part-5
  await section(4, '常见问题', ['Socket 路径和权限', 'WSL 环境', '没有会话或额度'])
  // CHECK guide-linux-copy-1
  await copy('Ubuntu / Debian')
  // CHECK guide-linux-copy-2
  await copy('Fedora / RHEL 系')
  // CHECK guide-linux-copy-3
  await copy('查看设备 IP 和登录用户')
  // CHECK guide-linux-copy-4
  await copy('生成专用 SSH 密钥')
  // CHECK guide-linux-copy-5
  await copy('授权公钥（示例）')
  // CHECK guide-linux-copy-6
  await copy('SSH 连接检查')
  // CHECK guide-linux-copy-7
  await copy('专用密钥连接检查（私钥所在终端）')
  // CHECK guide-linux-copy-8
  await copy('安装示例（已有 npm）')
  // CHECK guide-linux-copy-9
  await copy('查询 CLI 和后台版本')
  // CHECK guide-linux-copy-10
  await copy('启动共享后台')
  // CHECK guide-linux-copy-11
  await copy('检查控制 Socket')
  // CHECK guide-linux-copy-12
  await copy('共享后台新会话')
  // CHECK guide-linux-copy-13
  await copy('共享后台恢复会话（替换 ID）')
  // CHECK guide-linux-copy-14
  await copy('Linux 主机公钥')
  // CHECK guide-linux-link-1
  await link('Codex CLI 官方安装说明', 'github.com/openai/codex')
  // CHECK guide-linux-link-2
  await link('Codex RC 项目文档', 'github.com/wanguo99/codex-rc#统一工作台')
  // CHECK guide-linux-link-3
  await link('OpenSSH 官方安装文档', 'documentation.ubuntu.com/server/how-to/security/openssh-server/')
  // CHECK guide-linux-offline
  await finish()
})

test('Windows 平台 的每个章节、命令卡片及外部文档', async (t) => {
  // CHECK guide-windows-open
  const { body, copy, link, finish } = await openPlatform(t, 'Windows 平台', 13, 4)
  const sections = body.locator('.tutorial-section')
  assert.equal(await sections.count(), 5)
  const section = async (index, title, words) => {
    const block = sections.nth(index)
    assert.ok((await block.getByRole('heading').innerText()).includes(title))
    const text = await block.innerText()
    for (const word of words) assert.ok(text.includes(word), word)
  }
  // CHECK guide-windows-part-1
  await section(0, '安装与启动 SSH', ['Windows 10/11', '无需安装', '本地用户名部分'])
  // CHECK guide-windows-part-2
  await section(1, '配置 SSH 身份验证', ['Windows Hello PIN', '管理员组账户', 'ACL'])
  // CHECK guide-windows-part-3
  await section(2, '配置 Codex 共享后台', ['非管理员 PowerShell', '无需填写 Socket', '不会自动迁移'])
  // CHECK guide-windows-part-4
  await section(3, '登记并连接设备', ['windows_ssh_known_hosts', '预设 Windows 公钥', '历史会话需要明确恢复'])
  // CHECK guide-windows-part-5
  await section(4, '常见问题', ['CMD 下', 'WSL 环境', '没有会话或额度'])
  // CHECK guide-windows-copy-1
  await copy('管理员 PowerShell')
  // CHECK guide-windows-copy-2
  await copy('检查 Windows 防火墙')
  // CHECK guide-windows-copy-3
  await copy('查看设备 IP 和登录用户')
  // CHECK guide-windows-copy-4
  await copy('生成专用 SSH 密钥')
  // CHECK guide-windows-copy-5
  await copy('SSH 连接检查')
  // CHECK guide-windows-copy-6
  await copy('专用密钥连接检查（私钥所在终端）')
  // CHECK guide-windows-copy-7
  await copy('安装示例（已有 npm）')
  // CHECK guide-windows-copy-8
  await copy('查询 CLI 和后台版本')
  // CHECK guide-windows-copy-9
  await copy('启动共享后台')
  // CHECK guide-windows-copy-10
  await copy('Windows SSH 后台检查')
  // CHECK guide-windows-copy-11
  await copy('共享后台新会话')
  // CHECK guide-windows-copy-12
  await copy('共享后台恢复会话（替换 ID）')
  // CHECK guide-windows-copy-13
  await copy('Windows 主机公钥')
  // CHECK guide-windows-link-1
  await link(
    '微软 Windows SSH 密钥配置文档',
    'learn.microsoft.com/windows-server/administration/openssh/openssh_keymanagement',
  )
  // CHECK guide-windows-link-2
  await link('Codex CLI 官方安装说明', 'github.com/openai/codex')
  // CHECK guide-windows-link-3
  await link('Codex RC 项目文档', 'github.com/wanguo99/codex-rc#统一工作台')
  // CHECK guide-windows-link-4
  await link(
    'OpenSSH 官方安装文档',
    'learn.microsoft.com/windows-server/administration/openssh/openssh_install_firstuse',
  )
  // CHECK guide-windows-offline
  await finish()
})

test('FRP 的每个章节、命令卡片及外部文档', async (t) => {
  // CHECK guide-frp-open
  const { body, copy, link, finish } = await openPlatform(t, 'FRP', 12, 4)
  const sections = body.locator('.tutorial-section')
  assert.equal(await sections.count(), 4)
  const section = async (index, title, words) => {
    const block = sections.nth(index)
    assert.ok((await block.getByRole('heading').innerText()).includes(title))
    const text = await block.innerText()
    for (const word of words) assert.ok(text.includes(word), word)
  }
  // CHECK guide-frp-part-1
  await section(0, '下载与安装 FRP', ['两端下载同一版本', '目标 Codex 设备仍通过 SSH'])
  // CHECK guide-frp-part-2
  await section(1, '配置公网服务器', ['公网服务器', '证书路径', '不要对公网开放'])
  // CHECK guide-frp-part-3
  await section(2, '配置 Codex RC 主机', ['端到端 HTTPS', '现有授权', '配置只允许对应服务用户读取'])
  // CHECK guide-frp-part-4
  await section(3, '保持运行与访问验证', ['不要与已有 FRP', '如果失败', '不代替 Codex RC'])
  // CHECK guide-frp-copy-1
  await copy('查看架构与解压（替换文件名及目录）')
  // CHECK guide-frp-copy-2
  await copy('公网服务器安装 frps')
  // CHECK guide-frp-copy-3
  await copy('Codex RC 主机安装 frpc')
  // CHECK guide-frp-copy-4
  await copy('生成随机 FRP Token')
  // CHECK guide-frp-copy-5
  await copy('frps.toml')
  // CHECK guide-frp-copy-6
  await copy('校验并启动 frps')
  // CHECK guide-frp-copy-7
  await copy('Codex RC HTTPS 配置片段')
  // CHECK guide-frp-copy-8
  await copy('frpc.toml')
  // CHECK guide-frp-copy-9
  await copy('校验并启动 frpc')
  // CHECK guide-frp-copy-10
  await copy('systemd 用户服务')
  // CHECK guide-frp-copy-11
  await copy('启用与检查用户服务')
  // CHECK guide-frp-copy-12
  await copy('外部 HTTPS 验证')
  // CHECK guide-frp-link-1
  await link('FRP 官方下载', 'github.com/fatedier/frp/releases')
  // CHECK guide-frp-link-2
  await link('官方安装', 'gofrp.org/en/docs/setup/')
  // CHECK guide-frp-link-3
  await link('配置与校验', 'gofrp.org/en/docs/features/common/configure/')
  // CHECK guide-frp-link-4
  await link('TLS 配置', 'gofrp.org/en/docs/features/common/network/network-tls/')
  // CHECK guide-frp-offline
  await finish()
})

test('Tailscale 的每个章节、命令卡片及外部文档', async (t) => {
  // CHECK guide-tailscale-open
  const { body, copy, link, finish } = await openPlatform(t, 'Tailscale', 7, 5)
  const sections = body.locator('.tutorial-section')
  assert.equal(await sections.count(), 3)
  const section = async (index, title, words) => {
    const block = sections.nth(index)
    assert.ok((await block.getByRole('heading').innerText()).includes(title))
    const text = await block.innerText()
    for (const word of words) assert.ok(text.includes(word), word)
  }
  // CHECK guide-tailscale-part-1
  await section(0, '下载与安装 Tailscale', ['Linux、Windows、macOS、iOS', '已有连接时先检查状态'])
  // CHECK guide-tailscale-part-2
  await section(1, '配置私有 HTTPS 访问', ['MagicDNS', '先校验配置', '不要开启公开'])
  // CHECK guide-tailscale-part-3
  await section(2, '连接设备与访问验证', ['实际 SSH 端口', '仅访问 Web', 'Serve 状态'])
  // CHECK guide-tailscale-copy-1
  await copy('Linux 安装')
  // CHECK guide-tailscale-copy-2
  await copy('登录并查看网络状态')
  // CHECK guide-tailscale-copy-3
  await copy('Debian / Ubuntu 安装已核验的本地 CA（可选）')
  // CHECK guide-tailscale-copy-4
  await copy('验证本地 HTTPS')
  // CHECK guide-tailscale-copy-5
  await copy('启动私有 HTTPS 代理')
  // CHECK guide-tailscale-copy-6
  await copy('Codex RC HTTPS 配置片段')
  // CHECK guide-tailscale-copy-7
  await copy('检查网络及外部 HTTPS（替换域名）')
  // CHECK guide-tailscale-link-1
  await link('Tailscale 官方下载', 'tailscale.com/download')
  // CHECK guide-tailscale-link-2
  await link('Linux 安装', 'tailscale.com/docs/install/linux')
  // CHECK guide-tailscale-link-3
  await link('Serve 配置', 'tailscale.com/docs/reference/tailscale-cli/serve')
  // CHECK guide-tailscale-link-4
  await link('HTTPS 证书', 'tailscale.com/docs/how-to/set-up-https-certificates')
  // CHECK guide-tailscale-link-5
  await link('访问控制', 'tailscale.com/docs/features/access-control')
  // CHECK guide-tailscale-offline
  await finish()
})

async function restrictedClipboard(p) {
  await p.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: async () => {
          throw new Error('unavailable')
        },
      },
    })
    window.clipFallback = false
    document.execCommand = (action) => {
      if (action === 'copy') window.legacyCopy = document.activeElement.value
      return window.clipFallback
    }
  })
}

test('命令卡允许选择文字，处理剪贴板回退、失败及再次复制后的清理', async (t) => {
  const p = await component(t)
  await p.clock.install({ time: new Date('2026-01-01T00:00:00Z') })
  await p.clock.pauseAt(new Date('2026-01-01T00:00:02Z'))
  await restrictedClipboard(p)
  await mount(p, 'app/TutorialCommand.vue', { label: '示例', command: '文字甲\n文字乙' })
  const code = p.locator('pre')
  // CHECK guide-manual
  assert.equal(
    await code.evaluate((el) => {
      const sel = window.getSelection()
      sel.selectAllChildren(el)
      return getComputedStyle(el).userSelect === 'text' && sel.toString() === el.textContent
    }),
    true,
  )
  const trigger = button(p, '复制示例命令')
  await trigger.press('Enter')
  const status = p.getByRole('status')
  // CHECK guide-error
  assert.equal(await status.innerText(), '复制失败，请手动选择文字')
  await p.clock.runFor(2500)
  assert.equal(await status.count(), 0)
  await p.evaluate(() => (window.clipFallback = true))
  await trigger.press('Space')
  // CHECK guide-legacy
  assert.equal(await p.evaluate(() => window.legacyCopy), '文字甲\n文字乙')
  assert.equal(await p.locator('textarea').count(), 0)
  assert.equal(await trigger.textContent(), '已复制')
  assert.ok(await trigger.evaluate((el) => el === document.activeElement))
  await p.clock.runFor(2000)
  await trigger.press('Enter')
  await p.clock.runFor(2499)
  // CHECK guide-restart
  assert.equal(await trigger.textContent(), '已复制')
  await p.clock.runFor(1)
  // CHECK guide-reset
  assert.equal(await trigger.textContent(), '复制')
})

test('切换教程平台时丢弃卸载后才返回的复制确认并清理计时器', async (t) => {
  const p = await component(t)
  await p.evaluate(() => {
    window.timers = []
    window.cleared = []
    const schedule = window.setTimeout.bind(window)
    const clear = window.clearTimeout.bind(window)
    window.setTimeout = (f, ms, ...args) => {
      const id = schedule(f, ms, ...args)
      if (ms === 2500) window.timers.push(id)
      return id
    }
    window.clearTimeout = (id) => {
      window.cleared.push(id)
      clear(id)
    }
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: async () => new Promise((done) => (window.endCopy = done)) },
    })
  })
  await mount(p, 'app/ConnectionTutorial.vue')
  await button(p, '复制Ubuntu / Debian命令').click()
  await tab(p, 'FRP').click()
  await p.evaluate(() => window.endCopy())
  // CHECK guide-late
  assert.equal(await p.evaluate(() => window.timers.length), 0)
  const trigger = button(p, '复制frps.toml命令')
  await trigger.click()
  await p.evaluate(() => window.endCopy())
  assert.equal(await trigger.textContent(), '已复制')
  await tab(p, 'Linux 平台').click()
  // CHECK guide-cancel
  assert.ok(await p.evaluate(() => window.timers.length === 1 && window.cleared.includes(window.timers[0])))
  assert.equal(await button(p, '复制Ubuntu / Debian命令').textContent(), '复制')
})

test('反馈预览和本地复制失败可手动选择，键盘和点击均可切换详情', async (t) => {
  const p = await component(t, phone)
  await restrictedClipboard(p)
  await mount(p, 'ProjectFeedback.vue')
  const preview = p.locator('.feedback pre')
  const summary = p.locator('.feedback summary')
  // CHECK guide-public
  await p.getByText(/GitHub 问题公开可见.*安全漏洞请私下报告/).waitFor()
  assert.ok(await preview.isHidden())
  await button(p, '复制诊断信息').tap()
  // CHECK guide-diag-error
  assert.equal(await p.getByRole('status').innerText(), '复制失败，请展开预览手动复制')
  await summary.tap()
  // CHECK guide-diag-open
  assert.ok(await preview.isVisible())
  // CHECK guide-diag-manual
  assert.ok(
    await preview.evaluate((el) => {
      const sel = window.getSelection()
      sel.selectAllChildren(el)
      return (
        sel.toString() === el.textContent &&
        getComputedStyle(el).userSelect === 'text' &&
        el.textContent === window.legacyCopy
      )
    }),
  )
  await summary.tap()
  // CHECK guide-diag-close
  assert.ok(await preview.isHidden())
  await summary.press('Enter')
  // CHECK guide-diag-enter
  assert.ok(await preview.isVisible())
  await summary.press('Space')
  // CHECK guide-diag-space
  assert.ok(await preview.isHidden())
  await p.evaluate(() => (window.clipFallback = true))
  await button(p, '复制诊断信息').tap()
  // CHECK guide-diag-legacy
  assert.equal(await p.getByRole('status').innerText(), '已复制诊断信息')
})

test('诊断归纳浏览器和操作系统，只输出版本及类别，不包含原始 UA', async (t) => {
  const p = await component(t)
  const preview = async (userAgent, expected, platform = '', touch = 0) => {
    await p.evaluate(
      ([ua, platform, maxTouchPoints]) => {
        Object.defineProperties(navigator, {
          userAgent: { configurable: true, value: ua + ' fixture-only' },
          platform: { configurable: true, value: platform },
          maxTouchPoints: { configurable: true, value: maxTouchPoints },
        })
      },
      [userAgent, platform, touch],
    )
    await mount(p, 'ProjectFeedback.vue')
    const info = (await p.locator('.feedback pre').textContent()).split('\n')
    assert.match(info[0], /^Codex RC v[0-9a-z.-]+$/i)
    assert.deepEqual(info.slice(1), ['浏览器：' + expected[0], '系统：' + expected[1]])
  }
  // CHECK guide-edge
  await preview('Windows Chrome Safari Edg', ['Edge', 'Windows'])
  // CHECK guide-firefox
  await preview('Linux Firefox', ['Firefox', 'Linux'])
  // CHECK guide-fxios
  await preview('iPhone Safari FxiOS', ['Firefox', 'iOS'])
  // CHECK guide-android
  await preview('Linux Android Chrome Safari', ['Chrome', 'Android'])
  // CHECK guide-crios
  await preview('iPad CriOS Safari', ['Chrome', 'iOS'])
  // CHECK guide-chromium
  await preview('Linux Chromium', ['Chrome', 'Linux'])
  // CHECK guide-safari
  await preview('Macintosh Safari', ['Safari', 'macOS'], 'MacIntel', 1)
  // CHECK guide-ipad
  await preview('Macintosh Safari', ['Safari', 'iOS'], 'MacIntel', 2)
  // CHECK guide-other
  await preview('sample', ['其他', '其他'])
})
