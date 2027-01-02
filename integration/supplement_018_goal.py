"""Run the 018 FE13 dual-target Goal checks on the C/D Rust binaries."""

import re

from batch import require
from goal_flows import replace_once
from plan_018 import TASKS
import replay
from scripts.build.common import digest
from upload_018 import fixed

DRIVER = "fe13_goal_scope_pair"
CASES = {"scope-" + k: DRIVER + " --case " + k for k in ("revoke", "preview", "details")}
INPUTS = TASKS | {
    DRIVER + ".py": "dbd08cf381f782b1e9d7a54de7be501fb14254527b3e0ff1e6f0de4f898ab3e8",
    DRIVER + ".mjs": "dc48d4ce7bf559852abbfc171ffa97ccf73c4acb5b1007bbb34a76a070dab931",
    "goal_limits_pair.py": "ce041936c210c473ddc39bb9d35f670c722fcdb4a5bbd8529bbe7d44af9818f1",
    "runtime_pair_targets.py": "bf5bdd8874e75ddc9a7bd53fbdcf721e6615cebb873802c084697ff33a36a8dc",
    "plan_target.py": "8de483a055c5322c3aa92357aed37b3f710bd4752fdadbc059465c033d0f2f66",
}


def service(text):
    # runtime_pair_targets.server already has an isolated Rust startup path.
    # Keep the full two-host sequence, access checks and native read whitelist.
    for before, after in (
        ("async def run(home, narrow, revoke):", "async def run(home, narrow, revoke, binary, checks):"),
        ("server(home, pin, None)", "server(home, pin, binary)"),
        ('await probe("python",', 'await probe("rust",'),
        (
            "    args = parser.parse_args()",
            """    parser.add_argument("--rust-binary", type=Path, required=True)
    args = parser.parse_args()""",
        ),
        (
            "run(Path(home), args.narrow, revoke)",
            "run(Path(home), args.narrow, revoke, args.rust_binary.resolve(strict=True), checks)",
        ),
        (
            '        assert (await self.client.get(path + "/threads")).status_code in (403, 404)',
            """        self.denied = (await self.client.get(path + "/threads")).status_code
        assert self.denied in (403, 404)""",
        ),
        (
            '            assert len(host.calls("thread/resume")) == 1',
            """            assert len(host.calls("thread/resume")) == 1
        for host in hosts:
            writes = sum(len(host.calls(key)) for key in (
                "thread/goal/set", "thread/goal/clear", "thread/settings/update", "turn/start", "turn/steer"
            ))
            counts = (len(host.calls("thread/goal/get")), len(host.calls("thread/resume")), writes)
            checks.append({"id": "INT.goal." + host.account + "." + ".".join(map(str, counts))})
        if revoke:
            checks.append({"id": "INT.goal.denied." + str(alpha.denied)})""",
        ),
    ):
        text = replace_once(text, before, after)
    return text


def browser(text):
    text = replace_once(text, "assert.equal(mode, 'python')", "assert.equal(mode, 'rust')")
    anchor = "  if (entry === 'revoke') {\n    check("
    text = replace_once(
        text,
        anchor,
        """  function countWrites() {
    const pref = writes.filter(url => targets.some(t => url === t.base + '/preferences')).length
    const pos = writes.filter(url => targets.some(t => url.startsWith(t.path + '/reading?'))).length
    const extra = writes.length - 1 - pref - pos
    check('INT.goal.http.' + [pref, pos, extra].join('.'), readOnly() && extra === 0,
      '核对一次登录后的已读、阅读位置和其他写请求数')
  }
  if (entry === 'revoke') {
    countWrites()
    check(""",
    )
    return replace_once(
        text,
        "  check(\n    'FE13.goalScope.readOnly',",
        "  countWrites()\n  check(\n    'FE13.goalScope.readOnly',",
    )


def prepare(src, scenarios, group):
    require(group in ("C", "D") and set(scenarios) <= {"clients", *CASES}, "Rust dual targets only")
    folder = src / "scripts/frontend_acceptance"
    require(
        all(digest(folder / name) == expected for name, expected in INPUTS.items()), "Review Goal fixtures"
    )
    for suffix, convert in ((".py", service), (".mjs", browser)):
        path = folder / (DRIVER + suffix)
        path.write_text(convert(path.read_text()))


def assess(row, report):
    case = row["case"]
    if case == "clients":
        return True
    if case not in CASES or row["group"] not in ("C", "D") or report.get("backend") != "rust":
        return False
    ids = row["checks"]
    if report.get("summary") is not False or report.get("case") != case[6:]:
        return False
    revoked = case == "scope-revoke"
    required = {
        "FE3.account.scope",
        "W19-022",
        "INT.goal.beta.1.1.0",
        "INT.goal.alpha.1.1.0" if revoked else "INT.goal.alpha.2.1.0",
    }
    markers = ["targets", "edit", "peer", "native"]
    if revoked:
        markers.append("revoked")
        if len({"INT.goal.denied.403", "INT.goal.denied.404"} & set(ids)) != 1:
            return False
    else:
        markers.extend(["denied", "restored", case[6:], "readOnly"])
    required.update("FE13.goalScope." + k for k in markers)
    return (
        all(ids.count(k) == 1 for k in required)
        and ids.count("FE8.H088.goal") == (2 if revoked else 3)
        and ids.count("FE8.H088.plan") == (3 if case == "scope-preview" else 2)
        and sum(bool(re.fullmatch(r"INT\.goal\.http\.\d+\.\d+\.0", k)) for k in ids) == 1
        and not any(k.startswith("FE8.Rust") for k in ids)
    )


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", choices=list("CD"), nargs="+", default=list("CD"))
    cli.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    cli.add_argument("--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium"])
    cli.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    args = cli.parse_args()
    fixed(args.pins)
    return replay.run(args, cases=CASES, prepare_extra=prepare, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
