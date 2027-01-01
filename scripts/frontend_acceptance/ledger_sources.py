"""Trace historical frontend evidence to the product, test and recorded run separately."""

import ast
from functools import cache
import json
import re
import subprocess

from fe11_baseline import BASE
from hits import original
from matrix import HISTORY, ROOT, require

# FE0 kept the product and the added delta/condition probes in separate trees.
BASELINE_TESTS = "b988da11ce37d862d91f4fcd3e22ae5d6ce6d620"


@cache
def git_tree(commit):
    require(bool(re.fullmatch("[0-9a-f]{40}", commit)), "Expected a full commit ID")
    return set(
        subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", commit], cwd=ROOT, text=True
        ).splitlines()
    )


def recorded(path, records):
    """Bind even computed labels to the exact archived invocation, service and engine.

    This is an integrity check of archived results. It cannot establish that
    the original assertion was sufficient or that the product still passes.
    """
    name = path.relative_to(ROOT).as_posix()
    require(name in git_tree(BASE), f"Unknown historical archive {name}")
    frozen = original(BASE, name)
    require(len(records) == len(frozen), f"Run count changed in {name}")
    for n, row in enumerate(records, 1):
        require(row == json.loads(frozen[n - 1]), f"Changed run {name}:{n} {row.get('id', '')}")


def source(commit, path):
    require(path in git_tree(commit), f"No such source at {commit} {path}")
    return original(commit, path)


def span(commit, ref):
    path, numbers = ref.rsplit(":", 1)
    lines = source(commit, path)
    require(re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)?", numbers), f"Invalid source range {ref}")
    start, _, end = numbers.partition("-")
    require(int(start) <= int(end or start) <= len(lines), f"Invalid source range {commit} {ref}")
    return lines[int(start) - 1 : int(end or start)]


def locations(key, update):
    """Resolve the recorded paths first. Only one exact transcription error is known."""
    commit = update["commit"]
    resolved = []
    for ref in update["locations"]:
        if (
            key == "W24-205"
            and update["evidence"]["stage"] == "FE10.3"
            and commit == "e61c842612df76c2132442712219abb9b4f59f35"
            and ref == "frontend/src/workspace/TerminalPane.vue"
        ):
            ref = "frontend/src/features/terminal/TerminalPane.vue:614"
            require(
                span(commit, ref) == [".ssh-terminal button:focus-visible {"], "Invalid W24-205 correction"
            )
        elif ":" in ref:
            span(commit, ref)
        else:
            require(ref in git_tree(commit), f"Missing {key} implementation {commit} {ref}")
        resolved.append(ref)
    return resolved


def check_call(key, path, lines, n):
    """Read a literal ID only at this call site, including a split first argument."""
    ref = f"{path}:{n}"
    require(type(n) is int and 0 < n <= len(lines), f"Bad assertion line {key} {ref}")
    line = lines[n - 1].strip()
    if path == "scripts/frontend_acceptance/pair_probe.mjs" and line.startswith("assert."):
        return  # This recorder uses actions. Match its invocation against the archived result.
    call = re.match(r"^(?:(?:} )?else |if \(.+\) )?(?:(?:self|env)\.)?(?:check|record)\(", line)
    require(call, f"Missing check {key} {ref}")
    arg = line[call.end() :].strip()
    if not arg and n < len(lines):
        arg = lines[n].strip()
    literal = re.match(r"""(['"])([^'"]+)\1\s*,""", arg)
    if literal:
        expected = literal[2]
        # The enrollment fixture constructs its ID from gesture + literal suffix.
        if path in (
            "scripts/frontend_acceptance/enrollment_pair.mjs",
            "scripts/frontend_acceptance/enrollment_pair.py",
        ):
            require(key.endswith("." + expected.lstrip(".")), f"Wrong check suffix {key} {ref}")
        else:
            require(key == expected, f"Wrong check ID {key} {ref} names {expected}")


# These three raw lines are actions. The private runner replaced them with
# assertions before recording hits. Inspect that revision's rewrite directly.
REWRITES = {
    ("replacement:V1558", HISTORY + "paths/settings.test.mjs", 163): (
        "revisions.py",
        "assert.ok(await save.isEnabled())",
    ),
    ("replacement:V1622", HISTORY + "planning-mode.test.mjs", 223): (
        "fixtures.py",
        "assert.equal(await action.getAttribute('title'), '发消息整理阶段清单')",
    ),
    ("replacement:V1628", HISTORY + "planning-mode.test.mjs", 244): (
        "fixtures.py",
        "assert.equal(await action.getAttribute('title'), '追加消息核对进度')",
    ),
}


def check_hits(commit, key, kind, path, numbers, baseline):
    revision = BASELINE_TESTS if baseline and kind in {"delta", "result"} else commit
    lines = source(revision, path)
    for n in numbers:
        require(type(n) is int and 0 < n <= len(lines), f"Bad assertion line {key} {path}:{n}")
        if kind in {"case", "result"}:
            check_call(key, path, lines, n)
            continue
        line = lines[n - 1].strip()
        if (kind, path, n) in REWRITES:
            script, expected = REWRITES[kind, path, n]
            rules = source(BASELINE_TESTS if baseline else commit, f"scripts/frontend_acceptance/{script}")
            require(
                any(
                    isinstance(node, ast.Tuple)
                    and len(node.elts) == 2
                    and all(isinstance(el, ast.Constant) for el in node.elts)
                    and ast.literal_eval(node) == (line, expected)
                    for node in ast.walk(ast.parse("\n".join(rules)))
                ),
                f"Missing replacement assertion {key} {kind}",
            )
        else:
            require(
                not line.startswith(("//", "/*")) and re.search(r"\bassert[.(]", line),
                f"Missing assertion {key} {path}:{n}",
            )


@cache
def test_methods(commit, path):
    # unittest records the first decorator line for decorated methods.
    module = ast.parse("\n".join(source(commit, path)))
    return {
        f"{cls.name}.{method.name}": min([method.lineno, *(d.lineno for d in method.decorator_list)])
        for cls in module.body
        if isinstance(cls, ast.ClassDef)
        for method in cls.body
        if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def verify_phase(path, records):
    """FE0 to FE9. FE1 Rust has two snapshots, each with its own test commit."""
    baseline = path.name == "frontend-baseline.jsonl"
    require(records and records[0]["record"] == "snapshot", f"Missing snapshot {path.name}")
    for row in records:
        if row["record"] == "snapshot":
            product = row["commit"]
            tests = row.get("verificationCommit", row.get("testCommit", product))
        elif row["record"] == "pair":
            for check in row["checks"] + row.get("serviceChecks", []):
                file, n = check["check"].rsplit(":", 1)
                check_call(check["id"], file, source(tests, file), int(n))
        elif row["record"] == "case":
            file, n = row["source"].rsplit(":", 1)
            name = ".".join(row["case"].rsplit(".", 2)[-2:])
            require(test_methods(tests, file).get(name) == int(n), f"Wrong service case {row['id']}")
        elif row["record"] == "interaction":
            key = row["id"]
            for ref in [*row.get("sourceLines", []), *row.get("anchors", [])]:
                span(product, ref)
            for ref in row.get("review", []):
                file, n = ref.rsplit(":", 1)
                span(tests, ref)
                header = " ".join(source(tests, file)[int(n) - 1 : int(n) + 1])
                require(key in re.findall(r"\bW\d{2}-\d{3}\b", header), f"Wrong review {key} {ref}")
            for ref in row.get("python", []):
                if ref == "scripts/frontend_acceptance/layout_events.py:LayoutEvents.test_stage_only":
                    file, name = ref.split(":")
                    require(name in test_methods(tests, file), f"Wrong test {ref}")
                else:
                    span(tests, ref)
            for kind, groups in {**row["checks"], "additional": row.get("additional", {})}.items():
                for files in groups.values():
                    for file, lines in files.items():
                        check_hits(tests, key, kind, file, lines, baseline)
    recorded(path, records)
