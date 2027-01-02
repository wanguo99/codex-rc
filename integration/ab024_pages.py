"""Re-read 024 A/B page evidence, including its failed controls. Never start a service."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import ROOT, read_pins, require
import decision_070_replay
from decision_070_results import verify as verify_transfer
from evidence import checked_group, context
from message_states import unique
import pending_023_bound as pending
from quota_disabled_022_results import browser_cases
import restart_018
from rollup import tls_files
from scripts.build.artifacts import manifest
from scripts.build.common import digest
from ssh_touch_review_results import trace
from target_019_web_077 import verify as verify_paging

PINS = ROOT / "integration/batches/024.json"
BATCH = "607cbdfa3bd34190974181cecfcc5796"
ARCHIVE = {
    "A": (
        "ee798bcb354ead9e50cc9f0e1a0f1d14fc6cc289128430ce3afd922f12237709",
        "b79e912b5434ad58444dbcf91704cd3969392ec8eda6ba2ab904229c3e7ee972",
    ),
    "B": (
        "b9fda49429fba847a009123aa1801380e84ec90adc8d9c8c5c1dea71f5304961",
        "3861e2543da723d2ae55c3ab00c8ba25094d02184b48094e7d8be16e06acd0d5",
    ),
}


def rows(path, marker=""):
    return [
        json.loads(line[len(marker) :], object_pairs_hook=unique)
        for line in path.read_text().splitlines()
        if line.startswith(marker)
    ]


def exact_log(folder, name, code):
    base = folder / name
    require(base.with_suffix(".exit").read_text() == str(code), "Unexpected exit")
    require(not base.with_suffix(".err").stat().st_size, "Unexpected stderr")
    return base.with_suffix(".log")


def tap(folder, name, passed, failed=0):
    text = exact_log(folder, name, int(bool(failed))).read_text()
    require(re.findall(r"^1\.\.(\d+)$", text, re.M) == [str(passed + failed)], "Unexpected plan")
    for prefix, count in (("ok", passed), ("not ok", failed)):
        require(len(re.findall("^" + prefix + r" \d+ - ", text, re.M)) == count, "Unexpected result")
    require(not re.search(r"^# (skipped|cancelled|todo) [1-9]", text, re.M), "Incomplete run")
    return text


def interactions(folder, tests, original):
    meta = json.loads((pending.DOC / "pending-bound.json").read_text(), object_pairs_hook=unique)
    for name, body in pending.probes().items():
        script = tests / f"h091-{name}.mjs"
        require(script.read_bytes() == body and digest(script) == meta["controls"][name], "H091 script")
        failed = original and name.endswith("-503")
        path = exact_log(folder, name, int(failed))
        result = pending.receipt(folder, name, int(failed), meta)
        require(result["state"] == ("failed" if failed else "passed"), "Unexpected H091 result")
        if not failed:
            continue
        popup = name.startswith("popup")
        require(path.read_text().count("Timeout 7500ms") == 2, "Unexpected timeout")
        for sample in result["observations"]:
            require(sample["actions"] == sample["errors"] == 0, "Unexpected write or error")
            if popup:
                require(
                    sample["step"] == "denial"
                    and sample["reads"] == [[1, 200], [2, 503], [3, 503], [4, 503]],
                    "Popup",
                )
            else:
                view = sample["snapshot"]
                require(
                    sample["step"] == "restore" and sample["reads"] == [[1, 200], [2, 503]],
                    "Unexpected recovery",
                )
                require(
                    view["cards"] == view["choices"] == 0 and view["draft"] and sample["detail"]["explicit"],
                    "Stale details",
                )
        # A's in-panel retry is a different input. Keep it separate from the failed shortcut.
        direct = name.split("-")[0] + "-direct"
        tap(folder, direct, 2)
        output = folder / (direct + ".log")
        trial = tests / ("direct-" + script.name)
        markers = rows(output, "# BOUND ")
        detail = pending.first.parse(name, output.read_text(), 0)
        require(detail["state"] == "passed", "Unconfirmed direct retry")
        samples = detail["observations"]
        for mobile, marker, observation in zip((False, True), markers, samples, strict=True):
            require(
                marker["file"] == trial.name
                and marker["script"] == digest(trial)
                and marker["mobile"] == mobile
                and marker["status"] == 503
                and pending.check_frames(marker["frames"], 503),
                "Wrong retry input",
            )
            require(
                observation["recovered"] == 3
                and observation["draftRestored"]
                and observation["actions"] == 0,
                "Retry failed",
            )
        if popup:
            require(
                rows(output, "# COLLAPSED ") == [dict(alerts=0, statuses=1, cards=0, options=0)] * 2,
                "Folded details",
            )
    pending.reject_swaps(folder, meta)
    tap(folder, "unavailable", 8)
    for name, count in (("bound-denial", 7), ("new-denial" if original else "denial", 11)):
        text = tap(folder, name, count - 2, 2) if original else tap(folder, name, count)
        if original:
            require(
                re.findall(r"^not ok [67] - .*before reauthorization · (\d+)$", text, re.M) == ["403", "404"],
                "Unexpected denial",
            )
            require(text.count("1 !== 0") == text.count(name + ".mjs:155:18)") == 2, "Unexpected failure")


def mocked(folder, tests, original):
    interactions(folder, tests / "workspace", original)
    browser_cases(rows(exact_log(folder, "quota", 0)))
    require(
        (tests / "workspace/decision_070.mjs").read_bytes() == decision_070_replay.instrument(),
        "Transfer script",
    )
    for view in ("desktop", "touch"):
        cases = ("forbidden", "denied", "unavailable", "network", "partial", "relogin")
        for kind, data in zip(cases, rows(exact_log(folder, "upload-" + view, 1)), strict=True):
            verify_transfer(data, kind, "chromium", view, True, True)
            require(data["passed"] == (kind != "network"), "Unexpected transfer")
    tap(folder, "swipe", 1)
    for engine in ("chromium", "firefox", "webkit"):
        for width, height in ((640, 360), (844, 390)):
            (item,) = rows(exact_log(folder, f"layout-{engine}-{width}", int(original)))
            require(
                (item["engine"], item["width"], item["height"], item["touch"])
                == (engine, width, height, True),
                "Wrong input",
            )
            require(not item["errors"] and item["writes"] == [0] * 4, "Unexpected mutation")
            if original:
                require(
                    not item["passed"]
                    and item["slider"]["h"] == 0
                    and item["phase"] == ("noOverlap" if width == 640 else "usableTrack"),
                    "Unexpected A track",
                )
            else:
                require(
                    item["passed"] and item["slider"]["h"] == 46 and item["capture"] == item["loss"] == 1,
                    "B track",
                )
                require(
                    item["preReads"] == 0
                    and item["postReads"] == 1
                    and item["finger"] == (engine == "chromium"),
                    "B motion",
                )
        text = tap(folder, "tail-" + engine, 0, 6) if original else tap(folder, "tail-" + engine, 14)
        require(
            len(re.findall(r"^(?:not )?ok \d+ - .*long reply scrub", text, re.M)) == 6, "Missing edge checks"
        )


def packaged(folder, group, proof, assets):
    for label, case, view in (("forms", "forms", "both"), ("depth", "history", "touch")):
        key = group, case, "chromium", view
        name = folder / label / "-".join(key)
        out, err = name.with_suffix(".out"), name.with_suffix(".err")
        require((name.parent / "status").read_text() == "0", "Packaged probe failed")
        if case == "forms":
            state, details = restart_018.collect(0, out, err, proof, assets, key)
            require(
                state == "passed" and len(details["checks"]) == 22 and not err.stat().st_size,
                "Incomplete SSH",
            )
            (point,) = rows(out, "CLOSE ")
            trace(point, "observe")
            require(all(c["sent"] < point["begin"] for c in point["calls"]), "Call during close")
            print(
                group,
                "SSH tap / hide (ms)",
                point["activated"] - point["begin"],
                point["end"] - point["activated"],
            )
            continue
        (report,) = [
            json.loads(line, object_pairs_hook=unique)
            for line in out.read_text().splitlines()
            if line.startswith('{"engine":')
        ]
        require(
            report["backend"] == "python"
            and report["engine"] == "chromium"
            and not report.get("failed")
            and assets.items() <= report.items(),
            "Unexpected page report",
        )
        ids = [i["id"] for i in report["checks"]]
        require(verify_paging("extra", dict(case=case, checks=ids), report), "Unexpected paging")
        require(rows(out, "NATIVE ") == [dict(verified=1)], "Missing native verification")
        require(err.read_text().splitlines() == [f"INT019_NATIVE {i} 1 2" for i in (1, 2, 3)], "Extra page")
        (scroll,) = rows(out, "SCROLL ")
        samples = scroll["samples"]
        events = [i for i, s in enumerate(samples) if s[0] == 13]
        require(scroll["mode"] == "point" and len(events) == 3, "Expected three requests")
        last = samples[events[-1]]
        following = samples[events[-1] + 1 :]
        require(
            last[8:12] == [9, 1, 0, 1] and not any(r[0] in (2, 3, 4, 5, 6, 9, 11, 13) for r in following),
            "Extra input",
        )
        require(any(r[0] == 1 and r[2] > last[2] for r in following), "No post-click scroll")
        print(
            group,
            next(i for i in ids if i.startswith("INT019.scroll.") and not i.endswith(".ready")),
            "depths 2 2 2",
        )


def main(matrix, root, check):
    source = context(matrix, read_pins(PINS))
    require(source[0]["batch"] == BATCH, "Wrong freeze")
    for group in "AB":
        target, proof = checked_group(matrix, source, group)
        frontend = root / group / "frontend"
        logs = root / "logs" / group
        services = root / "results" / group
        require(manifest(frontend / "dist")["sha256"] == proof["frontendSha256"], "Wrong frontend")
        mocked(logs, frontend / "tests", group == "A")
        packaged(services, group, proof, tls_files(target / "frontend/dist"))
        evidence = {
            str(p.relative_to(root)): digest(p) for d in (logs, services) for p in d.rglob("*") if p.is_file()
        }
        tests = frontend / "tests"
        fixture = root / "srv" / group / "scripts/frontend_acceptance"
        paths = [
            tests / "target_019_layout.mjs",
            tests / "fe13/layout-020.test.mjs",
            frontend / "package-lock.json",
        ]
        paths += [
            tests / "workspace" / name
            for name in (
                "session-2063.mjs",
                "bound-denial.mjs",
                "interaction-unavailable.mjs",
                "new-denial.mjs" if group == "A" else "interaction-denial.mjs",
                "fixture.mjs",
                "login.mjs",
                "decision_070.mjs",
            )
        ]
        paths += [
            fixture / name
            for name in (
                "catalog_paging_pair.py",
                "fe13_paging_pair.mjs",
                "ssh_forms_pair.mjs",
                "ssh_detail.mjs",
                "ssh_touch_review.mjs",
                "registry_fixture.mjs",
            )
        ]
        paths += list((tests / "workspace").glob("*h091-*.mjs"))
        inputs = {str(path.relative_to(root)): digest(path) for path in paths}
        inputs["quota"] = digest(Path(__file__).with_name("quota_disabled_022_browser.mjs"))
        hashes = tuple(
            sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() for data in (inputs, evidence)
        )
        if check:
            require(hashes == ARCHIVE[group], "Different 024 page evidence")
        print(group, proof["run"], len(evidence), *hashes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("private", type=Path)
    cli.add_argument("--check", action="store_true", help="Require original output and fixture digests")
    args = cli.parse_args()
    main(args.matrix.resolve(strict=True), args.private.resolve(strict=True), args.check)
