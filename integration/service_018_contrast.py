"""018 INT-036 and INT-042 on separately verified A/B/C/D single-file programs."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from batch import require
import batch_integrity as integrity
from candidate_controls import bound
from evidence import checked_group, context
import models_lab
from scripts.build.common import digest
from service_018 import reviewed
from timing_review import change

MODELS = "a2f237264cbe82ff3aa92a40c5b6333e18d8bdb7932b7e58711d9988f9d9bc5d"
BATCH = "e756d4a9db1128e6a2335fb7cc59f561ce0d1488a768eb1586c349a973f92e9b"
VARIANTS = (*models_lab.VARIANTS, "spaces")


def model_probe(path):
    """Extend only the isolated test client. Count bad identifiers separately from rendering hints."""
    require(digest(path) == integrity.HELPERS["models_probe.py"], "Review original model client")
    text = path.read_text()
    text = change(text, '("normal", "empty", "cycle")', repr(VARIANTS))
    text = change(
        text,
        'result["data"].append(dict(model=""))',
        """result["data"].append(dict(model=""))
            if self.variant == "spaces":
                result["data"].append(dict(model=" \\t"))""",
    )
    text = change(text, "if n] ==", "if n.strip()] ==")
    text = change(
        text,
        'row.update(items=len(names), empty=names.count(""))',
        """row.update(
                items=len(names), empty=names.count(""),
                spaces=sum(bool(n) and not n.strip() for n in names),
                displayIds=sum(bool(r["model"].strip()) and r.get("displayName") == r["model"]
                               for r in body["items"]),
            )""",
    )
    compile(text, "models_probe.py", "exec")
    path.write_text(text)


def catalog_ok(record, group, variant):
    require(variant in VARIANTS and group in tuple("ABCD"), "Unknown catalog case")
    require(
        record.keys() == {"variant", "group", "models"}
        and record["variant"] == variant
        and record["group"] == group
        and record["models"].keys() == {"H065", "H097"},
        "Incomplete catalog observations",
    )
    valid = True
    for row in record["models"].values():
        require(all(type(n) is int for n in row.values()), "Invalid counter")
        if variant == "cycle":
            require(row == dict(status=409, native=2), "Cursor loop not rejected")
            continue
        require(
            row.keys() == {"status", "native", "items", "spaces", "empty", "displayIds"}
            and row["status"] == 200
            and row["native"] == 2
            and 0 <= row["spaces"] <= int(variant == "spaces")
            and 0 <= row["empty"] <= int(variant == "empty")
            and 0 <= row["displayIds"] <= 2
            and row["items"] == 2 + row["empty"] + row["spaces"],
            "Wrong catalog observations",
        )
        valid &= row["items"] == 2
    return valid


def archive_ok(report):
    """Keep the historical comparator in the raw observations. Apply the adopted rule separately."""
    complete = not report["exit"] and report["checkedBackup"]
    rows = report["cases"]
    if complete:
        require(tuple(item["case"] for item in rows) == integrity.CASES, "Missing stopped copy")
    for row in rows:
        good = row["case"] in ("normal", "restored")
        row["matches017Decision"] = (
            row["h068"] == 200
            and row["tablesUnchanged"]
            and not row["nativeArchive"]
            and not row["nativeResponses"]
            and (
                row["h054"] == 200 and row["exactView"]
                if good
                else row["h054"] == 404 and not row["hasItems"]
            )
        )
    return complete and all(r["matches017Decision"] for r in rows)


def run(args):
    require(
        sys.platform == "linux" and os.geteuid() and __debug__ and sys.prefix != sys.base_prefix,
        "Private Linux lab venv required",
    )
    os.umask(0o077)
    require(args.groups and len(set(args.groups)) == len(args.groups), "Unique groups required")
    matrix = args.matrix.absolute()
    output = args.output.absolute()
    require(
        output.resolve() == output and not any(output.is_relative_to(p) for p in (matrix, sys.prefix)),
        "Use new private scratch",
    )
    pins, _ = reviewed(("models",))
    inputs = context(matrix, pins)
    output.mkdir(mode=0o700)
    src = output / "source"
    integrity.prepare(pins, src)
    require(
        digest(src / "scripts/test_rust_models.py") == MODELS and digest(src / integrity.PROBE) == BATCH,
        "Changed providers",
    )
    model_probe(src / "models_probe.py")
    observe = bound(models_lab.sandbox, validate=catalog_ok)
    failed = False
    with (output / "contrast.jsonl").open("x") as stream:
        for group in args.groups:
            target, proof = checked_group(matrix, inputs, group)
            program = target / "backend/codex-rc"
            info = dict(
                batch=inputs[0]["batch"],
                pins=pins,
                group=group,
                run=proof["run"],
                binary=proof["binarySha256"],
                web=proof["frontendSha256"],
                tool=digest(Path(__file__)),
                models=digest(src / "models_probe.py"),
                archive=BATCH,
            )
            for case in (*VARIANTS, "archive"):
                if case == "archive":
                    result = integrity.sandbox(src, output, group, program)
                    passed = archive_ok(result)
                else:
                    try:
                        result = observe(src, output, program, group, case)
                        passed = result["passed"]
                    except (ValueError, subprocess.TimeoutExpired) as exc:
                        result = {"incomplete": type(exc).__name__}
                        for suffix in ("err", "out"):
                            path = output / f"{group}-{case}.{suffix}"
                            if path.exists():
                                result[suffix] = digest(path)
                        passed = False
                require(digest(program) == proof["binarySha256"], "Program changed")
                print(
                    json.dumps(dict(info, case=case, passed=passed, result=result), separators=(",", ":")),
                    file=stream,
                    flush=True,
                )
                print(group, case, passed, flush=True)
                failed |= not passed
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", nargs="+", choices=tuple("ABCD"), default=list("ABCD"))
    raise SystemExit(run(parser.parse_args()))
