"""Replay the 018 SSH input order against the 021 B package and reviewed FE selectors."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from batch import FE, ROOT, git, require
from candidate_controls import bound
from decision_services import fixed, PINS
from evidence import checked_group, context
import restart_018 as restart
from scripts.build.common import digest


def verify(matrix, folder, observe):
    pins = fixed("021")
    source = context(matrix, pins)
    dest, proof = checked_group(matrix, source, "B")
    assets = restart.tls_files(dest / "frontend/dist")
    run = json.loads((folder / "run.json").read_text())
    tools = {k: digest(Path(restart.__file__).with_name(k)) for k in ["restart_018.py", *restart.FIXTURES]}
    require(run["tools"] == tools and re.fullmatch(r"[a-f0-9]{32}", run["attempt"]), "Different SSH driver")
    require(
        ("observeForms" in run) == observe
        and (not observe or re.fullmatch(r"[a-f0-9]{64}", run["observeForms"])),
        "Unexpected observation",
    )
    require(
        run["batch"] == source[0]["batch"] == PINS["021"][1]
        and run["pins"] == pins
        and run["groups"] == {"B": {k: proof[k] for k in ("binarySha256", "frontendSha256", "run")}},
        "Wrong package",
    )
    expected = restart.selection(["B"], ["forms"] if observe else ["details", "forms"], ["desktop", "touch"])
    require(run["inputs"] == [list(key) for key in expected], "Unexpected SSH inputs")
    lines = (folder / "attempts.jsonl").read_text().splitlines()
    require(len(lines) == len(expected) * 2, "Interrupted SSH probe")
    results = []
    for key, begin, end in zip(expected, lines[::2], lines[1::2], strict=True):
        start, finish = map(json.loads, (begin, end))
        heading = dict(
            zip(("group", "case", "engine", "view"), key, strict=True),
            phase="browser",
            attempt=run["attempt"],
        )
        require(start == heading | dict(state="started"), "Unexpected start")
        name = folder / "-".join(key)
        state, details = restart.collect(
            finish["exit"], name.with_suffix(".out"), name.with_suffix(".err"), proof, assets, key
        )
        require(
            type(finish["exit"]) is int
            and json.dumps(finish, sort_keys=True)
            == json.dumps(heading | dict(state=state) | details, sort_keys=True),
            "Incorrect SSH result",
        )
        results.append(finish)
    require(
        run["state"] == ("finished" if all(r["state"] == "passed" for r in results) else "failed"),
        "Unexpected verdict",
    )
    return dict(
        attempt=run["attempt"],
        batch=run["batch"],
        groups=run["groups"],
        tools=run["tools"],
        reader=digest(Path(__file__)),
        log=digest(folder / "attempts.jsonl"),
        metadata=digest(folder / "run.json"),
        observed=run.get("observeForms"),
        fixtures={
            name: sha256(git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/" + name)).hexdigest()
            for name in (
                "ssh_detail.mjs",
                "ssh_forms_pair.mjs",
                "registry_fixture.mjs",
                "runtime_pair.py",
                *(() if observe else ("connection_pair.py", "connection_pair.mjs")),
            )
        },
        rows=results,
    )


def run(args):
    pins = fixed("021")
    require(context(args.matrix, pins)[0]["batch"] == PINS["021"][1], "Wrong batch")
    args.groups = ["B"]
    args.views = ["desktop", "touch"]
    args.cases = ["forms"] if args.observe_forms else ["details", "forms"]
    return bound(restart.run, reviewed=lambda _: (pins, None))(args)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--observe-forms", action="store_true")
    cli.add_argument("--read", action="store_true")
    a = cli.parse_args()
    if a.read:
        report = verify(a.matrix, a.output, a.observe_forms)
        print(json.dumps(report, sort_keys=True, indent=2))
        raise SystemExit(int(any(row["state"] != "passed" for row in report["rows"])))
    else:
        raise SystemExit(run(a))
