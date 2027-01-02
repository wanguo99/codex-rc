"""Validate the three open P2 reports at 27717def. Read published Git objects only."""

import argparse
from collections import Counter
from functools import cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re

from batch import BE, FE, INT, ROOT, git, require
import issue_index as prior
from issue_followup import FIELDS, SNAPSHOT as PREVIOUS
import order_observation as order
import prompt_followup as prompt
import rollback_results as recovery

SNAPSHOT = "27717def50afd8a374be27c1919dcdfc50998c87"
TABLE = ROOT / "docs/issues/handoff.tsv"
PROGRESS = "docs/progress/integration.jsonl"
# The order_seen first exit is only in PROGRESS, with two log prefixes in order.md.
# The incremental assembly identifies the input. It is not a per-case observation.
SCOPE = {
    "INT-049": (
        "006",
        {INT, FE},
        "006/order.md|006/increment.json#groups/D",
        "006/order.md|006/order-observation.json#cases|007/order-observation.json#cases",
    ),
    "INT-050": (
        "007",
        {FE, INT},
        "007/draft-loss.jsonl#prompt-server|007/drafts.md",
        "007/draft-repeat.jsonl#prompt-server|007/prompt-repeat.jsonl#prompt-reopen|"
        + "|".join(f"007/prompt-followup-{i:02}.json#observations" for i in range(1, 4)),
    ),
    "INT-051": (
        "007",
        {"main", INT},
        "007/recovery-AC.json#results|007/recovery-BD.json#results|007/reconnect.md",
        "007/recovery-AC.json#boundaryRechecks|007/reconnect.md",
    ),
}


def reports(sha):
    raw = prior.read(sha, prior.REPORT).decode()
    # Preserve the link target and original line numbers for both types of linked heading.
    return prior.reports(re.sub(r"(?m)^- \*\*\[(?=INT-\d{3} · P[0-3] · )", "- **", raw))


@cache
def history():
    first = {}
    revisions = git(ROOT, "log", "--reverse", "--format=%H", f"{PREVIOUS}..{SNAPSHOT}", "--", prior.REPORT)
    for sha in revisions.decode().splitlines():
        for key, (priority, line, _) in reports(sha).items():
            if key in SCOPE:
                first.setdefault(key, (priority, sha, line))
    previous, current = reports(PREVIOUS), reports(SNAPSHOT)
    require(
        previous.keys() == {f"INT-{n:03}" for n in range(1, 49)}
        and previous.keys() <= current.keys()
        and current.keys() - previous.keys() == first.keys() == SCOPE.keys(),
        "Gap in published handoff",
    )
    return first, current


@cache
def data(path):
    raw = prior.read(SNAPSHOT, "docs/acceptance/" + path)
    if path.endswith(".md"):
        return raw.decode()
    if path.endswith(".jsonl"):
        return [json.loads(line, object_pairs_hook=order.unique) for line in raw.splitlines()]
    return json.loads(raw, object_pairs_hook=order.unique)


@cache
def batch(number):
    kind, identifier, pin_sha = order.BATCHES[number]
    pins = prior.read(SNAPSHOT, f"integration/batches/{number}.json")
    versions = prior.read(SNAPSHOT, f"docs/acceptance/{number}/versions.json")
    matrix = data(f"{number}/{kind}.json")
    branches = matrix["branches"]
    require(
        sha256(pins).hexdigest() == pin_sha
        and set(branches) == {FE, BE, INT, "main"}
        and json.loads(pins) == {k: v["commit"] for k, v in branches.items()}
        and sha256(versions).hexdigest() == matrix["versions"]
        and json.loads(versions)["branches"] == branches
        and json.loads(versions)["batch"] == matrix["batch"] == identifier
        and set(matrix["groups"]) == set("CD" if number == "006" else "ABCD"),
        "Unmatched inputs",
    )
    for proof in matrix["groups"].values():
        require(
            proof["run"]
            and all(prior.DIGEST.fullmatch(proof[k]) for k in ("binarySha256", "frontendSha256")),
            "Incomplete build",
        )
    return matrix


def check_progress(number, issue, **counts):
    matches = [
        item
        for item in map(json.loads, prior.read(SNAPSHOT, PROGRESS).splitlines())
        if item["pins"] == number and issue in item.get("scope", "")
    ]
    require(
        len(matches) == 1
        and matches[0]["run"] == batch(number)["batch"]
        and all(type(matches[0][k]) is int and matches[0][k] == v for k, v in counts.items()),
        f"{issue}: conflicting progress or exit",
    )


def check_order(number, report):
    matrix = batch(number)
    proof = matrix["groups"]["D"]
    backend = matrix["branches"][BE]["commit"]
    source = prior.read(backend, "scripts/" + order.SCRIPT)
    require(
        report["batch"] == matrix["batch"]
        and all(
            sha256(prior.read(backend, "scripts/" + k)).hexdigest() == value
            for k, value in order.HELPERS.items()
        )
        and report["group"] == "D"
        and all(report[k] == proof[k] for k in ("run", "binarySha256", "frontendSha256"))
        and report["diagnostic"] == "order_seen"
        and report["originalSha256"] == order.ORIGINAL
        and report["diagnosticSha256"] == sha256(order.instrument(source)).hexdigest()
        and report["attempt"]["exit"] == 0
        and prior.DIGEST.fullmatch(report["resultLog"]),
        "Different order probe or input",
    )
    require(len(report["cases"]) == len(order.CASES), "Incomplete order diagnosis")
    for row, (side, case) in zip(report["cases"], order.CASES, strict=True):
        browser = order.observation(json.dumps(row["browser"]), case)
        require(
            (row["side"], row["case"]) == (side, case)
            and row["nativePassed"] is browser["uiComplete"] is True
            and all(
                not v["timedOut"]
                and v["elapsedMs"] <= 5000
                and v["workspace"] == v["store"] == 1
                and v["screen"] == dict(visible=True, views=1, distanceToTail=0)
                for v in browser["visits"]
            ),
            "Missing read or native check",
        )
    return len(report["cases"])


def ordered():
    doc = data("006/order.md")
    require(
        all(
            s in doc
            for s in (
                "首轮在第七场停止",
                "Python 对照的排序竞争",
                "尚未收到 409",
                "八场全部完成",
                "4777dd5f85131f19",
                "de78e9342ac0659c",
            )
        ),
        "Missing order first run or retry",
    )
    n, m = [check_order(i, data(i + "/order-observation.json")) for i in ("006", "007")]
    check_progress("006", "INT-049", initialExit=1, repeatExit=0, diagnosticCases=n, conflictSeenWrites=0)
    check_progress("007", "INT-049", diagnosticCases=m, observedReads=m * 2, seenWrites=2)
    return {
        "首轮D": "006 原样 0/1，前 6 场完成，第 7 场中断，第 8 场未开始",
        "复测D": f"006 原样 1/1，诊断 {n}/{n}。007 诊断 {m}/{m}",
    }


def fraction(rows):
    return f"{sum(r['passed'] for r in rows)}/{len(rows)}"


def prompt_rows(rows, groups, engines, views, case, *, initial=False, diagnostic=False):
    matrix = batch("007")
    expected = set(product(groups, engines, views, ("clients", case)))
    for r in rows:
        group, engine, view, name = key = tuple(r[k] for k in ("group", "engine", "view", "case"))
        require(
            key in expected
            and r["batch"] == matrix["batch"]
            and r["run"] == matrix["groups"][group]["run"]
            and r["assets"] is True
            and type(r["passed"]) is bool
            and type(r["exit"]) is int
            and r["exit"] == int(not r["passed"]),
            "Mixed or missing prompt input",
        )
        expected.remove(key)
        checks = r["checks"]
        if name == "clients":
            require(r["passed"] and checks == prompt.CLIENTS, "Unverified control")
        elif diagnostic:
            samples = [{k: v for k, v in s.items() if k not in prompt.DERIVED} for s in r["followups"]]
            require(
                r["passed"]
                and json.dumps(prompt.inspect(r, samples), sort_keys=True)
                == json.dumps(r["followups"], sort_keys=True),
                "Wrong prompt components",
            )
        elif group in "AC":
            first = initial and group == "C" and engine == "chromium" and view == "desktop"
            require(
                not r["passed"]
                and not any(k.startswith(prompt.CHECK) for k in checks)
                and (
                    r["failure"] == "INT.prompt.first.1"
                    if first
                    else r["failure"] in ("INT.prompt.reopened.1", "INT.prompt.reopened.2")
                ),
                "Unreached save was scored",
            )
        else:
            failure = initial and group == "D" and engine == "chromium" and view == "desktop"
            prefix = prompt.PREFIX[2:] if case == "prompt-reopen" else prompt.PREFIX
            sequence = prefix + [prompt.CHECK + "1"]
            if failure:
                require(
                    not r["passed"]
                    and r["failure"] == prompt.CHECK + "2"
                    and checks == sequence
                    and "followups" not in r,
                    "Changed first failure",
                )
            else:
                require(
                    r["passed"] and checks == sequence + [prompt.CHECK + "2", *prompt.SCOPE],
                    "Missing explicit save",
                )
    require(not expected, "Partial prompt matrix")
    return {g: fraction([r for r in rows if r["group"] == g and r["case"] == case]) for g in groups}


def diagnostic(doc):
    matrix = batch("007")
    proof = {g: {k: matrix["groups"][g][k] for k in ("binarySha256", "frontendSha256", "run")} for g in "BD"}
    require(
        doc["batch"] == matrix["batch"]
        and doc["number"] == "007"
        and doc["builds"] == proof
        and doc["matrix"]
        == prompt.MATRIX
        == sha256(prior.read(SNAPSHOT, "docs/acceptance/007/matrix.json")).hexdigest()
        and (doc["purpose"], doc["engine"], doc["view"]) == ("prompt-followup", "chromium", "desktop")
        and doc["promptServer"] == prompt.SERVER
        and set(doc["tools"])
        == {"prompt_followup.py", "current_pairs.py", "explain.py", "paired.py", "rollup.py"}
        and all(
            sha256(prior.read(SNAPSHOT, "integration/" + k)).hexdigest() == v for k, v in doc["tools"].items()
        )
        and doc["diagnostic"] == "cee4d9234ac57882681bb344a318ed2a84e0f12db140f31d022d193fcc54231d",
        "Different follow-up program",
    )
    return prompt_rows(doc["observations"], "BD", ["chromium"], ["desktop"], "prompt-server", diagnostic=True)


def prompts():
    first = prompt_rows(
        data("007/draft-loss.jsonl"), "ABCD", recovery.ENGINES, recovery.VIEWS, "prompt-server", initial=True
    )
    repeat = prompt_rows(data("007/draft-repeat.jsonl"), "CD", ["chromium"], ["desktop"], "prompt-server")
    control = prompt_rows(
        data("007/prompt-repeat.jsonl"), "ABCD", ["chromium"], recovery.VIEWS, "prompt-reopen"
    )
    rounds = [diagnostic(data(f"007/prompt-followup-{i:02}.json")) for i in range(1, 4)]
    n = len(rounds)
    check_progress("007", "INT-050", promptFirstGap=11, promptFirstIncomplete=1, followupDiagnostic=n * 2)
    return {
        "首轮A": f"007 主体 {first['A']}，均停在重开编辑，未达后续保存",
        "首轮B": f"007 主体 {first['B']}",
        "首轮C": f"007 主体 {first['C']}，5 场重开编辑中断，1 场首包未完整，均未达后续保存",
        "首轮D": f"007 主体 {first['D']}，Chromium 桌面第二端后续保存未通过",
        "复测A": f"007 重开对照 {control['A']}，未达后续保存",
        "复测B": f"007 重开对照 {control['B']}，分项 {n}/{n}",
        "复测C": f"007 原样 {repeat['C']}、重开对照 {control['C']}，均未达后续保存",
        "复测D": f"007 原样 {repeat['D']}、重开对照 {control['D']}，分项 {n}/{n}",
    }


def check_recovery(pair, doc):
    matrix = batch("007")
    runs = {g: matrix["groups"][g]["run"] for g in set("A" + pair)}
    require(
        doc["batch"] == matrix["batch"]
        and doc["web"] == pair
        and doc["sourceProgram"] == runs["A"]
        and doc["source"] == doc["rollback"] == recovery.COUNTS
        and doc["imported"] == recovery.COUNTS | {"web_sessions": 0}
        and doc["testedStates"] == recovery.STATUSES
        and doc["pendingConverted"] == 2
        and doc["defaultPolicy"] == "legacy"
        and doc["manualDisconnect"] is False
        and doc["priorVerification"] is True
        and doc["profileRevisions"] == [0, 1, 2]
        and doc["unchangedAuthority"] is doc["independentInstances"] is True,
        "Wrong rollback source or state",
    )
    cases = [(pair[0], "auto")] + [(pair[1], mode) for mode in ("auto", "manual", "restart")]
    expected = set(product(cases, recovery.ENGINES, recovery.VIEWS))
    retries = doc.get("boundaryRechecks", [])
    require(len(retries) == (5 if pair == "AC" else 0), "Wrong boundary series")
    for i, r in enumerate([*doc["results"], *retries]):
        first = i < len(doc["results"])
        group, mode = r["group"], r["mode"]
        key = ((group, mode), r["engine"], r["view"])
        affected = key == (("A", "auto"), "webkit", "touch")
        require(
            r["runs"] == runs
            and "boundary" not in r
            and (key in expected if first else affected)
            and (not affected or r["browser"] == "27.2"),
            "Mixed recovery case or retroactive classification",
        )
        if first:
            expected.remove(key)
        offline = group in "CD" and mode == "auto"
        guard = first and affected
        checks = [] if offline else recovery.PRE_BOUNDARY + ([] if guard else prompt.SCOPE)
        require(
            r["passed"] is (not offline and not guard)
            and all(type(r[k]) is int for k in ("browserLine", "authAttempts", "responses", "replays"))
            and r["checks"] == checks
            and r.get("failure") == ("FE3.account.scope" if guard else None)
            and r["browserLine"] == (133 if offline else 35 if guard else 0)
            and r["state"] == ("offline" if offline else "online")
            and r["authAttempts"] == int(not offline)
            and r["responses"] == (0 if offline else 2)
            and r["replays"] in ((1, 2) if mode == "restart" else (int(not offline),)),
            "Missing guard or wrong response count",
        )
    require(not expected, "Partial rollback matrix")
    return {
        (g, m): fraction([r for r in doc["results"] if (r["group"], r["mode"]) == (g, m)]) for g, m in cases
    }


def rollback():
    doc = data("007/reconnect.md")
    require("前两次用原检查" in doc and "后三次保留相同断言" in doc, "Missing diagnostic split")
    result = {}
    for pair in ("AC", "BD"):
        a, b = pair
        counts = check_recovery(pair, data("007/recovery-" + pair + ".json"))
        result["首轮" + a] = f"007 配套回退 {counts[a, 'auto']}" + (
            "，WebKit 触摸末尾失败" if a == "A" else ""
        )
        result["首轮" + b] = (
            f"007 仅导入组，自动 {counts[b, 'auto']}、手动 {counts[b, 'manual']}、"
            f"随后重启 {counts[b, 'restart']}，未执行配套回退"
        )
    retries = data("007/recovery-AC.json")["boundaryRechecks"]
    result["复测A"] = f"007 原检查 {fraction(retries[:2])}、附分类 {fraction(retries[2:])}，均完成 15 条检查"
    check_progress("007", "INT-051", tested=48, completed=35, independentRecheck=len(retries))
    return result


@cache
def scores():
    return {"INT-049": ordered(), "INT-050": prompts(), "INT-051": rollback()}


def check_row(row, first, current):
    key = row["编号"]
    number, owners, initial, retests = SCOPE[key]
    priority, line, source = current
    require(
        (row["首报优先级"], row["首报提交"], row["首报行"]) == first
        and (row["优先级"], row["快照行"]) == (priority, line),
        f"{key}: wrong report or priority",
    )
    require(
        row["原批次"] == number and set(prior.tokens(row["责任分支"], key)) == owners,
        f"{key}: wrong batch or assignment",
    )
    require(
        row["状态"] == "未关闭" and row["修复提交"] == "未交付" and row["归因边界"].startswith("待核，"),
        f"{key}: premature resolution",
    )
    require((row["首轮证据"], row["复测证据"]) == (initial, retests), f"{key}: mixed evidence")
    files = set()
    for ref in (initial + "|" + retests).split("|"):
        batch_id, name, kind, selector = prior.REFERENCE.fullmatch(ref).groups()
        path = batch_id + "/" + name
        files.add(path)
        doc = data(path)
        if kind == "jsonl":
            require(any(r["case"] == selector for r in doc), f"{key}: missing case")
        elif selector:
            for field in selector.split("/"):
                require(field in doc, f"{key}: missing evidence field")
                doc = doc[field]
        require(doc, f"{key}: empty evidence")
    require(set(prior.LINK.findall(source)) & files, f"{key}: missing source link")
    declared = prior.declared(source)
    if key == "INT-050":
        # The numbered heading names W and H. The feature mapping is in its linked section.
        section = data("007/drafts.md").split("## INT-050 ·", 1)[1].splitlines()[2]
        declared.update(prior.declared(section))
    given = set()
    for field, allowed in prior.inventory(batch(number)["branches"]["main"]["commit"]).items():
        values = set(prior.tokens(row[field], key))
        require(values <= allowed, f"{key}: wrong inventory IDs")
        given.update(values)
    require(given == declared, f"{key}: missing or unrelated IDs")
    expected = scores()[key]
    for label, empty in (("首轮", "未执行"), ("复测", "未复测")):
        for g in "ABCD":
            col = label + g
            require(row[col] == expected.get(col, empty), f"{key}: changed outcome for {col}")
    native = {
        "INT-049": (
            "首轮中断场原生次数未核实",
            "每场每目标认证和恢复各 1 次，原生答复 0",
            "冲突交付前后浏览器 H074 均 0",
        ),
        "INT-050": (
            "原生次数未核实",
            "设备一 GET 2 次、PUT 2 次，设备二 GET 4 次、PUT 2 次",
            "均为浏览器请求",
        ),
        "INT-051": ("合成认证 1 次、重放 1 次、答复 2 次", "其余原生次数未核实"),
    }
    require(all(s in row["原生次数"] for s in native[key]), f"{key}: missing native count boundary")


def validate(text):
    lines = text.splitlines()
    require(lines and lines[0].split("\t") == FIELDS, "Wrong handoff columns")
    rows = []
    for i, line in enumerate(lines[1:], 2):
        cells = line.split("\t")
        require(
            len(cells) == len(FIELDS)
            and all(c and c.strip() == c and c.isprintable() and c[0] not in "@+=-" for c in cells),
            f"Line {i}: malformed field",
        )
        rows.append(dict(zip(FIELDS, cells, strict=True)))
    require([r["编号"] for r in rows] == list(SCOPE), "Missing, duplicate or reordered issue")
    first, current = history()
    for row in rows:
        key = row["编号"]
        check_row(row, first[key], current[key])
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path, nargs="?", default=TABLE)
    rows = validate(parser.parse_args().table.read_text(encoding="utf-8"))
    result = {field: Counter(r[field] for r in rows) for field in ("优先级", "原批次", "状态")}
    print(json.dumps({"快照": SNAPSHOT, "问题数": len(rows), **result}, ensure_ascii=False, sort_keys=True))
