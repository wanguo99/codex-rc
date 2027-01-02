"""INT-041 / INT-067. Reuse the paired runner without changing any historical input."""

from hashlib import sha256
from pathlib import Path
import sys

from batch import FE, ROOT, git, read_pins, require
from current_receipts import DELIVERY, SOURCES
from goal_flows import REGISTRY_017
from paired import ENGINES

GROUPS = ("A", "B", "C", "D")
VIEWS = ("desktop", "touch")
CASES = {
    name: "upload_recheck_pair --case " + name
    for name in (
        "live-button",
        "live-enter",
        "denied-button",
        "denied-enter",
        "expired-control",
        "expired-upload",
        "scoped-control",
        "scoped-upload",
        "ready-control",
        "ready-upload",
        "settled-control",
        "settled-upload",
    )
}


def install(src, scenarios, group):
    require(
        not (src / ".git").exists() and group in GROUPS and set(scenarios) <= {"clients", *CASES},
        "Keep upload rechecks in their own copy",
    )
    folder = src / "scripts/frontend_acceptance"
    raw = (folder / "upload_receipt_pair.mjs").read_bytes()
    require(sha256(raw).hexdigest() == SOURCES["upload_receipt_pair"]["mjs"][0], "Review changed XHR fixture")
    require(
        sha256((folder / "delivery_fixture.mjs").read_bytes()).hexdigest() == DELIVERY
        and sha256((folder / "upload_receipt_pair.py").read_bytes()).hexdigest()
        == SOURCES["upload_receipt_pair"]["py"][0],
        "Review changed delivery or upload fixture",
    )
    text = raw.decode()
    start = text.index("function capture(")
    end = text.index("async function run(", start)
    with (folder / "upload_capture.mjs").open("x") as f:
        f.write("export " + text[start:end])
    fixture = folder / "registry_fixture.mjs"
    require(
        sha256(fixture.read_bytes()).hexdigest() == REGISTRY_017,
        "Review changed report structure",
    )
    with fixture.open("a") as f:
        f.write("\nexport { report }\n")
    if any(s.startswith(("scoped-", "ready-", "settled-")) for s in scenarios):
        observer = git(
            ROOT,
            "show",
            read_pins(ROOT / "integration/batches/017.json")[FE]
            + ":rust-frontend/tests/fe13/upload-observer.mjs",
        )
        require(
            sha256(observer).hexdigest()
            == "3579c0b435c2e3bca5248de39724532a98cee9ba989391d8f38562d0ab4d448f",
            "Unexpected 017 control observer",
        )
        with (folder / "upload_observer.mjs").open("xb") as f:
            f.write(observer)
    for ext in ("mjs", "py"):
        name = "upload_recheck_pair." + ext
        with (folder / name).open("xb") as f:
            f.write(Path(__file__).with_name(name).read_bytes())


def safe_trace(trace):
    """Identify a response by the exact request, even if several URLs are identical."""
    if not isinstance(trace, list):
        return False
    requests = []
    completed = set()
    for item in trace:
        if not isinstance(item, list) or len(item) != 3:
            return False
        index, op, status = item
        if type(index) is not int or op not in ("H086", "H101", "H096", "H027"):
            return False
        if status is None:
            if index != len(requests):
                return False
            requests.append(op)
        elif (
            type(status) is not int
            or not 100 <= status < 600
            or index in completed
            or not 0 <= index < len(requests)
            or requests[index] != op
        ):
            return False
        else:
            completed.add(index)
    return True


def assess(row, report):
    case = row["case"]
    if not row["passed"]:
        return False
    if case == "clients":
        return True
    if case not in CASES or row["view"] not in VIEWS or not safe_trace(report.get("trace")):
        return False
    trace = report["trace"]
    touch = row["view"] == "touch"
    page = report["checks"]
    if not all(
        item.get("input") == ("touch" if touch else "mouse")
        and item.get("viewport")
        == ({"width": 390, "height": 844} if touch else {"width": 1360, "height": 840})
        for item in page
    ):
        return False
    ids = [item["id"] for item in page]
    prefix = ["INT.upload.control", "INT.upload.follow" if "INT.upload.follow" in ids else "INT.upload.bound"]
    scoped = case.startswith(("scoped-", "ready-", "settled-"))
    if case.startswith(("ready-", "settled-")):
        prefix.append("INT.upload.ready")
    if case.startswith("settled-"):
        prefix.append("INT.upload.idle")
        if any(
            type(report.get(name)) is not int or report[name] != count
            for name, count in (("foreign401", 0), ("removals", 1))
        ):
            return False
    expired = scoped or case.startswith("expired-")
    sending = case.startswith("live-")
    expected = dict(
        starts=int(sending), steers=0, interrupts=0, files=int(not expired), sameOperation=True, verified=True
    )
    native = report.get("upload")
    if native != expected or not all(type(native[k]) is type(v) for k, v in expected.items()):
        return False
    if expired:
        at_upload = case.endswith("-upload")
        series = [("H086", 200), ("H101", 401)] if at_upload else [("H086", 401)]
        series.append(("H027", 200))
        if scoped:
            before = report.get("beforeSelection")
            refreshes = report.get("refreshes")
            if (
                type(before) is not int
                or type(refreshes) is not int
                or not 1 <= before <= refreshes < len(trace)
            ):
                return False
            prefix.append("INT.upload.caller")
            prefix_len = refreshes * 2
            prefix_trace = trace[:prefix_len]
            if len(prefix_trace) != prefix_len or any(
                index >= refreshes or key != "H086" or status not in (None, 200)
                for index, key, status in prefix_trace
            ):
                return False
            trace = [[index - refreshes, key, status] for index, key, status in trace[prefix_len:]]
        if trace != [[n, key, status] for n, (key, value) in enumerate(series) for status in (None, value)]:
            return False
        checks = [
            "INT.upload.expiryOrder",
            "INT.upload.H101.401" if at_upload else "INT.upload.H086.401",
            "W16-214" if at_upload else "INT.upload.beforeH101",
        ]
    else:
        writes = [(op, status) for _, op, status in trace if op in ("H101", "H096")]
        if writes != [("H101", None), ("H101", 201)] + [("H096", None), ("H096", 200)] * sending:
            return False
        # A control reply must precede the first upload and a fresh one must
        # arrive after H101 but before any H096. Trailing refreshes can cancel.
        order = [(op, status) for _, op, status in trace]
        post = order.index(("H101", None))
        done = order.index(("H101", 201))
        end = order.index(("H096", None)) if sending else len(trace)
        preflight = trace[done + 1 : end]
        fresh = {index for index, key, status in preflight if key == "H086" and status is None}
        if ("H086", 200) not in order[:post] or not any(
            index in fresh and status == 200 for index, _, status in preflight
        ):
            return False
        key = "W17-220" if case.endswith("-enter") else "W17-219" if touch else "W17-218"
        checks = ["INT.upload.H101.201", "INT.upload.preflight"]
        checks.extend(
            ["INT.upload.H096", "INT.upload.receipt", key]
            if sending
            else ["INT.upload.denied", "INT.upload.denied." + key]
        )
    return ids == prefix + checks + ["FE3.account.scope"]


def main():
    import replay

    parser = replay.parser(__doc__)
    for key, values in (("groups", GROUPS), ("engines", ENGINES), ("views", VIEWS)):
        parser.add_argument("--" + key, choices=values, nargs="+", default=list(values))
    original = {"original-expired": "upload_receipt_pair --case expired"}
    parser.add_argument("--cases", choices=CASES | original, nargs="+", default=list(CASES))
    args = parser.parse_args()
    if original.keys() & set(args.cases):
        require(args.cases == list(original), "Replay the historical expiry input separately")
        return replay.run(args, cases=original)
    return replay.run(args, cases=CASES, prepare_extra=install, assess=assess)


if __name__ == "__main__":
    sys.exit(main())
