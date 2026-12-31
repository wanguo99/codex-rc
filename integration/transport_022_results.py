"""Independently check one B transport observation, or the two pre-upload stops and the full attempt."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from batch import ROOT, require
from message_states import unique
from preflight_probe_report import exact
from scripts.build.common import digest
import transport_022 as lab

PILOTS = {
    "7d7569b7ba461d595894d2ad69268da61edb4cde82a862b9eb9de931a30642f8": "first",
    "a435442d6678334996e47a274661aeed8d63a42502274b32dd8187a1d97c5b06": "origin",
}
EMPTY = sha256(b"").hexdigest()


def storage(writes):
    require(len(writes) == 2, "Expected two independently opened files")
    for expected, stream in zip((11, 131072), writes, strict=True):
        total = 0
        for offset, length, accepted in stream:
            require(
                all(type(n) is int for n in (offset, length, accepted))
                and offset == total
                and 0 < length == accepted,
                "Repeated, missing or partial SFTP write",
            )
            total += length
        require(total == expected, "Incomplete file")
    return dict(
        opens=2,
        writes=writes,
        renames=2,
        files=2,
        partial=0,
        preserved=True,
        exact=True,
        sameFile=True,
        heldSha256=lab.legacy.PAYLOAD,
        operations=0,
        start=0,
        steer=0,
        versionStable=True,
    )


def verdict(record, pilot=None):
    page = record["page"]
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", page["browser"]), "Unknown browser")
    common = dict(browser=page["browser"], errors=0, blocked=0, faults=0)
    if pilot:
        expected = dict(
            common,
            step="select",
            posts=[],
            xhr=[],
            network=[],
            progress=False,
            stopped=False,
            draft=False,
            drop=False,
            notice="unknown",
        )
        if pilot == "origin":
            expected.update(login=200, selected=200, controls=[200])
        exact(
            record,
            dict(
                page=expected,
                writes=[],
                opens=0,
                renames=0,
                files=0,
                partial=0,
                preserved=True,
                exact=False,
                sameFile=False,
                heldSha256=None,
                operations=0,
                start=0,
                steer=0,
                versionStable=True,
            ),
            "Invalid pre-upload failure",
        )
        return "not-run"
    posts = page["posts"]
    require(len(posts) in (2, 3), "Unexpected H101 count")
    sockets = [row["socket"] for row in posts]
    require(all(type(n) is int and n > 0 for n in sockets), "Missing browser connection")
    retry = len(posts) == 3
    if retry:
        require(sockets[-1] != sockets[-2], "Expected retry on another connection")
    expected = [
        dict(
            socket=n, size=11 if i == 0 else 131072, matched=True, status=409 if i == 2 else 201, receipt=True
        )
        for i, n in enumerate(sockets)
    ]
    require(page["controls"] and set(page["controls"]) == {200}, "Missing or failed H086")
    complete = dict(
        common,
        step="complete",
        login=200,
        selected=200,
        controls=[200] * len(page["controls"]),
        distinctLoginVersion=True,
        posts=expected,
        xhr=[11, 131072],
        network=[201, 409 if retry else 0],
        progress=True,
        stopped=True,
        draft=True,
        drop=True,
        notice="conflict" if retry else "network",
    )
    exact(record, dict(page=complete, **storage(record["writes"])), "Review transport or file evidence")
    return "repeat" if retry else "not-observed"


def collect(folder, meta, files):
    path = folder / "run.json"
    proof = json.loads(path.read_bytes(), object_pairs_hook=unique)
    identity = digest(path)
    pilot = PILOTS.get(identity)
    require(re.fullmatch(r"[0-9a-f]{32}", proof["attempt"]), "Wrong attempt")
    label = folder / "-".join(lab.KEY)
    out = label.with_suffix(".out")
    require(
        digest(label.with_suffix(".err")) == digest(folder / "prepare.log") == EMPTY, "Unexpected diagnostics"
    )
    lines = out.read_bytes().decode("ascii").splitlines()
    require(
        len(lines) == 6
        and lines[0] == "Codex RC configuration is valid."
        and re.fullmatch(r"HTTPS certificate SHA-256: [a-f0-9]{64}", lines[1])
        and lines[2] == ("CLIENT 1 0" if pilot else "CLIENT 0 0")
        and lines[3].startswith("OBS ")
        and lines[4] == "INT packaged"
        and lines[5] == "PASS: 6 v2 HTTP operations validated against the reference route models",
        "Missing service, client or bootstrap checks",
    )
    data = json.loads(lines[3][4:], object_pairs_hook=unique)
    status = verdict(data, pilot)
    state = {"first": "finished", "origin": "failed"}.get(
        pilot, "repeat" if status == "repeat" else "finished"
    )
    tools = files.copy()
    if pilot:
        # The two pre-upload versions are still available alongside their private logs.
        for name in (*lab.CLIENTS, "transport_022.py"):
            tools[name] = digest(folder / "input" / name)
    exact(
        proof,
        dict(
            meta,
            attempt=proof["attempt"],
            files=tools,
            state=state,
            setup=EMPTY,
            exit=0,
            stdout=digest(out),
            stderr=EMPTY,
        ),
        "Changed run metadata",
    )
    return dict(
        attempt=proof["attempt"],
        source=identity,
        stdout=proof["stdout"],
        files=tools,
        driverState=state,
        probeExit=0,
        clientExit=int(bool(pilot)),
        result=status,
        observed=data,
    )


def export(matrix, folders):
    root = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(root.is_relative_to(ROOT / ".local") and not root.stat().st_mode & 0o077, "Private TMPDIR")
    _, info = lab.source(matrix, "B")
    meta = dict(
        batch=info["batch"], pins=info["pins"], versions=info["versions"], program=info["groups"]["B"]
    )
    with TemporaryDirectory(dir=root) as tmp:
        files = lab.prepare(Path(tmp) / "lab", meta["pins"])
    runs = [collect(f, meta, files) for f in folders]
    require(
        len(runs) in (1, 3)
        and [r["source"] for r in runs[:-1]] in ([], list(PILOTS))
        and runs[-1]["source"] not in PILOTS,
        "Wrong transport sequence",
    )
    return dict(meta, reader=digest(Path(__file__)), runs=runs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("folders", type=Path, nargs="+")
    args = cli.parse_args()
    data = export(args.matrix.resolve(strict=True), [f.resolve(strict=True) for f in args.folders])
    with args.output.open("x") as stream:
        print(json.dumps(data, sort_keys=True, indent=2), file=stream)
    print([r["result"] for r in data["runs"]])
    raise SystemExit(int(data["runs"][-1]["result"] == "repeat"))
