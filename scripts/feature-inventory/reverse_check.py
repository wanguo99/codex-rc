"""Reconcile published files from Git objects alone. No imports from the scanner, index or report builder."""

import ast
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/feature-inventory"
HTTP = {"get", "put", "post", "patch", "delete", "head", "options", "trace"}
GAPS = {"部分实现", "占位实现", "未实现", "待核实"}
PRODUCT = ["backend", "tests", "frontend", "docs/api-v2.json", "docs/events-v2.json"]
FORMULA = re.compile(r"^\s*[+\-=@＝＋－＠]")
INVENTORY = ("docs/feature-inventory/", "scripts/feature-inventory/")
LOCATIONS = {4: "frontend/src/", 5: "backend/codex_rc/", 10: "rust/src/", 12: ""}


def check(test, why):
    if not test:
        raise ValueError(why)


def equal(expected, observed, what):
    if expected != observed:
        a, b = Counter(expected), Counter(observed)
        raise ValueError(f"{what}: missing {list((a - b).items())[:4]}, extra {list((b - a).items())[:4]}")


def git(*args, data=None):
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    return subprocess.check_output(["git", *args], input=data, cwd=ROOT, env=env)


def tree(revision):
    check(re.fullmatch("[a-f0-9]{40}", revision), "Expected a full Git revision")
    names = git("ls-tree", "-r", "-z", revision).decode().rstrip("\0").split("\0")
    return {n.split("\t", 1)[1]: n.split("\t", 1)[0].split()[-1] for n in names}


def blobs(entries):
    objects = list(dict.fromkeys(entries.values()))
    buf = io.BytesIO(git("cat-file", "--batch", data=("\n".join(objects) + "\n").encode()))
    raw = {}
    for oid in objects:
        key, kind, size = buf.readline().decode().split()
        check(key == oid and kind == "blob", oid)
        raw[oid] = buf.read(int(size))
        check(buf.read(1) == b"\n", oid)
    return {p: raw[oid] for p, oid in entries.items()}


def read(name):
    return (DOC / name).read_text(encoding="utf-8")


def records(name, expected_header=None):
    path = DOC / name
    with (gzip.open if name.endswith(".gz") else open)(path, "rt", encoding="utf-8-sig", newline="") as fp:
        rows = csv.reader(fp, strict=True)
        header = next(rows)
        check(all(v and not FORMULA.match(v) for v in header), f"{name}: unsafe header")
        if expected_header is not None:
            check(header == expected_header, f"{name}: HTML/CSV header mismatch")
        for n, row in enumerate(rows, 2):
            check(
                len(row) == len(header) and all(not FORMULA.match(v) and len(v) < 32767 for v in row),
                f"{name}:{n}",
            )
            yield [v[1:] if v.startswith("'") and FORMULA.match(v[1:]) else v for v in row]


def unique(rows, col=0):
    result = {}
    for row in rows:
        check(row[col] not in result, f"duplicate {row[col]}")
        result[row[col]] = row
    return result


def split(ids):
    return set(ids.split(",")) if ids else set()


def source_positions(col, value):
    if value == "-":
        return
    for loc in value.split(";"):
        path, line = loc.rsplit(":", 1)
        yield path[1:] if path.startswith("^") else LOCATIONS[col] + path, int(line)


def sources(base):
    main, rust = (tree(base[k]) for k in ("main", "rust"))
    check(len(main) == base["files"] and main.keys() <= rust.keys(), "tree drift")
    for p in PRODUCT:
        check(not git("diff", "--name-only", base["main"], base["rust"], "--", p), p)
    check(not git("diff", "--name-only", base["main"], "--", *PRODUCT), "working product drift")
    check(
        not git(
            "diff", "--name-only", base["rust"], "--", "rust", "scripts", ":!scripts/feature-inventory/**"
        ),
        "Rust source or product tools drift",
    )
    # The merge includes the previous inventory. A path tracked on main always
    # belongs to the original audit, even under one of these two directories.
    support = {p: rust[p] for p in rust.keys() - main.keys() if p.startswith(INVENTORY)}
    rust = {p: oid for p, oid in rust.items() if p not in support}
    archive = unique(records("support-files.csv"))
    previous = tree(git("rev-parse", base["rust"] + "^1").decode().strip())
    prior_support = {p: oid for p, oid in previous.items() if p.startswith(INVENTORY) and p not in main}
    check(support == prior_support and archive.keys() == support.keys(), "previous inventory coverage")
    for path, (_, category, reason, oid) in archive.items():
        check(category.strip() and reason.strip() and oid == support[path], f"support file {path}")
    files = unique(records("files.csv"), 1)
    check(files.keys() == rust.keys(), "missing or unexpected inventory files")
    for p, x in files.items():
        check(x[12:] == [main.get(p, ""), rust[p]] and all(x[2:5]), p)
    print(
        f"Git: {len(main)} baseline, {len(rust) - len(main)} additions, "
        f"{len(support)} previous inventory files checked separately, product unchanged"
    )
    return files, blobs(rust | main)


def features(stats, page, content):
    catalog = [
        line.split("|")
        for file in sorted((DOC / "domains").glob("F*.psv"))
        for line in read(file).splitlines()
    ]
    items = unique(catalog)
    output = unique(records("features.csv"))
    check(
        catalog == page["rows"] and output.keys() == items.keys() and len(items) == stats["features"],
        "catalog export differs",
    )
    domains = json.loads(read("domains.json"))
    check(
        len({x[1] for x in catalog}) == len(items)
        and {f"F{i:02}" for i in range(1, 25)} <= domains.keys() == {x[:3] for x in items},
        "feature titles/domains",
    )
    check(len(page["meta"]) == len(items) and set(page["cases"]) == set(items), "HTML feature metadata")
    for code, x in items.items():
        row = output[code]
        check(row[1] == domains[code[:3]], code)
        check(
            len(x) == 14
            and all(x)
            and x[1:4] == row[2:5]
            and x[6:10] == row[7:11]
            and x[11] == row[12]
            and x[13] == row[14],
            code,
        )
        check(row[15:18] + [row[19]] == page["meta"][code], code)
        locations = "; ".join(f"{p}:{i}" for p, i, *_ in page["cases"][code])
        check(row[13] == (locations or "无对应位置"), code)
        for col in LOCATIONS:
            if x[col] == "-":
                if col != 12:
                    check(row[col + 1] == "无对应位置", code)
                continue
            for name, i in source_positions(col, x[col]):
                check(
                    name in content
                    and 1 <= i <= content[name].count(b"\n") + 1
                    and f"{name}:{i}" in row[col + 1],
                    f"{code} {name}:{i}",
                )
    gaps = unique(records("gaps.csv"), 2)
    check(
        gaps.keys() == {x[0] for x in catalog if x[9] in GAPS} and len(gaps) == stats["gaps"],
        "gap population",
    )
    for code, x in gaps.items():
        check(x[4:7] == [items[code][i] for i in (1, 9, 11)] and x[10] == items[code][13], code)
    check(Counter(x[9] for x in catalog) == Counter(stats["status"]), "status totals")
    for i, k in enumerate(("all", "main", "rust")):
        check(Counter(x[15 + i] for x in output.values()) == Counter(stats["test"][k]), k)
    print(f"Features: {len(items)} unique behaviors, {len(gaps)} gaps")
    return items


def examine_python(path, data, landmarks, routes, event_path):
    for node in ast.walk(ast.parse(data, filename=path)):
        kind = None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "definition"
            # A separate packaging probe has a fixture app serving its own GET /.
            for d in node.decorator_list if path.startswith("backend/") else []:
                if not isinstance(d, ast.Call) or not isinstance(d.func, ast.Attribute):
                    continue
                if d.func.attr not in HTTP | {"websocket"} or not d.args:
                    continue
                verb = "WS" if d.func.attr == "websocket" else d.func.attr.upper()
                url = d.args[0]
                endpoint = (
                    event_path
                    if isinstance(url, ast.Name) and url.id == "EVENT_PATH"
                    else ast.literal_eval(url)
                )
                check((verb, endpoint) not in routes, f"duplicate route {endpoint}")
                routes[verb, endpoint] = f"{path}:{d.lineno}"
        elif isinstance(node, ast.Call):
            kind = "invocation"
            if isinstance(node.func, ast.Attribute):
                if node.func.attr in ("add_argument", "add_parser", "add_subparsers"):
                    landmarks[path, node.lineno, "cli"] += 1
                if (
                    node.func.attr == "mount"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "app"
                    and path.startswith("backend/")
                ):
                    routes["挂载", ast.literal_eval(node.args[0])] = f"{path}:{node.lineno}"
        elif isinstance(node, ast.Assert):
            kind = "invocation"
        elif isinstance(node, ast.Lambda):
            kind = "lambda"
        elif isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "MIGRATIONS" for t in node.targets
        ):
            for key in node.value.keys:
                landmarks[path, key.lineno, f"migration:{ast.literal_eval(key)}"] += 1
        if kind:
            landmarks[path, node.lineno, kind] += 1


def lines(text, pattern):
    for match in re.finditer(pattern, text, re.MULTILINE):
        yield text.count("\n", 0, match.start()) + 1


def landmarks_in(content):
    expected = Counter()
    routes = {}
    event_path = json.loads(content["docs/events-v2.json"])["x-path"]
    for p, raw in content.items():
        if p.endswith(".py"):
            examine_python(p, raw, expected, routes, event_path)
        elif p.endswith((".mjs", ".js", ".ts")) and p.startswith("frontend/tests/"):
            for i in lines(raw.decode(), r"^[ \t]*(?:test|it)(?:\.(?:skip|only|todo))?\s*\("):
                expected[p, i, "test"] += 1
        elif p.endswith(".rs"):
            for i in lines(raw.decode(), r"(?<=\n)[ \t]*(?:async\s+)?fn [a-zA-Z_]\w*\s*\("):
                if re.fullmatch(r"\s*#\[(?:tokio::)?test\]\s*", raw.splitlines()[i - 2].decode()):
                    expected[p, i, "test"] += 1
        elif p.endswith(".vue"):
            text = raw.decode()
            # Lexical check on source markup, independent of the Vue compiler's directive nodes.
            start = text.index("<template")
            body = "\n" * text.count("\n", 0, start) + text[start : text.rindex("</template>")]
            for i in lines(body, r"(?<!\S)(?:@[\w:.-]+|v-on[\w:.-]*|v-model[\w:.-]*)(?=[\s=>]|/>)"):
                expected[p, i, "event"] += 1
            for i in lines(
                body,
                r"<(?:button|textarea|input|select|option|form|a|dialog|details|summary|label)(?=[\s/>])",
            ):
                expected[p, i, "control"] += 1
    return expected, routes


def contracts(base, items, content, routes, stats):
    api = json.loads(content["docs/api-v2.json"])["paths"]
    required = {(method.upper(), p) for p, desc in api.items() for method in desc if method in HTTP}
    interfaces = list(records("interfaces.csv"))
    stock = {(r[1], r[2]): r for r in interfaces if r[0] == "HTTP v2"}
    check(
        len(api) == base["paths"] and len(required) == base["operations"] and required == stock.keys(),
        "HTTP contract",
    )
    check(
        routes == {(r[1], r[2]): r[4] for r in interfaces if r[0] != "Rust 扩展"}
        and len(interfaces) == len(routes) + 1,
        "decorator locations",
    )
    check(Counter(r[6] for r in stock.values()) == Counter(stats["http"]), "route statistics")
    # An Axum fallback is not a JSON API handler. Check the distinction against
    # the original Rust sources and the separate, authenticated browser probes.
    missing = {key for key, row in stock.items() if row[6] == "未注册"}
    order = ("PATCH", "/api/v2/session-order")
    check(missing == {order} and not stock[order][8] and "405" in stock[order][9], "unregistered API")
    check(
        all(b"/session-order" not in v for p, v in content.items() if p.startswith("rust/src/")),
        "new Rust handler requires review",
    )
    result = json.loads(read("results.json"))["supplementary"]
    check(
        result["stockSmoke"] == "failed"
        and result["anonymous"] == {"tested": len(stock), "deviations": {" ".join(order): 405}},
        "original smoke and anonymous route probe",
    )
    seen = set()
    for case in result["order"]:
        key = (case["gesture"], case["targets"])
        check(key not in seen and case["status"] == 405 and not case["stub"], "order status")
        check(
            case["rereads"] == key[1] and all(case[k] for k in ("reversed", "restored", "unchanged")),
            "fresh order reconciliation",
        )
        seen.add(key)
    check(seen == {(g, n) for g in ("keyboard", "drag") for n in (1, 2)}, "order probes")
    check(
        all(x[9] != "已实现" for x in items.values() if " ".join(order) in x[6].split(";")),
        "order classified as available",
    )
    for r in interfaces:
        if r[0] == "Rust 扩展":
            check(r[1:3] == ["POST", "/api/v2/enroll-macos-ssh"] and r[7] and r[9], r[2])
            continue
        check(split(r[3]) <= items.keys() and r[3], r[2])
        if r[0] in {"HTTP v2", "WebSocket"}:
            refs = {
                code for code, x in items.items() if r[1] + " " + r[2] in {s.strip() for s in x[6].split(";")}
            }
            check(split(r[3]) == refs, f"feature mismatch {r[1]} {r[2]}")
    stubs = re.findall(rb'\(Method::([A-Z]+), "([^"]+)", (\w+)\)', content["rust/src/stubs.rs"])

    def canonical(path):
        return re.sub(r"\{[^}]+\}", "{}", path)

    exported = Counter(
        (m, canonical(p), x[8]) for (m, p), x in stock.items() if x[6] in ("明确拒绝", "占位响应")
    )
    equal(
        Counter((m.decode(), canonical("/api/v2" + p.decode()), reply.decode()) for m, p, reply in stubs),
        exported,
        "stub table",
    )
    events = json.loads(content["docs/events-v2.json"])
    term = events["x-ssh-terminal"]
    check({p for verb, p in routes if verb == "WS"} == {events["x-path"], term["path"]}, "WS URLs")

    def name(ref):
        return events["$defs"][ref["$ref"].split("/")[-1]]["properties"]["type"]["const"]

    kinds = {("events", "服务端", name(ref)) for ref in events["anyOf"]}
    kinds.update(("events", "客户端", t) for t in events["x-client-message"]["discriminator"]["mapping"])
    for field, direction in (("control", "客户端"), ("server", "服务端")):
        kinds.update(("terminal", direction, t) for t in term[field])
    ws = list(records("websocket.csv"))
    equal(Counter(kinds), Counter((r[0], r[2], r[3]) for r in ws if r[1] == "契约类型"), "channel directions")
    for channel, controls in (
        ("events", set(events["x-close"])),
        ("terminal", {"二进制输入", "二进制输出", "1008"}),
    ):
        check(controls | {"握手"} <= {r[3] for r in ws if r[0] == channel}, channel)
    for filename, idx in (("websocket.csv", 4), ("protocol.csv", 2), ("migrations.csv", 4)):
        for row in records(filename):
            check(
                split(row[idx]) <= items.keys() and (row[idx] or (filename == "migrations.csv" and row[5])),
                row[0],
            )
    print(
        f"Contracts: {len(api)} paths, {len(stock)} methods, {len(stubs)} stubs, {len(kinds)} typed WS messages, {len(ws)} WS records"
    )


def audit_units(stats, files, content, items, expected):
    observed = Counter()
    counts = defaultdict(Counter)
    ceilings = {p: len(raw.splitlines()) for p, raw in content.items()}
    interactions = Counter()
    tests = unique(records("tests.csv"), 2)
    controls = unique(records("controls.csv"))
    cases = defaultdict(list)
    bindings = defaultdict(set)
    for sheet in (DOC / "bindings").glob("*.psv"):
        for line in read(sheet).splitlines():
            p, span, ids = line.split("|")
            if p.startswith("frontend/"):
                start, end = map(int, span.split("-"))
                for i in range(start, end + 1):
                    bindings[p, i].update(split(ids))
    for n, row in enumerate(records("code-units.csv.gz"), 1):
        number, side, p, first, last, kind, _, name, _, how, ids, category, _, note = row
        i, j = int(first), int(last)
        loc = f"{p}:{i}"
        check(int(number) == n and how and category and (ids or note), f"missing attribution at {loc}")
        check(ids == "" or split(ids) <= items.keys(), f"unknown ID at {loc}")
        check(1 <= i <= j <= ceilings[p] and side == files[p][0], loc)
        counts[p][kind] += 1
        counts[p]["linked"] += bool(ids)
        if number in controls:
            check(controls.pop(number) == row, f"control {number} differs")
        if p.endswith(".py"):
            if kind in ("type", "test", "fn"):
                observed[p, i, "definition"] += 1
            if kind in ("cli", "call", "assert", "hook", "worker", "config"):
                observed[p, i, "invocation"] += 1
            if kind in ("lambda", "cli"):
                observed[p, i, kind] += 1
            if kind == "migration":
                observed[p, i, f"migration:{name}"] += 1
        elif kind == "test" or (kind == "event" and p.endswith(".vue")):
            observed[p, i, kind] += 1
        if (
            kind == "control"
            and p.endswith(".vue")
            and name in "button textarea input select option form a dialog details summary label".split()
        ):
            observed[p, i, kind] += 1
        if p.startswith(("frontend/src/", "frontend/public/", "frontend/index.html")) and kind in (
            "event",
            "control",
            "network",
        ):
            interactions[kind] += 1
            check(
                (bindings[p, i] and bindings[p, i] <= split(ids)) or (how == "专用" and note),
                f"unreviewed UI: {loc}",
            )
            check(name != "navigator.locks.request" or kind != "network", loc)
        if kind == "test":
            test = tests.pop(loc)
            check((last, ids, how, note) == (test[4], test[8], test[9], test[10]), loc)
            cases[p].append((i, j, test))
    check(not tests and not controls, "orphaned tests or controls")
    equal(expected, observed, "independent source locations")
    totals = Counter()
    for p, f in files.items():
        c = counts[p]
        a = c.pop("linked", 0)
        n = c.total()
        totals.update(c)
        check([n, a, n - a, c["test"], c["assert"]] == list(map(int, f[5:10])), p)
    check(
        totals == Counter(stats["kinds"])
        and totals.total() == stats["totalUnits"]
        and stats["unclassified"] == 0,
        "code totals",
    )
    check(
        interactions == Counter(stats["controls"])
        and interactions.total() == stats["explicitControlBindings"],
        "interactive coverage",
    )
    print(
        f"Units: {totals.total()}, {expected.total()} independently matched source locations, {interactions.total()} interactive locations"
    )
    return cases


def audit_evidence(cases, items, page):
    joined = defaultdict(list)
    for code, title, side, location, _, run, result, note, mode in records("evidence.csv"):
        p, ln = location.rsplit(":", 1)
        i = int(ln)
        matches = [row for lo, hi, row in cases[p] if lo <= i <= hi]
        if matches:
            test = min(matches, key=lambda row: int(row[4]) - int(row[2].rsplit(":", 1)[1]))
            check(code in split(test[8]), f"unlisted case association {code} {location}")
            check(
                (side, run) == (test[0], test[1]) and (result == test[6] or result == "间接关联"),
                f"{code} {location} grade",
            )
        else:
            check(result not in {"通过", "参数组通过"}, f"no matching declaration {code} {location}")
        check(title == items[code][1] and note, location)
        joined[code].append([p, i, run, result, mode == "按登记用例反查"])
    for code in items:
        check(joined[code] == [entry[:5] for entry in page["cases"][code]], f"evidence drift {code}")
    missing = {r[1] for r in records("open.csv") if r[0] == "逐项证据"}
    check(
        missing == {c for c in items if page["meta"][c][0] != "用例通过" or items[c][9] == "待核实"},
        "pending review table",
    )
    print(
        f"Tests: {sum(map(len, cases.values()))} declarations, {sum(map(len, joined.values()))} links, {len(missing)} features without a named pass"
    )


def comparison_rows(glob):
    for f in sorted((DOC / "comparison").glob(glob)):
        for line in read(f).splitlines():
            yield line.split("|")


def comparison_links(view, stats, usage):
    # Reconstruct the public links from the source sheets, independently of
    # the Markdown generator, the web page's URL encoder and the lockfile.
    projects = unique(comparison_rows("projects.psv"))
    evidence = unique(records("comparison/evidence.csv"))
    facts = unique(comparison_rows("evidence/*.psv"))
    check(projects.keys() == stats["projects"].keys() == view["projects"].keys(), "project keys")
    check(facts.keys() == evidence.keys() == usage.keys() == view["sources"].keys(), "evidence coverage")
    links = {}
    files, spans = defaultdict(set), Counter()
    for ref, (_, alias, ranges, title, fact, scope) in facts.items():
        _, repo, sha, name, _ = projects[alias]
        locs = ranges.split(";")
        check(
            view["sources"][ref] == dict(project=alias, spans=locs, title=title, fact=fact, scope=scope),
            f"HTML evidence {ref}",
        )
        urls = []
        for loc in locs:
            path, lines = loc.rsplit(":", 1)
            files[alias].add(path)
            spans[alias] += 1
            a, b = map(int, lines.split("-"))
            check(0 < a <= b, ref)
            urls.append(f"https://github.com/{repo}/blob/{sha}/{quote(path, safe='/@+')}#L{a}-L{b}")
        links[ref] = urls
        row = evidence[ref]
        check(row[1:7] == [name, repo, sha, title, fact, scope], f"CSV evidence {ref}")
        check(row[7:9] == ["; ".join(locs), "; ".join(urls)], f"CSV locations {ref}")
        check(row[9:] == [str(len(usage[ref])), ",".join(usage[ref])], f"reverse lookup {ref}")
    for alias, (_, repo, sha, name, scope) in projects.items():
        info = dict(repo=repo, sha=sha, name=name, scope=scope)
        check(view["projects"][alias] == info, alias)
        refs = [key for key, row in facts.items() if row[1] == alias]
        keys = {code for ref in refs for code in usage[ref]}
        info.update(features=len(keys), facts=len(refs), files=len(files[alias]), spans=spans[alias])
        check(info == stats["projects"][alias], f"project totals {alias}")
    check(stats["sources"] == len(facts) and stats["spans"] == sum(spans.values()), "reference totals")
    check(stats["files"] == sum(map(len, files.values())), "cited file totals")
    return links, evidence


def audit_comparisons(items, page):
    view = page["comparison"]
    stats = json.loads(read("comparison/stats.json"))
    check(
        stats["baseline"] == {k: json.loads(read("baseline.json"))[k] for k in ("main", "rust")}, "baselines"
    )
    reviews = unique(comparison_rows("reviews/F*.psv"))
    output = unique(records("comparison/recommendations.csv"))
    main = unique(records("features.csv"))
    for sheet in (reviews, output, view["reviews"]):
        check(list(sheet) == list(items), "comparison order or coverage")
    usage, per_domain, per_status = defaultdict(list), defaultdict(Counter), defaultdict(Counter)
    for key, (_, action, relation, references, assessment, proposal, test) in reviews.items():
        refs = [] if references == "-" else references.split(",")
        check((relation == "独立") == (not refs) and len(refs) == len(set(refs)), key)
        check(
            view["reviews"][key]
            == dict(
                action=action,
                relation=relation,
                refs=refs,
                assessment=assessment,
                proposal=proposal,
                test=test,
            ),
            f"HTML review {key}",
        )
        for ref in refs:
            usage[ref].append(key)
        per_domain[key[:3]][action] += 1
        per_status[items[key][9]][action] += 1
    for label, totals in [("domains", per_domain), ("byStatus", per_status)]:
        check(totals == {k: Counter(v) for k, v in stats[label].items()}, f"action totals for {label}")
    check(stats["features"] == len(items), "comparison count")
    for column, label in [(1, "actions"), (2, "relations")]:
        check(Counter(row[column] for row in reviews.values()) == Counter(stats[label]), label)
    links, facts = comparison_links(view, stats, usage)
    examples = unique(comparison_rows("examples.psv"))
    check(examples.keys() == view["projects"].keys() == view["examples"].keys(), "project examples")
    for alias, (_, key, ref, idea, fit) in examples.items():
        check(key in usage[ref] and view["sources"][ref]["project"] == alias, f"example {key} {ref}")
        check(view["examples"][alias] == dict(id=key, ref=ref, idea=idea, fit=fit), f"example {alias}")
    for key, row in output.items():
        feature, review = main[key], reviews[key]
        refs = view["reviews"][key]["refs"]
        cited = [facts[ref] for ref in refs]
        names = dict.fromkeys(entry[1] for entry in cited)
        check(row[:5] == feature[:3] + [feature[10], feature[19]], f"feature status {key}")
        check(row[5:12] == [*review[1:3], "、".join(names), ",".join(refs), *review[4:]], f"proposal {key}")
        check(row[12] == " / ".join(f"{v[0]} {v[1]} · {v[4]}｜{v[5]}｜{v[6]}" for v in cited), f"facts {key}")
        check(row[13] == "; ".join(url for ref in refs for url in links[ref]), f"links {key}")
        check(row[14:] == [feature[i] for i in (3, 12, 5, 6, 11, 13, 14)], f"implementation {key}")
    focus = [
        dict(stage=a, title=b, ids=c.split(","), refs=d.split(","), why=e, how=f, test=g)
        for a, b, c, d, e, f, g in comparison_rows("focus.psv")
    ]
    check(view["focus"] == focus and len(focus) == stats["focusTopics"], "focus topics")
    check(stats["focusFeatures"] == len({k for t in focus for k in t["ids"]}), "focus coverage")
    for section in focus:
        for ref in section["refs"]:
            check(set(section["ids"]).intersection(usage[ref]), f"unrelated focus citation {ref}")
    for domain in per_domain:
        text = read(f"comparison/by-domain/{domain}.md")
        codes = [k for k in items if k[:3] == domain]
        refs = sorted({ref for code in codes for ref in view["reviews"][code]["refs"]})
        check(re.findall(r'<a id="([^"]+)"></a>', text) == [k.lower() for k in codes + refs], domain)
        expected = [url for ref in refs for url in links[ref]]
        check(re.findall(r"\]\((https://[^)]+)\)", text) == expected, f"Markdown citations {domain}")
    external = {url for group in links.values() for url in group}
    check(len(external) == stats["distinctSpans"], "distinct source locations")
    external.update(f"https://github.com/{p['repo']}/tree/{p['sha']}" for p in view["projects"].values())
    for url in re.findall(r"\]\((https?://[^)]+)\)", read("comparison/README.md")):
        check(url in external, f"unlisted report citation {url}")
    print(f"Comparison: {len(items)} reviews, {len(facts)} evidence records, {len(focus)} topics reconciled")


def published_table(page, key, name):
    table = page["tables"][key]
    exported = list(records(name, table["head"]))
    check(exported == [list(map(str, row)) for row in table["rows"]], f"HTML/CSV rows: {name}")
    return exported


def update_history(folder, prior, current, commits, changes, items):
    def linked(ids):
        refs = ids.split(",")
        return len(refs) == len(set(refs)) and set(refs) <= items.keys()

    history = git("rev-list", "--reverse", "--parents", f"{prior}..{current}").decode().splitlines()
    notes = [line.split("|") for line in read(f"{folder}/commits.psv").splitlines()]
    check(len(history) == len(commits) > 0, "main update commit count")
    unique(commits)
    before = previous = tree(prior)
    parent = prior
    touched = defaultdict(list)
    for entry, note, row in zip(history, notes, commits, strict=True):
        revision, *parents = entry.split()
        check(parents == [parent] and row[0] == revision[:8], f"main commit order: {revision}")
        check(len(note) == 6 and row == [*note, revision] and all(row) and linked(row[4]), revision)
        after = tree(revision)
        for path in previous.keys() | after.keys():
            if previous.get(path) != after.get(path):
                touched[path].append(row[0])
        previous, parent = after, revision
    check(parent == current and before.keys() <= previous.keys(), "main update tip or deletion")
    paths = sorted(p for p in previous if before.get(p) != previous[p])
    check(paths and [row[0] for row in changes] == paths, "main update file coverage")
    groups = {"backend": "后端及契约", "frontend": "前端及构建", "tests": "测试及探针", "docs": "文档及配图"}
    file_notes = (
        [label, *line.split("|")]
        for sheet, label in groups.items()
        for line in read(f"{folder}/{sheet}.psv").splitlines()
    )
    notes = unique(file_notes, 1)
    check(notes.keys() == set(paths), "file review coverage")
    for path, change, group, ids, summary, limit, commits_here, old, new in changes:
        check(notes[path] == [group, path, ids, summary, limit] and linked(ids) and summary and limit, path)
        check(change == ("修改" if path in before else "新增"), f"file status: {path}")
        check(commits_here.split(",") == touched[path], f"commit links: {path}")
        check((old, new) == (before.get(path, ""), previous[path]), f"file objects: {path}")
    return before


def update_features(folder, snapshot, prior, items, content, delta):
    def previous_sheets(prefix):
        return unique(
            line.split("|")
            for name, data in snapshot.items()
            if name.startswith(f"docs/feature-inventory/{prefix}/")
            for line in data.decode().splitlines()
        )

    old = previous_sheets("domains")
    earlier = previous_sheets("comparison/reviews")
    reviews = unique(comparison_rows("reviews/F*.psv"))
    check(old.keys() == earlier.keys() <= items.keys() == reviews.keys(), "previous feature coverage")
    affected = sorted(k for k in items if old.get(k) != items[k] or earlier.get(k) != reviews[k])
    check([row[0] for row in delta] == affected, "missing or extra feature/review changes")
    reasons = unique(line.split("|") for line in read(f"{folder}/numbering.psv").splitlines())
    fields = next(csv.reader(io.StringIO(read("features.csv"))))[2:15]

    def references(row):
        for col in LOCATIONS:
            for path, line in source_positions(col, row[col]):
                yield col, path, line

    # Resolve both sides from their respective Git blobs, including unchanged
    # references in a modified row. Compare the text at the old and new line.
    paths = {p for k in affected if k in old for _, p, _ in references(old[k])}
    historic = blobs({p: prior[p] for p in paths})

    def signatures(data):
        texts = {}

        def text(row):
            for col, path, line in references(row):
                if path not in texts:
                    texts[path] = data[path].decode().splitlines()
                check(1 <= line <= len(texts[path]), f"{row[0]}: {path}:{line}")
                yield col, path, texts[path][line - 1]

        return text

    original, updated = signatures(historic), signatures(content)
    for row in delta:
        key = row[0]
        new = items[key]
        prior_row = old.get(key, [""] * 14)
        revised = earlier.get(key) != reviews[key]
        changed = [i for i in range(1, 14) if prior_row[i] != new[i]]
        names = [fields[i - 1] for i in changed] + (["方案评审"] if revised else [])
        if key not in old:
            category, names = "新增", ["新增功能与评审"]
        elif 9 in changed:
            category = "Rust 判定变化"
        elif set(changed) & {1, 2, 3, 6, 7, 8, 13}:
            category = "行为或验收修订"
        elif 11 in changed or revised:
            category = "实现或评审修订"
        else:
            same = list(original(prior_row)) == list(updated(new))
            category = "仅行号变化" if same else "依据变化"
        reason = ""
        if key in old and (1 in changed or (2 in changed and 13 in changed)):
            _, digest, reason = reasons.pop(key)
            pair = "".join("|".join(r) + "\n" for r in (prior_row, new))
            check(reason.strip() and hashlib.sha256(pair.encode()).hexdigest() == digest, f"ID review {key}")
        check(row[1:6] == [category, new[1], prior_row[9], new[9], "、".join(names)], f"delta {key}")
        prior_flow = prior_row[2] if 2 in changed else ""
        prior_test = prior_row[13] if 13 in changed else ""
        check(row[6:] == [prior_flow, new[2], prior_test, new[13], new[11], reason], f"delta detail {key}")
    check(not reasons, "unused continuity review")


def audit_updates(base, page, items, content):
    folder = f"updates/{base['main'][:8]}"
    support = published_table(page, "support", "support-files.csv")
    commits = published_table(page, "commits", f"{folder}-commits.csv")
    changes = published_table(page, "changes", f"{folder}-files.csv")
    delta = published_table(page, "delta", f"{folder}-features.csv")
    merge, *parents = git("rev-list", "-1", "--parents", base["rust"]).decode().split()
    check(merge == base["rust"] and len(parents) == 2 and parents[1] == base["main"], "merge parents")
    pattern = r"docs/feature-inventory/(?:baseline\.json|(?:domains|comparison/reviews)/F\d\d\.psv)"
    snapshot = blobs({p: oid for p, oid in tree(parents[0]).items() if re.fullmatch(pattern, p)})
    old = json.loads(snapshot["docs/feature-inventory/baseline.json"])
    before = update_history(folder, old["main"], base["main"], commits, changes, items)
    update_features(folder, snapshot, tree(old["rust"]) | before, items, content, delta)
    stats = page["stats"]["upgrade"]
    check(
        [stats["previousInventory"], stats["previousMain"], stats["previousRust"]]
        == [parents[0], old["main"], old["rust"]],
        "update baseline statistics",
    )
    check(
        stats["support"] == len(support)
        and stats["commits"] == len(commits)
        and stats["unchanged"] == len(items) - len(delta)
        and stats["reviews"] == sum(bool(r[11]) for r in delta),
        "update totals",
    )
    for label, values in [
        ("files", [r[1] for r in changes]),
        ("groups", [r[2] for r in changes]),
        ("categories", [r[1] for r in delta]),
        ("newStatus", [r[4] for r in delta if r[1] == "新增"]),
    ]:
        check(Counter(stats[label]) == Counter(values), f"update totals for {label}")
    print(f"Update: {len(commits)} commits, {len(changes)} files, {len(delta)} changed or added features")


def audit_outputs(page, stats):
    check(page["stats"] == stats, "HTML statistics")
    runs = unique(s.split("|") for s in read("runs.psv").splitlines())
    check(list(runs.values()) == page["tables"]["runs"]["rows"], "offline verification batches")
    links = page["mainChecks"]
    results = json.loads(read("results.json"))
    features = {row[0] for row in page["rows"]}
    check(set(links) <= features and links.get("F24-161") == ["STAMP"], "public build comparison")
    for feature, codes in links.items():
        check(len(set(codes)) == len(codes) and all(runs[c][3] == "通过" for c in codes), feature)
    for section, batch in [("limits", "LIMIT"), ("timeout", "TIMEOUT")]:
        ids = {item["id"] for item in results["supplementary"][section]}
        check(ids == {feature for feature, codes in links.items() if batch in codes}, section)
    check(
        set(page["orderObservations"]) == {"F21-030", "F21-031"}
        and all("HTTP 405" in msg for msg in page["orderObservations"].values())
        and "HTTP 422" in page["observations"]["F21-001"],
        "missing browser compatibility evidence",
    )
    tables = page["tables"]
    for key, name in [
        ("ws", "websocket"),
        ("native", "protocol"),
        ("db", "migrations"),
        ("files", "files"),
        ("tests", "tests"),
        ("http", "interfaces"),
    ]:
        rows = [*tables[key]["rows"]]
        if key == "http":
            rows += tables["public"]["rows"]
        equal(
            Counter(map(tuple, records(name + ".csv"))), Counter(tuple(map(str, row)) for row in rows), name
        )
    for key, name in [("runs", "runs"), ("pending", "pending"), ("checks", "findings")]:
        check([x.split("|") for x in read(name + ".psv").splitlines()] == tables[key]["rows"], key)
    anchors = {}
    for doc in DOC.rglob("*.md"):
        for url in re.findall(r"\[[^]\n]*\]\(([^)\s]+)\)", read(doc)):
            if "://" in url:
                continue
            path, _, fragment = unquote(url).partition("#")
            target = (doc.parent / path).resolve() if path else doc
            check(target.exists(), f"link {doc.name} {url}")
            if fragment and target.suffix == ".md":
                if target not in anchors:
                    anchors[target] = set(re.findall(r'<a id="([^"]+)">|^#+ ([^\n]+)$', read(target), re.M))
                check(("", fragment) in anchors[target] or (fragment, "") in anchors[target], f"anchor {url}")
            if fragment and target.suffix == ".psv":
                check(1 <= int(fragment.removeprefix("L")) <= len(read(target).splitlines()), url)
    print("Tables, Markdown links and local HTML agree")


def main():
    base = json.loads(read("baseline.json"))
    stats = json.loads(read("stats.json"))
    page = json.loads(
        re.search('<script type="application/json" id="inventory">(.*?)</script>', read("index.html"), re.S)[
            1
        ]
    )
    files, content = sources(base)
    items = features(stats, page, content)
    expected, routes = landmarks_in(content)
    contracts(base, items, content, routes, stats)
    cases = audit_units(stats, files, content, items, expected)
    audit_evidence(cases, items, page)
    audit_comparisons(items, page)
    audit_updates(base, page, items, content)
    audit_outputs(page, stats)


if __name__ == "__main__":
    main()
