"""Label the first unsatisfied clause in selected pinned browser assertions, in a disposable test copy."""

from hashlib import sha256

from current_order import FILES as ORDER_FILES, JS_BRANCH

# Reference UI uses a different, exact string for the same "verify before retry"
# instruction. Never change an existing transcript or use these cases on the new UI.
ACCOUNT_NOTICE = {
    "registry-reference-invitations": (
        "invitation_pair",
        "af45105a193ec0fc2e38d2bf62d0be59bf52df37f01a7ffd63c478b53363ca38",
        {"W03-153", "W03-154"},
    ),
    "registry-reference-recovery": (
        "issued_recovery_pair",
        "3459a1aac60e5fb20b3d89ad3975609d12c8df9451b59412a649ea1c11fa34d8",
        {"W03-152", "W03-152.readback"},
    ),
    "registry-reference-deadline": (
        "recovery_deadline_pair",
        "7cbb39b7edd0b0d1ae8c1400aaf47ad1fefaadf2606fcb80a3b8848b44198542",
        {"W03-148", "W03-149", "W03-150", "W03-151"},
    ),
}


def reference_notice(src, scenarios, group):
    names = set(ACCOUNT_NOTICE).intersection(scenarios)
    if not names:
        return
    if group not in ("A", "C") or set(scenarios) - names != {"clients"}:
        raise ValueError("Run the original account checks separately")
    old = "hasText: '等待超时，请核对操作结果'"
    new = r"hasText: /^网络连接异常，请核对操作结果。$/"
    for key in sorted(names):
        name, expected, _ = ACCOUNT_NOTICE[key]
        path = src / "scripts/frontend_acceptance" / (name + ".mjs")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected or raw.decode().count(old) != 1:
            raise ValueError("Review account message fixture")
        path.write_text(raw.decode().replace(old, new))


# Only wrap existing Boolean expressions. Do not call the DOM again, wait again or change an expectation.
CLAUSES = {
    "ranks-session": (
        "session_order_pair",
        ORDER_FILES["ranks-session"][2],
        "'W09-241',",
        ("once", "readback", "selected", "rows", "stored"),
    ),
    "ranks-receipt": (
        "catalog_receipts_pair",
        ORDER_FILES["ranks-receipt"][2],
        "\n      id,",
        ("readback", "reads", "once", "writes", "visible", "pins"),
    ),
    "goal-usage": (
        "goal_usage_pair",
        "1c497dfdfd96627eb9405d0dc355ace4c00f34e363759d91f3cf0045b0090485",
        "'W19-700',",
        ("count", "status", "target", "thread", "epoch", "native", "rendered", "error"),
    ),
    "task-views-start": (
        "plan_clarification_pair",
        "946ba436872c5637728238ddc3d3fcd8e3d4241ec40481fb41b54cf83897b463",
        "running ? 'W19-777.steer' : 'W19-777.start',",
        ("acknowledged", "locked", "enabled"),
    ),
    "pending-dismissal": (
        "interaction_dismissal_pair",
        "cd29ed3a6cf7a85abc505fa4550529b3dea8eb9143e9b12169d4f5b7b0543f01",
        "'W18-490',",
        ("rows", "closeA", "closeB", "writes"),
    ),
    "search": (
        "catalog_search_pair",
        "502801cd39ad3035701b5a9e5fc44118bae0effd022e4c1723eab21da7c82bcc",
        "narrow ? 'W09-020' : 'W09-019',",
        ("query", "maxLength", "early", "late", "rows", "index", "next"),
    ),
    "prompts-current": (
        "fe13_prompt_pair",
        "7c8fa052b240604b8b17e313be8f2499f9ad7f92af137f8fa9a9c30da6cc8910",
        "await panel.locator('.template-remove:enabled').waitFor()\n        return (",
        ("editor", "text", "focus", "enabled", "notice", "choices"),
    ),
    "detached": (
        "fe13_detached_pair",
        "baba8071510471aba3496dd4775312d913501b849d73d0e8cae0281c4f35b3cd",
        "'FE13.detached.W17-086',",
        ("failed", "modal", "send", "row70", "row71", "row72", "quiet"),
    ),
    "coalesced": (
        "interaction_coalesced_pair",
        "5ee94c267292aab9cf913cb5b62a9e3839a44ca8bb2a2a68ad8c4b69bc1853d8",
        "'W18-490',",
        ("fresh", "replay", "closeA", "closeB", "writes"),
    ),
    "history-spec": (
        "fe13_paging_pair",
        "d4edcb7613340c0b7be41692143c4b146f007190b6da1204b4b298ce0433f84b",
        "'W08-120',",
        ("response", "count", "cursor", "newRow", "history", "alert", "extra", "writes"),
    ),
    "uploads": (
        "project_upload_pair",
        "72e1dd657b09e9c8f753349f3186b48eecd0e36ffd5f411675ac0f12aa7755c3",
        "'W16-229',",
        ("removed", "draft", "progress"),
    ),
}


def explain(raw, name):
    _, expected, marker, labels = CLAUSES[name]
    text = raw.decode()
    original = raw
    if name in ORDER_FILES and text.count("const rust = false") == 1:
        original = text.replace("const rust = false", JS_BRANCH).encode()
    if sha256(original).hexdigest() != expected or text.count(marker) != 1:
        raise ValueError("Review changed assertion " + name)
    start = text.index(marker) + len(marker)
    stop = text.index("\n        )" if name == "prompts-current" else ",\n", start)
    inline = name in ("uploads", "task-views-start", "pending-dismissal")
    fields = text[start:stop].split(" &&" if inline else " &&\n")
    if len(fields) != len(labels):
        raise ValueError("Assertion changed " + name)
    wrapped = []
    for expression, tag in zip(fields, labels, strict=True):
        label = f"INT.detail.{name}.{tag}"
        wrapped.append("((v) => { if (!v) check('" + label + "', v, ''); return v })(" + expression + ")")
    return text[:start] + " && ".join(wrapped) + text[stop:]


def instrument(src, cases):
    for case in cases:
        if case == "history-spec":
            continue
        path = src / "scripts/frontend_acceptance" / (CLAUSES[case][0] + ".mjs")
        path.write_text(explain(path.read_bytes(), case))


# Observe the user-visible consequence before running the original equality assertion.
# No request is added. No service or page response is intercepted.
CYCLE_MARKERS = {
    "trace-activity-history": (
        "activity_history_pair",
        "ac3b75b44ce31d2278988b6f9080d2f5d4dfcf77dc0e3b0a54bd8469317c338d",
        "await expectCycle(requireHistory && !start, fail, firstCursor, indicator(panel))",
        """if (!start && requireHistory && fail.r.status() === 200 && fail.data.nextCursor !== firstCursor) {
        await tools(panel).nth(60).waitFor({state: 'attached'})
        const count = await tools(panel).count()
        check('INT.history.cycleAdded.' + count, firstCursor && fail.data.nextCursor && fail.ok &&
          (await confirmed(fail.r)) && count > 60 && (await earlier(panel).isEnabled()) &&
          !(await retry(panel).count()) && !(await indicator(panel).count()),
          '回环后历史页增加记录并保留续读，没有显示失败或重试入口')
      }
      """,
    ),
    "trace-activity-earlier": (
        "activity_earlier_pair",
        "77110774de544c25b797053f0fdfc1eecaf07a39a245fa05c62a6c9f295aff53",
        "await expectCycle(requireHistory, cycle, a, error)",
        """if (requireHistory && cycle.r.status() === 200 && cycle.data.nextCursor !== a) {
      await rows.nth(59).waitFor({state: 'attached'})
      const count = await rows.count()
      check('INT.earlier.cycleAdded.' + count, a && cycle.data.nextCursor && (await confirmed(cycle)) &&
        count > 59 && (await earlier.isEnabled()) && !(await retry.count()) && !(await error.count()),
        '回环后实时执行页增加记录并保留续读，没有显示失败或重试入口')
    }
    """,
    ),
}


def observe_cycles(src, scenarios):
    names = set(CYCLE_MARKERS).intersection(scenarios)
    if not names:
        return
    if set(scenarios) - names != {"clients"}:
        raise ValueError("Keep cycle observations separate")
    for name in sorted(names):
        file, expected, marker, observation = CYCLE_MARKERS[name]
        path = src / "scripts/frontend_acceptance" / (file + ".mjs")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected or raw.decode().count(marker) != 1:
            raise ValueError("Review cycle fixture")
        path.write_text(raw.decode().replace(marker, observation + marker))


NOTICE_429 = "registry-links-unavailable"
NOTICE_HASH = "43f4188d1baf31f0bc4fe0ebd6546e7639b99bf14fbef4f02929f3269233fa3a"
NOTICE_IDS = {"W03-181", "W03-182", "W03-183", "W03-184", "W03-185", "W03-186"}
PROMPT = "prompt-reopen"
PROMPT_CASES = (PROMPT, "prompt-review", "prompt-both", "prompt-initial", "prompt-server")
PROMPT_IDS = {
    "INT.prompt.replies",
    "W15-158.direct",
    "W15-131.recheck",
    "W15-165.followup1",
    "W15-165.followup2",
}


def additional_observation(src, scenarios):
    """Probe a separate failure condition or a lost editor. Keep the original UI verdict."""
    cases = set(scenarios) & {NOTICE_429, *PROMPT_CASES}
    if not cases:
        return
    if len(cases) != 1 or set(scenarios) - cases != {"clients"}:
        raise ValueError("Separate observation needed")
    if NOTICE_429 in cases:
        name, expected = "account_links_pair", NOTICE_HASH
        changes = [
            (
                "const { authenticated, ...incomplete } = await response.json()",
                "const { authenticated } = await response.json()",
            ),
            (
                "await route.fulfill({ response, json: incomplete })",
                "await route.fulfill({status: 429, json: { detail: '稍后重新读取' }})",
            ),
        ]
    else:
        name, expected, *_ = CLAUSES["prompts-current"]
        changes = [
            (
                "await editor.fill(library[index])",
                """await editor.fill(library[index])
        assert.equal(await editor.inputValue(), library[index])""",
            ),
            (
                "await panel.locator('.template-remove:enabled').waitFor()",
                """await panel.locator('.template-remove:enabled').waitFor()
        if (!(await editor.count())) {
          await activate(panel.locator('.template-add'))
          await editor.waitFor()
          check('INT.prompt.reopened.' + index,
            (await editor.inputValue()) === '保留消息草稿' &&
            (await draft.inputValue()) === '保留消息草稿' &&
            same(await choices.allTextContents(), [library[0]]) &&
            !writes.some((url) => url.endsWith('/messages')) &&
            same(traffic, index === 1 ? ['GET','GET','PUT'] : ['GET','GET','PUT','GET']),
            '重新打开带入聊天草稿，后来输入的提示词未保留，未发消息或自动重复提交')
          return false
        }""",
            ),
            (
                "check('W15-158.direct', direct,",
                """check('INT.prompt.replies',
        directResponse.ok() && recoveredResponse.ok() &&
        directResponse.request().method() === 'PUT' && recoveredResponse.request().method() === 'GET',
        '两端均确认同一首条修订')
      check('W15-158.direct', direct,""",
            ),
        ]
    if cases.intersection({"prompt-review", "prompt-both", "prompt-initial", "prompt-server"}):
        # Evaluate each postcondition before the combined check. Do not omit it.
        anchor = "check('INT.prompt.reopened.' + index,"
        changes.append(
            (
                anchor,
                """check('INT.prompt.lost.' + index,
            (await editor.inputValue()) !== library[index] &&
            same(await choices.allTextContents(), [library[0]]) &&
            traffic.filter((m) => m === 'PUT').length === 1 &&
            !writes.some((url) => url.endsWith('/messages')),
            '确认后新输入消失，库中仅有原条目，单次提交且没有会话消息写入')
          check('INT.prompt.chat.' + index, (await draft.inputValue()) === '保留消息草稿',
            '聊天输入仍保留')
          check('INT.prompt.seed.' + index, (await editor.inputValue()) === (await draft.inputValue()),
            '重开后的编辑器带入聊天输入')
          check('INT.prompt.reopened.' + index,""",
            )
        )
    if cases.intersection({"prompt-both", "prompt-initial", "prompt-server"}):
        # Record both editors before evaluating the expected read sequence. Keep all assertions.
        changes.extend(
            [
                (
                    "async function device(index, visit)",
                    "const reviewed = []\nasync function device(index, visit)",
                ),
                (
                    anchor,
                    """const reads = traffic.filter((m) => m === 'GET').length
          check('INT.prompt.reads.' + index + '.' + reads,
            reads >= 2 && reads + 1 === traffic.length && traffic.filter((m) => m === 'PUT').length === 1,
            '仅有提示词读取和一次提交')
          reviewed.push(['INT.prompt.reopened.' + index,""",
                ),
                (
                    "'重新打开带入聊天草稿，后来输入的提示词未保留，未发消息或自动重复提交')",
                    "'重新打开带入聊天草稿，后来输入的提示词未保留，未发消息或自动重复提交'])",
                ),
                (
                    "check('W15-158.direct', direct,",
                    """for (const [id, ok, label] of reviewed) check(id, ok, label)
      check('W15-158.direct', direct,""",
                ),
            ]
        )
    if "prompt-initial" in cases:
        # Read the very first response body on arrival. No intercept, substitute,
        # delayed retry, or fallback to a later response.
        changes.extend(
            [
                (
                    "response('GET'),\n        login(page,",
                    """response('GET').then(async (r) => {
          check('INT.prompt.first.' + index, r.ok(), '首个提示词响应成功')
          const body = await r.json()
          assert.deepEqual(body, { revision: 0, items: [] })
          return body
        }),
        login(page,""",
                ),
                (
                    "assert.deepEqual(await initial.json(), { revision: 0, items: [] })",
                    "assert.deepEqual(initial, { revision: 0, items: [] })",
                ),
            ]
        )
    if "prompt-server" in cases:
        # Separate timing experiment. Capture only the first real GET before delivery to
        # the page. Validate the unmodified reply. Never route a write or replay a GET.
        changes.extend(
            [
                (
                    "await page.goto(origin)",
                    """await page.goto(origin)
      const first = Promise.withResolvers()
      await page.route(endpoint, async (route) => {
        if (route.request().method() !== 'GET') {
          first.reject(new Error('First read expected'))
          return route.abort()
        }
        try {
          const reply = await route.fetch({ maxRetries: 0, maxRedirects: 0, timeout: 9000 })
          assert.equal(reply.status(), 200)
          const body = await reply.json()
          assert.deepEqual(body, {revision: 0, items: []})
          await route.fulfill({response: reply})
          check('INT.prompt.first.' + index, true, '第一份实际回包为空库且原样交付')
          first.resolve(body)
        } catch (error) {
          first.reject(error)
          await route.abort().catch(() => {})
        }
      }, {times: 1})""",
                ),
                ("response('GET'),\n        login(page,", "first.promise,\n        login(page,"),
                (
                    "assert.deepEqual(await initial.json(), { revision: 0, items: [] })",
                    "assert.deepEqual(initial, { revision: 0, items: [] })",
                ),
            ]
        )
    path = src / "scripts/frontend_acceptance" / (name + ".mjs")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Review observed input")
    text = raw.decode()
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError("Ambiguous observation")
        text = text.replace(old, new)
    path.write_text(text)


BLANK = ("immediate", "rendered")
BLANK_PAGE = {
    "F11-018.selection",
    "F11-018.link",
    "F16-011.empty",
    "F11-002.first",
    "F11-002.tail",
    "F11-018.file",
    "F11-006.reuse",
    "F11-006.deleted",
    "F16-011.ordinary",
    "F16-011.retry",
    "F16-011.send",
    "F16-011.read",
    "FE3.account.scope",
}
BLANK_NATIVE = {"F11-002.native", "F11-018.native", "F11-006.native", "F16-011.native"}
BLANK_SHA = "8aeb54e0f89649839f1d227dbf923333f378ac148f2e1564517cd008f7a0d2bd"


def blank_result(scenario, report):
    variant = report.get("case")
    page = [v["id"] for v in report.get("checks", [])]
    native = [v["id"] for v in report.get("serviceChecks", [])]
    events = report.get("events", {})
    expected = BLANK_PAGE | ({"F16-011.rendered"} if variant == "rendered" else set())
    return (
        variant in BLANK
        and scenario == "blank-" + variant
        and sorted(page) == sorted(expected)
        and sorted(native) == sorted(BLANK_NATIVE)
        and all(type(val) is int and val >= 0 for val in events.values())
        and events.get("installed", 0) >= 2
        and events.get("unhandledRejection") == events.get("scriptError") == 0
    )


def blank_target(src):
    # The original probe has no binary argument. No changes to observed frames, counts, or UI.
    path = src / "scripts/frontend_acceptance/fe13_blank_pair.py"
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != BLANK_SHA:
        raise ValueError("Review blank scenario")
    code = raw.decode()
    for old, new in (
        ('assert mode == "python" and', 'assert mode == "rust" and'),
        (
            "args = parser.parse_args()",
            'parser.add_argument("--rust-binary", type=Path, required=True)\n    args = parser.parse_args()',
        ),
        ("run(home, None, args.narrow", "run(home, args.rust_binary.resolve(strict=True), args.narrow"),
    ):
        if code.count(old) != 1:
            raise ValueError("Ambiguous service binding")
        code = code.replace(old, new)
    path.write_text(code)
