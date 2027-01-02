import { check } from './check.mjs'

// Record a trusted click or activation key independently of the expected fixture step.
export async function observe(page) {
  await page.evaluate(() => {
    document.addEventListener(
      'click',
      (event) => {
        if (event.isTrusted && event.detail > 0)
          window.choiceOrigin = ['click', event.target.closest('button')]
      },
      true,
    )
    document.addEventListener(
      'keydown',
      (event) => {
        if (event.isTrusted && ['Enter', ' '].includes(event.key))
          window.choiceOrigin = [event.key === ' ' ? 'Space' : 'Enter', event.target]
      },
      true,
    )
  })
}
const names = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}
const kindOf = (request) => request.key.replace(/^synthetic-/, '')
const indexOf = (how) => ['click', 'Enter', 'Space'].indexOf(how)
const gesture = (option) =>
  option.evaluate((el) => {
    const [how, target] = window.choiceOrigin
    window.choiceOrigin = null
    return [how, target === el, el.disabled, el.getClientRects().length > 0]
  })
export async function card(page, inline, approval, option, choice, how, count) {
  const table = inline
    ? {
        'command-accept': ['W18-143', 'W18-144', 'W18-145'],
        'command-acceptForSession': ['W18-146', 'W18-147', 'W18-148'],
        'command-decline': ['W18-149', 'W18-150', 'W18-151'],
        'command-cancel': ['W18-152', 'W18-153', 'W18-154'],
        'writeStdin-accept': ['W18-155', 'W18-156', 'W18-157'],
        'writeStdin-acceptForSession': ['W18-158', 'W18-159', 'W18-160'],
        'writeStdin-decline': ['W18-161', 'W18-162', 'W18-163'],
        'writeStdin-cancel': ['W18-164', 'W18-165', 'W18-166'],
        'humanCommand-accept': ['W18-167', 'W18-168', 'W18-169'],
        'humanCommand-decline': ['W18-170', 'W18-171', 'W18-172'],
        'humanCommand-cancel': ['W18-173', 'W18-174', 'W18-175'],
        'network-accept': ['W18-176', 'W18-177', 'W18-178'],
        'network-decline': ['W18-179', 'W18-180', 'W18-181'],
        'network-cancel': ['W18-182', 'W18-183', 'W18-184'],
        'file-accept': ['W18-185', 'W18-186', 'W18-187'],
        'file-acceptForSession': ['W18-188', 'W18-189', 'W18-190'],
        'file-decline': ['W18-191', 'W18-192', 'W18-193'],
        'file-cancel': ['W18-194', 'W18-195', 'W18-196'],
        'permissions-accept': ['W18-197', 'W18-198', 'W18-199'],
        'permissions-decline': ['W18-200', 'W18-201', 'W18-202'],
        'mcpTool-accept': ['W18-203', 'W18-204', 'W18-205'],
        'mcpTool-acceptForSession': ['W18-206', 'W18-207', 'W18-208'],
        'mcpTool-acceptAlways': ['W18-209', 'W18-210', 'W18-211'],
        'mcpTool-cancel': ['W18-212', 'W18-213', 'W18-214'],
      }
    : {
        'command-accept': ['W18-071', 'W18-072', 'W18-073'],
        'command-acceptForSession': ['W18-074', 'W18-075', 'W18-076'],
        'command-decline': ['W18-077', 'W18-078', 'W18-079'],
        'command-cancel': ['W18-080', 'W18-081', 'W18-082'],
        'writeStdin-accept': ['W18-083', 'W18-084', 'W18-085'],
        'writeStdin-acceptForSession': ['W18-086', 'W18-087', 'W18-088'],
        'writeStdin-decline': ['W18-089', 'W18-090', 'W18-091'],
        'writeStdin-cancel': ['W18-092', 'W18-093', 'W18-094'],
        'humanCommand-accept': ['W18-095', 'W18-096', 'W18-097'],
        'humanCommand-decline': ['W18-098', 'W18-099', 'W18-100'],
        'humanCommand-cancel': ['W18-101', 'W18-102', 'W18-103'],
        'network-accept': ['W18-104', 'W18-105', 'W18-106'],
        'network-decline': ['W18-107', 'W18-108', 'W18-109'],
        'network-cancel': ['W18-110', 'W18-111', 'W18-112'],
        'file-accept': ['W18-113', 'W18-114', 'W18-115'],
        'file-acceptForSession': ['W18-116', 'W18-117', 'W18-118'],
        'file-decline': ['W18-119', 'W18-120', 'W18-121'],
        'file-cancel': ['W18-122', 'W18-123', 'W18-124'],
        'permissions-accept': ['W18-125', 'W18-126', 'W18-127'],
        'permissions-decline': ['W18-128', 'W18-129', 'W18-130'],
        'mcpTool-accept': ['W18-131', 'W18-132', 'W18-133'],
        'mcpTool-acceptForSession': ['W18-134', 'W18-135', 'W18-136'],
        'mcpTool-acceptAlways': ['W18-137', 'W18-138', 'W18-139'],
        'mcpTool-cancel': ['W18-140', 'W18-141', 'W18-142'],
      }
  const id = table[kindOf(approval) + '-' + choice][indexOf(how)]
  const [counted, last] = await page.evaluate(() => [window.calls.length, window.calls.at(-1)])
  const expected = kindOf(approval) === 'mcpTool' && choice === 'cancel' ? '取消调用' : names[choice]
  check(
    id,
    [
      await gesture(option),
      await option.locator('span:nth-child(2)').innerText(),
      await option.getAttribute('aria-pressed'),
      await page.locator('#app').getAttribute('class'),
      counted,
      last,
    ],
    [
      [how, true, false, true],
      expected,
      'true',
      inline ? 'inline-interaction' : 'dialog-body',
      count,
      ['answer', { choice }],
    ],
  )
}

export async function quick(page, approval, option, choice, how, count) {
  const table = {
    'command-accept': ['W18-215', 'W18-216', 'W18-217'],
    'command-decline': ['W18-218', 'W18-219', 'W18-220'],
    'command-cancel': ['W18-221', 'W18-222', 'W18-223'],
    'writeStdin-accept': ['W18-224', 'W18-225', 'W18-226'],
    'writeStdin-decline': ['W18-227', 'W18-228', 'W18-229'],
    'writeStdin-cancel': ['W18-230', 'W18-231', 'W18-232'],
    'humanCommand-accept': ['W18-233', 'W18-234', 'W18-235'],
    'humanCommand-decline': ['W18-236', 'W18-237', 'W18-238'],
    'humanCommand-cancel': ['W18-239', 'W18-240', 'W18-241'],
    'network-accept': ['W18-242', 'W18-243', 'W18-244'],
    'network-decline': ['W18-245', 'W18-246', 'W18-247'],
    'network-cancel': ['W18-248', 'W18-249', 'W18-250'],
    'file-accept': ['W18-251', 'W18-252', 'W18-253'],
    'file-decline': ['W18-254', 'W18-255', 'W18-256'],
    'file-cancel': ['W18-257', 'W18-258', 'W18-259'],
    'permissions-accept': ['W18-260', 'W18-261', 'W18-262'],
    'permissions-decline': ['W18-263', 'W18-264', 'W18-265'],
    'mcpTool-accept': ['W18-266', 'W18-267', 'W18-268'],
    'mcpTool-cancel': ['W18-269', 'W18-270', 'W18-271'],
  }
  const id = table[kindOf(approval) + '-' + choice][indexOf(how)]
  const [counted, last] = await page.evaluate(() => [window.calls.length, window.calls.at(-1)])
  const expected =
    choice === 'accept' ? '同意本次' : kindOf(approval) === 'mcpTool' ? '取消调用' : names[choice]
  const persistent = page
    .locator('.interaction-banner-buttons button')
    .filter({ hasText: /会话内允许|始终允许/ })
  check(
    id,
    [await gesture(option), await option.innerText(), await persistent.count(), counted, last],
    [[how, true, false, true], expected, 0, count, ['quickAnswer', approval.key, { choice }]],
  )
}
export async function modified(page, inline, modifier, key) {
  const variants = inline
    ? {
        Enter: ['W18-918', 'W18-919', 'W18-920', 'W18-921'],
        Space: ['W18-922', 'W18-923', 'W18-924', 'W18-925'],
      }
    : {
        Enter: ['W18-886', 'W18-887', 'W18-888', 'W18-889'],
        Space: ['W18-890', 'W18-891', 'W18-892', 'W18-893'],
      }
  const id = variants[key][['Shift', 'Control', 'Alt', 'Meta'].indexOf(modifier)]
  const observed = await page.evaluate((modifier) => {
    const { e, bubbled } = window.keyState
    return [
      e.key,
      e.getModifierState(modifier),
      e.defaultPrevented,
      bubbled,
      document.getElementById('app').className,
      window.calls,
    ]
  }, modifier)
  check(id, observed, [
    key === 'Enter' ? 'Enter' : ' ',
    true,
    true,
    false,
    inline ? 'inline-interaction-body' : 'dialog-body',
    [['answer', { choice: key === 'Enter' ? 'accept' : 'decline' }]],
  ])
}
