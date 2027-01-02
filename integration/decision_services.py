"""Replay the two 019 decisions on attested single-file programs, retaining every attempt."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic
from uuid import uuid4

from batch import BE, ROOT, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
from scripts.build.common import digest
import target_019_service as original
import target_019_service_packages as packaged
from timing_review import change

PINS = {
    "019": (original.PIN_SHA, "ff23fea8d6d2488abcb3e72a2455af0f", "ABCD"),
    "021": (
        "36fcd157fefad5bbe4c01a0d948606fa5bf453886d2d03e98241abfd5e96dc67",
        "3f271fe1055a4476a0ba22fd4f73f9f6",
        "BD",
    ),
}
CASES = {"H091": "INT-069", "H101": "INT-070"}


def fixed(batch):
    path = ROOT / f"integration/batches/{batch}.json"
    require(digest(path) == PINS[batch][0], "Changed candidate")
    pins = read_pins(path)
    base, _ = original.reviewed(original.IDENTITY)
    require(all(pins[k] == base[k] for k in ("main", BE)), "Recheck server fixtures")
    return pins


def prepare(folder, group, pins):
    # Only the Python adapter uses reconcile_state. The Rust fixture receives
    # the real binary mounted by the same sandbox under the actual group.
    scripts = folder / "scripts"
    items = packaged.prepare(folder, group if group in "AB" else "A", pins)
    held = folder / original.held.SCRIPT
    source = change(
        held.read_text(),
        "    h.unreadable = True",
        """    from uuid import uuid4
    missing = str(uuid4())
    check(missing not in h.saved and missing not in h.loaded, "fixture collision")
    absent = await t.client.get(t.base + "/threads/" + missing + "/interactions")
    check(old["key"] not in absent.text and "private-question" not in absent.text, "missing content")
    print("RC absent", absent.status_code, absent.json().get("code"), flush=True)
    h.unreadable = True""",
    )
    source = change(
        source,
        '    check(len(h.responses) == count, "delivery despite quarantine")',
        """    check(len(h.responses) == count, "delivery despite quarantine")
    print("RC uncertain", unavailable.status_code, unavailable.json().get("code"),
          rejected.status_code, int(not rejected.is_error and rejected.json().get("state")=="rejected"),
          len(h.responses)-count,flush=True)""",
    )
    held.write_text(
        change(
            source,
            '    check((await eventually(t.pending))["key"] == old["key"], "lost verified card")',
            """    check((await eventually(t.pending))["key"] == old["key"], "lost verified card")
    print("RC restored",flush=True)""",
        )
    )
    project = scripts / "test_rust_project_boundary.py"
    source = change(
        project.read_text(),
        "    async def interrupted(short):",
        """    print("RC disk",response.status_code,response.json().get("code"),int(set(directory.iterdir())==before),flush=True)
    async def interrupted(short):""",
    )
    source = change(
        source,
        '        print("INT H101", int(rust), int(short), response.status_code,',
        """        print("RC upload",int(rust),int(short),response.status_code,response.json().get("code"),
              int(offsets==[0]),int(set(directory.iterdir())==before),flush=True)
        print("INT H101", int(rust), int(short), response.status_code,""",
    )
    project.write_text(
        change(
            source,
            "    for thread, cwd in host.restricted.items():",
            """    print("RC no-turn",flush=True)
    for thread, cwd in host.restricted.items():""",
        )
    )
    for case in CASES:
        path = folder / (case + ".py")
        if group in "CD":
            path.write_text(
                change(
                    path.read_text(),
                    'sys.argv[1:] not in (["A"], ["B"])',
                    'sys.argv[1:] not in (["C"], ["D"])',
                ).replace(
                    "    run(Path(__file__).stem)",
                    """    module=held if Path(__file__).stem=="H091" else project
    with TemporaryDirectory() as name, private_environment(Path(name)):
        asyncio.run(module.run(Path(name),Path("/rc") / sys.argv[1],None))
    print("INT rust",flush=True)
    finish()""",
                )
            )
        items[path.name] = digest(path)
    return items | {p.name: digest(p) for p in (held, project)}


def observations(raw, group, case):
    text = raw.decode()
    rust = group in "CD"
    require(
        re.findall(r"^INT (packaged|rust)$", text, re.M) == ["rust" if rust else "packaged"], "Wrong service"
    )
    require(
        re.findall(
            r"^PASS: (\d+) v2 HTTP operations validated against the reference route models$", text, re.M
        )
        == ["10"],
        "Incomplete route checks",
    )
    lines = [s for s in text.splitlines() if s.startswith("RC ")]
    if case == "H091":
        require(len(lines) == 3 and lines[-1] == "RC restored", "Missing verification")
        missing = re.fullmatch(r"RC absent (\d{3}) ([A-Z_0-9]+)", lines[0])
        uncertain = re.fullmatch(r"RC uncertain (\d{3}) ([A-Z_0-9]+) (\d{3}) ([01]) (\d+)", lines[1])
        require(missing and uncertain, "Incomplete interaction")
        return dict(
            missing=int(missing[1]),
            missingCode=missing[2],
            temporary=int(uncertain[1]),
            temporaryCode=uncertain[2],
            reply=int(uncertain[3]),
            rejected=bool(int(uncertain[4])),
            native=int(uncertain[5]),
            restored=True,
        )
    require(case == "H101" and len(lines) == 3 + rust and lines[-1] == "RC no-turn", "Incomplete upload")
    disk = re.fullmatch(r"RC disk (\d{3}) (HTTP_\d{3}) ([01])", lines[0])
    require(disk, "Missing I/O control")
    out = dict(disk=int(disk[1]), diskCode=disk[2], diskClean=bool(int(disk[3])), noTurn=True)
    for label, line in zip((["short", "revoked"] if rust else ["revoked"]), lines[1:-1], strict=True):
        match = re.fullmatch(r"RC upload (\d) (\d) (\d{3}) (HTTP_\d{3}) ([01]) ([01])", line)
        require(match and int(match[1]) == rust and int(match[2]) == (label == "short"), "Wrong upload cause")
        out[label] = dict(
            status=int(match[3]),
            code=match[4],
            offsetZeroOnly=bool(int(match[5])),
            unchanged=bool(int(match[6])),
        )
    return out


def conforms(case, group, record):
    if case == "H091":
        return (
            record["temporary"] == 503
            and record["missing"] == 404
            and record["reply"] == 200
            and record["rejected"] is True
            and record["native"] == 0
            and record["restored"] is True
        )
    require(case == "H101", "Unknown case")

    def expected(status):
        return dict(status=status, code=f"HTTP_{status}", offsetZeroOnly=True, unchanged=True)

    return record == dict(
        disk=503,
        diskCode="HTTP_503",
        diskClean=True,
        noTurn=True,
        revoked=expected(403),
        **({"short": expected(503)} if group in "CD" else {}),
    )


def run(batch, matrix, output):
    require(os.geteuid() and __debug__ and sys.prefix != sys.base_prefix, "Private venv required")
    os.umask(0o077)
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix),
        "Private workspace required",
    )
    pins = fixed(batch)
    source = context(matrix, pins)
    _, uid, groups = PINS[batch]
    require(source[0]["batch"] == uid, "Wrong matrix")
    output.mkdir(mode=0o700)
    rows = [dict(issue=CASES[case], group=g, case=case, state="not-run") for g in groups for case in CASES]
    result = dict(pins=pins, batch=uid, attempt=uuid4().hex, driver=digest(Path(__file__)), rows=rows)

    def save():
        tmp = output / "result.tmp"
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        tmp.replace(output / "result.json")

    save()
    for g in groups:
        src = output / g
        target, proof = checked_group(matrix, source, g)
        program = target / "backend/codex-rc"
        fixtures = prepare(src, g, pins)
        for row in rows:
            if row["group"] != g:
                continue
            case = row["case"]
            folder = output / (g + "-" + case)
            folder.mkdir()
            row.update(
                state="started",
                run=proof["run"],
                binary=proof["binarySha256"],
                web=proof["frontendSha256"],
                fixtures=fixtures,
            )
            save()
            start = monotonic()
            try:
                launch = bound(
                    original.direct.integrity.sandbox, PROBE=case + ".py", parse=lambda _, rc, raw: (rc, raw)
                )
                rc, raw = launch(src, folder, g, program)
                row.update(
                    exit=rc, stdout=digest(folder / (g + ".out")), stderr=digest(folder / (g + ".err"))
                )
                require(digest(program) == row["binary"], "Binary changed")
                if rc:
                    row["state"] = "timeout" if rc == 124 else "failed"
                else:
                    obs = observations(raw, g, case)
                    row.update(observed=obs, state="passed" if conforms(case, g, obs) else "difference")
            except Exception as exc:
                row.update(state="tool-error", error=type(exc).__name__)
            finally:
                row["ms"] = round((monotonic() - start) * 1000)
                save()
            print(g, case, row["state"], row.get("observed", ""), flush=True)
    return int(any(r["state"] != "passed" for r in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch", choices=PINS)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    raise SystemExit(run(a.batch, a.matrix.resolve(strict=True), a.output.absolute()))
