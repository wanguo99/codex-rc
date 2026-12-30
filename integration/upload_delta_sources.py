"""Recheck the fixed 007/009/010 definitions and both ends of the upload API, using Git objects only."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from batch import BE, FE, INT, ROOT, git, read_pins, require
from coverage_index import build
from feature_delta_sources import (
    CANDIDATES,
    LEDGER,
    MAP,
    RESULTS,
    SOURCE,
    UI,
    Change,
    anchor_rows,
    content,
    identity,
    spans,
)
from history_delta import FOLLOWUP, MAIN
from ledger_delta import FILES, compare, rows
from scripts.build.common import digest

BASIS = "8ec1d1c8f1942dbeb08b129007a86b12f44f91e9"
HEAD = "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f"
FIX = "11dbc81f84840c92e2fcf76cbd6ade6a6efd5ced"
RUST = "cae2643a52434faa51f41bb3566dc2fc7e86dab3"
ISSUES = "docs/progress/frontend-fe13-issues.jsonl"
NOTES = "docs/progress/frontend-fe13-acceptance.md"
HISTORIC = "docs/comparison/009/history-followup.json"
PROGRESS = {LEDGER, RESULTS, ISSUES, NOTES, "docs/progress/frontend.md"}
UPLOAD = {
    UI + path
    for path in (
        "adapters/v2/commands.ts",
        "adapters/v2/workspace.ts",
        "application/commands/commandStore.ts",
        "features/composer/projectFileUpload.ts",
        "features/composer/useAttachments.ts",
        "ports/projectFiles.ts",
        "workspace/SessionWorkspace.vue",
    )
}
NEW_TEST = "rust-frontend/tests/fe13/upload-catalog-race.test.mjs"
TESTS = {NEW_TEST, "rust-frontend/tests/commercial-ui/commands.test.mjs"}
STABLE = ("frontend", "backend", "docs/product-inventory", "docs/api-v2.json", "docs/events-v2.json")
TERMINAL = (
    "rust-frontend/src/features/terminal",
    "rust-frontend/src/adapters/terminal",
    "rust-frontend/vite.config.ts",
)


def pinned():
    pins = {n: json.loads(content(BASIS, f"integration/batches/{n}.json")) for n in ("007", "008", "009")}
    after = pins["010"] = read_pins(ROOT / "integration/batches/010.json")
    require(after == {"main": MAIN, FE: HEAD, BE: RUST, INT: BASIS}, "Review fixed 010 inputs")
    before = pins["009"][FE]
    for src in pins.values():
        require(src[BE] == RUST and src["main"] == MAIN, "Backend or main changed")
        for path in STABLE:
            require(identity(src[FE], path) == identity(MAIN, path), "Main projection changed")
        for path in (CANDIDATES, SOURCE, "rust-frontend/package-lock.json", "rust-frontend/package.json"):
            require(identity(src[FE], path) == identity(HEAD, path), "Mapping base or dependencies changed")
        if src != after:
            for path in (LEDGER, RESULTS, ISSUES):
                require(identity(src[FE], path) == identity(before, path), "Earlier ledger differs")
    for path in TERMINAL:
        require(identity(before, path) == identity(HEAD, path), "Review new terminal changes")
    for prior, current in ((before, FOLLOWUP), (FOLLOWUP, FIX), (FIX, HEAD)):
        require(git(ROOT, "rev-parse", current + "^").decode().strip() == prior, "Unexpected revision chain")
    require(identity(FIX, "rust-frontend") == identity(HEAD, "rust-frontend"), "Different product tree")
    return pins


def compare_ledger(pins):
    """Rebuild 007 even though its full W table is not published. Match the approved digests."""
    reference = json.loads(content(BASIS, "docs/comparison/007/ledger/counts.json"))
    with TemporaryDirectory() as tmp:
        old, new = Path(tmp) / "007", Path(tmp) / "010"
        left, right = build(pins["007"], old), build(pins["010"], new)
        require(all(reference[k] == v for k, v in left.items()), "Changed 007 ledger summary")
        require(all(digest(old / p) == reference["tables"][p] for p in FILES), "Changed 007 tables")
        require(all(left[k] == right[k] for k in left if k not in {"pins", "frontend"}), "Definition drift")
        require(
            all(digest(new / p) == digest(old / p) for p in FILES if p != "interactions.tsv"),
            "Review F or protocol revisions",
        )
        changes = list(compare(rows(old / "interactions.tsv"), rows(new / "interactions.tsv")))
        stats = dict(
            before=left["frontend"],
            after=right["frontend"],
            active=right["active"],
            retired=right["replaced"],
            features=right["features"],
            http=right["http"],
            operations=len(rows(new / "operations.tsv")) - 1,
            messages=len(rows(new / "websocket.tsv")) - 1,
            originalSha256=reference["tables"],
            afterSha256={p: digest(new / p) for p in FILES},
        )
    return changes, stats


def files(before, ids):
    history = json.loads(content(BASIS, HISTORIC))
    earlier = set(history["changedFiles"])
    require(
        history["commits"]["009"] == before and history["commits"]["followup"] == FOLLOWUP,
        "Wrong historical tool review",
    )
    groups = {
        "前端验收工具及单测": earlier,
        "上传源码": UPLOAD,
        "上传测试": TESTS,
        "定位替换": {MAP},
        "进度及上游观察": PROGRESS,
    }
    rows_out, delta = [], {}
    for commit, expected in ((FOLLOWUP, earlier), (FIX, UPLOAD | TESTS | {MAP}), (HEAD, PROGRESS)):
        lines = (
            git(ROOT, "diff", "--no-ext-diff", "--no-renames", "--numstat", commit + "^", commit)
            .decode()
            .splitlines()
        )
        require({line.split("\t")[2] for line in lines} == expected, "Unexpected frontend scope")
        for line in lines:
            added, removed, path = line.split("\t")
            (kind,) = [k for k, items in groups.items() if path in items]
            blob = identity(HEAD, path)
            require(identity(commit, path) == blob, "A reviewed file changed twice")
            rows_out.append([path, kind, commit, added, removed, blob])
            if path in UPLOAD:
                patch = git(
                    ROOT,
                    "diff",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--diff-algorithm=myers",
                    "--no-indent-heuristic",
                    "-U0",
                    before,
                    HEAD,
                    "--",
                    path,
                )
                a, b = zip(*spans(patch.decode()), strict=True)
                delta[path] = Change(path, identity(before, path), blob, list(a), list(b))
    refs = anchor_rows(before, HEAD, delta, ids)
    matches = [r for r in refs if r[1] == "变更行"]
    require(
        {r[0] for r in matches} == {"W16-178", "W16-192"}
        and len(matches) == 2
        and all(r[-1] == "新增" for r in matches)
        and all(r in matches or r[1] == "同文件" and not r[-1] for r in refs),
        "Review upload mappings",
    )
    anchors = dict(
        hits=matches,
        allReferences=len(refs),
        distinctW=len({r[0] for r in refs if r[0].startswith("W")}),
        distinctF=len({r[0] for r in refs if r[0].startswith("F")}),
    )
    return rows_out, anchors, history


def contracts(book):
    api = json.loads(content(MAIN, "docs/api-v2.json"))
    expected = [
        ("target_id", "path"),
        ("thread_id", "path"),
        ("connectionEpoch", "query"),
        ("X-RC-File-Name", "header"),
        ("Content-Length", "header"),
        ("X-RC-Device", "header"),
        ("Origin", "header"),
    ]
    operations = {}
    for op in ("H086", "H101"):
        (endpoint,) = book.web[op]["transport"]
        verb, path = endpoint.split()
        spec = api["paths"][path][verb.lower()]
        params = [(p["name"], p["in"]) for p in spec["parameters"]]
        require(all(p["required"] for p in spec["parameters"]), "Optional input needs review")
        if op == "H101":
            require(
                verb == "POST"
                and path.endswith("/project-files")
                and params == expected
                and spec["requestBody"]
                == dict(
                    required=True,
                    content={"application/octet-stream": {"schema": dict(type="string", format="binary")}},
                ),
                "Changed upload contract",
            )
        else:
            require(
                verb == "GET" and path.endswith("/control") and params == expected[:2] + [expected[5]],
                "Changed control read contract",
            )
        operations[op] = dict(endpoint=endpoint, required=params)
    return operations


def earlier_rows(label, pin, name="interactions.tsv"):
    folder = f"docs/comparison/{label}/"
    data = content(BASIS, folder + name)
    report = json.loads(content(BASIS, folder + "summary.json"))
    require(
        report["after"] == pin
        and report["runtime"] is False
        and sha256(data.encode()).hexdigest() == report["tables"][name]["sha256"],
        "Different historical reference",
    )
    return list(csv.DictReader(data.splitlines(), delimiter="\t"))
