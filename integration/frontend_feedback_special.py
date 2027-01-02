"""Index the independent engineering, service and targeted evidence associated with the FE reply."""

from collections import Counter
import re

from batch import BE, FE, require
from frontend_feedback_sources import batch, checksum, content, doc, evidence
from frontend_feedback_runs import BASE

LINKS = {
    "preview-retest": [10],
    "engineering": [10, 56, 57],
    "receipt-guard": [10],
    "plan-apply": [23],
    "completion": [9],
    "completion-groups": [9],
    "goal-reentry": [44],
    "reentry-observe-preview": [44],
    "reentry-observe-details": [44],
    "reentry-rejection": [44],
    "catalog-touch": [32],
    "prompt-followup": [7, 50],
    "order-observation": [49],
    "service": [38, 49, 53],
    "selected-services": [38, 49, 53],
    "timing": [38, 53],
    "navigation": [35, 53],
    "overflow": [54, 55],
    "upload-controls": [56],
    "upload-callers": [56],
    "upload-destination": [54, 55],
    "upload-destination-extra": [54, 55],
    "scope-and-upload": [44, 54, 55],
}


def family(path):
    if not re.fullmatch(r"\d{3}/[^/]+\.json", path):
        return None
    name = path[4:-5]
    if re.fullmatch(r"engineering-[BD](-repeat|-third)?", name):
        return "engineering"
    if re.fullmatch(r"service-[CD]", name):
        return "service"
    if re.fullmatch(r"prompt-followup-0[123]", name):
        return "prompt-followup"
    if path[:3] in ("012", "013") and name.startswith("navigation"):
        return "navigation"
    if path == "011/navigation.json":
        return "overflow"
    if name in LINKS and name != "navigation":
        return name
    return None


def profile(r, b):
    require(r["batch"] == b["batch"] and r["run"] == b["runs"][r["group"]], "Unrelated profile")
    require(
        type(r["passed"]) is bool and (not r["passed"] or r["assets"] and r["exit"] == 0 and r["checks"]),
        "Missing success evidence",
    )
    return r["group"], r["case"], r["engine"], r["view"]


def navigation(a, b):
    if "excluded" in a:
        require(
            all(profile(r, b) and not r["passed"] and not r["truncated"] for r in a["excluded"]),
            "Unexpected pilot",
        )
        return {"excluded": len(a["excluded"])}
    out = {}
    for phase in ("first", "retest", "observations"):
        if phase not in a:
            continue
        values = a[phase]
        labels = [profile(r, b) for r in values]
        if phase == "retest":
            missed = [profile(r, b) for r in a["first"] if not r["passed"]]
            require(Counter(missed) == Counter(labels), "Missing same-condition navigation retest")
        totals = {}
        for g, case in sorted({k[:2] for k in labels}):
            group = [r for r in values if (r["group"], r["case"]) == (g, case)]
            totals[g + "-" + case] = [sum(r["passed"] for r in group), len(group)]
        out[phase] = totals
    if "http" in a:
        require(a["http"]["commit"] == b["pins"][FE] and a["http"]["batch"] == b["batch"], "Wrong HTTP input")
        out["http"] = [(r["runtime"], r["counts"]["pass"], r["counts"]["tests"]) for r in a["http"]["runs"]]
    return out


def check_moved(row):
    counts = row["files"]
    require(
        counts["replacement"] == 1
        and counts["complete"] == counts["original"] + 1
        and counts["extra"] == counts["turns"] == 0,
        "Incomplete replacement directory evidence",
    )


def upload_summary(a):
    """Preserve reruns, outcomes without a final verdict, and changed-directory results."""
    if "lanes" in a:
        inputs = {lane + "-" + k: v for lane, phases in a["lanes"].items() for k, v in phases.items()}
    else:
        inputs = {str(i): v for i, v in enumerate(a["attempts"])}
    out = {}
    for k, record in inputs.items():
        rows = record.get("results", record)
        totals = Counter(r["result"] for r in rows.values())
        if "counts" in record:
            require(totals == record["counts"], "Mismatch between outcomes and published counts")
        by_group = {}
        for key, r in rows.items():
            group, _, _, case = key.split("-", 3)
            by_group.setdefault(group + "-" + case, Counter())[r["result"]] += 1
            if r["result"] == "changed-directory":
                count = 2 if case == "between" else 1
                require(
                    r["host"]["group"] == r["page"]["group"] == group
                    and r["host"]["changedExact"] == 1
                    and r["host"]["originalExact"] == count - 1
                    and r["page"]["statuses"] == [201] * count,
                    "Missing changed-directory receipt or bytes",
                )
            if r["result"] == "reselect":
                require(
                    r["page"]["attempts"] == 0 and r["page"]["changedNotice"], "Missing reselect observation"
                )
            if k.startswith(("offer-", "select-")) and r["result"] == "failed":
                check_moved(r)
        out[k] = dict(counts=totals, groups=by_group)
    return out


def summaries(kind, a, b):
    if kind == "catalog-touch":
        program = doc(b["file"])["groups"][a["group"]]
        require(
            a["fe"] == b["pins"][FE]
            and a["main"] == b["pins"]["main"]
            and a["rust"] == b["pins"][BE]
            and all(program[k] == v for k, v in a["program"].items()),
            "Catalog probe mismatch",
        )
        return dict(attempts=[[r["engine"], r["passed"], r.get("native")] for r in a["results"]])
    if kind.startswith("reentry-"):
        return dict(cases={g: {r["case"]: r["passed"] for r in v["cases"]} for g, v in a["groups"].items()})
    if kind == "navigation":
        return navigation(a, b)
    if kind == "overflow":
        first, retest = a["attempts"]
        for r in first + retest:
            if r["case"] == "upload-late-overflow":
                check_moved(r)
        return navigation(dict(first=first, retest=retest), b)
    if kind in ("upload-destination", "upload-destination-extra", "scope-and-upload"):
        return upload_summary(a)
    if kind == "upload-controls":
        return dict(
            runs=[
                [r["engine"], r["attempt"], r["exit"], r["counts"]["pass"], r["counts"]["tests"]]
                for r in a["runs"]
            ]
        )
    if kind in ("service", "selected-services"):
        return {
            k: [[r["mode"], r["exit"]] for r in a["attempts"][k]]
            for k in ("late", "order_seen", "chat_controls")
        }
    if kind == "order-observation":
        return {
            r["side"] + "-" + r["case"]: [
                r["nativePassed"],
                r["browser"]["browserH074Before"],
                r["browser"]["browserH074After"],
            ]
            for r in a["cases"]
        }
    if kind == "plan-apply":
        return {
            g + "-" + r["case"]: [r["passed"], r["native"]["counts"]["thread/goal/get"]]
            for g, v in a["groups"].items()
            for r in v["cases"]
            if r["case"] in ("immediate", "retry")
        }
    if kind in ("completion", "completion-groups"):
        rows = a["attempts"]["suite"]
        pairs = rows.items() if isinstance(rows, dict) else [(a["group"], r) for r in rows]
        return dict(
            attempts=Counter(k[0] for k, v in pairs),
            passed=Counter(k[0] for k, v in pairs if v["passed"]),
            countedAnswers=Counter(k[0] for k, v in pairs if v.get("delivery", {}).get("webAnswers") == 0),
        )
    if kind == "goal-reentry":
        return {
            v["phase"]: {
                g: {r["case"]: r["passed"] for r in t["cases"] if r["case"] != "clients"}
                for g, t in v["groups"].items()
            }
            for v in a["attempts"]
        }
    if kind == "prompt-followup":
        return {r["group"]: r["passed"] for r in a["observations"] if r["case"] == "prompt-server"}
    if kind == "preview-retest":
        return {name: r["tap"]["pass"] for name, r in a["web"].items()}
    return {}


def extra_file(path, kind, a):
    b = batch(path[:3])
    if kind == "timing":
        require(
            all(r["batch"] == b["batch"] and r["run"] == b["runs"]["D"] and r["group"] == "D" for r in a),
            "Different timing input",
        )
        return dict(samples=[[r["case"], r["mode"], r["exit"], r.get("counts")] for r in a])
    if kind == "engineering":
        g = a["group"]
        locked = doc(b["file"])["groups"][g]
        require(
            a["matrix"] == b["batch"]
            and a["sameBinary"]
            and path.startswith(f"{path[:3]}/engineering-{g}")
            and all(a[k] == locked[k] for k in ("binarySha256", "frontendSha256")),
            "Mismatched engineering build",
        )
        f = a["suites"]["frontend"]
        result = dict(
            run=a["run"],
            status=f["status"],
            notRun=f.get("notRun", []),
            tap={k: v for k, v in f["tap"].items() if k in ("fe13", "workspace-domains")},
        )
        if path == "010/engineering-B-repeat.json":
            require(a["controls"]["matrixRun"] == b["runs"]["B"], "Wrong shutdown controls")
            result["pythonAfterServe"] = f["sharedLogin"]["pythonAfterServe"]
            result["controls"] = [[r["exit"], r["pythonAfterServe"]] for r in a["controls"]["trials"]]
        return result
    if kind == "upload-callers":
        require(a["commit"] == b["pins"][FE] and a["scope"] == "chromium-mock", "Unmatched mock")
        return dict(scope=a["scope"])
    if kind == "navigation" and "excluded" in a:
        return navigation(a, b)
    source = a.get("source", a)
    if not isinstance(source, dict):
        source = a
    if "batch" in source:
        require(source["batch"] == b["batch"], f"Wrong batch {path}")
    else:
        require(source["matrix"] in (b["sha256"], b["batch"]), f"Wrong matrix {path}")
    if "pins" in source:
        require(source["pins"] == b["pins"], f"Wrong pins {path}")
    if "run" in source:
        require(source["run"] == b["runs"][source["group"]], f"Wrong group {path}")
    for holder in a["attempts"] if kind == "goal-reentry" else [source]:
        for g, t in holder.get("groups", {}).items():
            require(t["run"] == b["runs"][g], f"Wrong run {path}")
    if kind == "upload-controls":
        require(a["commit"] == b["pins"][FE] and a["scope"] == "mock", "Wrong control fixture")
    return summaries(kind, a, b)


def supplements(found, files):
    result = {}
    for path in files:
        kind = family(path)
        if not kind:
            continue
        data = evidence(path)
        info = extra_file(path, kind, data)
        result[path] = dict(sha256=checksum(content(BASE + path)), **info)
        for n in LINKS[kind]:
            # Only 010 and 011 engineering runs contain the upload suite in question.
            if kind == "engineering" and (
                (n == 56 and path[:3] not in ("010", "011"))
                or (n == 57 and not path.startswith("010/engineering-B"))
            ):
                continue
            if n == 53 and kind == "navigation" and not path.endswith("/navigation.json"):
                continue
            found[n].setdefault("relatedFiles", []).append(path)
    return result
