"""Label the first unsatisfied clause in selected pinned browser assertions, in a disposable test copy."""

from hashlib import sha256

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
    if sha256(raw).hexdigest() != expected or text.count(marker) != 1:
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
