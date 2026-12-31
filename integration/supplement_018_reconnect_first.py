"""Prove that a later H079 response cannot satisfy a check of the first detail request."""

from batch import require
from goal_flows import replace_once
import replay
import supplement_018_reconnect as probe
import supplement_018_reconnect_detail as detail

CASES = {"draft-first": "draft_pair original", "draft-loss": "draft_pair loss"}
SELECT = """    import sys, os
    profile = sys.argv.pop(1)
    assert profile in ("original", "loss")
    os.environ["RC_INT_DRAFT"] = profile
"""
BEFORE = """      page.waitForResponse(base + '/status'),
      activate(button(card, '详情')),"""
AFTER = """      page.waitForResponse(r => r.url() === base + '/status' &&
        r.request().method() === 'GET' && r.request() === states[beforeClick]),
      activate(button(card, '详情')),"""


def prepare(src, scenarios, group):
    require(group == "B" and scenarios == ["clients", *CASES], "Expected B detail comparison")
    detail.prepare(src, ["clients", "draft"], group)
    folder = src / "scripts/frontend_acceptance"
    service = folder / "draft_pair.py"
    anchor = "    run_single(DraftTarget,"
    service.write_text(replace_once(service.read_text(), anchor, SELECT + anchor))
    browser = folder / "draft_pair.mjs"
    text = replace_once(
        browser.read_text(),
        "    if (label === 'same') {",
        "    if (label === 'same' && process.env.RC_INT_DRAFT === 'loss') {",
    )
    text = replace_once(text, BEFORE, AFTER)
    anchor = "    correlated = states.slice(beforeClick).includes(after.request())"
    browser.write_text(
        replace_once(
            text,
            anchor,
            anchor
            + """
    check('INT.first.' + label, correlated && states[beforeClick] === after.request(),
      '仅匹配打开详情时第一个状态请求对象，拒绝同地址迟到回执或后续自动重试')""",
        )
    )


def assess(row, report):
    return row["case"] == "clients" or (
        row["case"] == "draft-first"
        and probe.assess(row, report)
        and {"INT.first.same", "INT.first.changed"} <= set(row["checks"])
    )


if __name__ == "__main__":
    args = replay.parser(__doc__).parse_args()
    probe.fixed(args.pins)
    args.cases = list(CASES)
    args.groups = ["B"]
    args.engines = ["chromium"]
    args.views = ["touch"]
    raise SystemExit(replay.run(args, cases=CASES, prepare_extra=prepare, assess=assess))
