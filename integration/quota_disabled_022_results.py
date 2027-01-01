"""Publish only the ordered 022 A INT-100 controls. No backend result is inferred here."""

import argparse
import json
from pathlib import Path
import re

from batch import require
from message_states import unique
from preflight_probe_report import exact
import quota_disabled_022 as driver
from scripts.build.common import digest

DOC = driver.base.MATRIX.parent / "quota-disabled.json"
CODES = {"401": "AUTH_REQUIRED", "409": "STALE_SCOPE", "503": "TARGET_READ_UNAVAILABLE"}


def source_cases(rows):
    expected = []
    for status, retired in ((401, False), (409, False), (503, False), (200, True), (401, True)):
        followup = status in (409, 503)
        states = [[-30000, True, 1, False], [100, not retired, None if retired else 1, False]]
        if followup:
            states += [[200, True, 1, True], [29999, True, 1, True], [30000, True, None, False]]
        else:
            states.append([200, not retired, None, False])
        expected.append(
            dict(
                status=status,
                retired=retired,
                h064=[-30000, 0] + ([30000] if followup else []),
                h070=[-30000],
                states=states,
                expired=[] if retired else [30000 if followup else 200],
                lost=[],
                unexpected=0,
                pending=True,
                cancelled=retired,
            )
        )
    exact(rows, expected, "Changed H064 cache, transport, old-generation or expiration evidence")
    return rows


def browser_cases(rows):
    version = rows[0]["browser"]
    require(re.fullmatch(r"\d+(?:\.\d+)+", version), "Invalid Chromium version")
    before = dict(button=True, dialog=True, value=True, login=False, expired=0, checks=0)
    checking = dict(button=False, dialog=False, value=False, login=False, expired=1, checks=1)
    duplicate = dict(checking, expired=2)
    for row, status in zip(rows, (401, 409, 503), strict=True):
        responses = [401] if status == 401 else [status, 401]
        expected = dict(
            status=status,
            stage="complete",
            pageErrors=0,
            unexpected=0,
            h027=1,
            h064=len(responses),
            responses=responses,
            held=[before] * len(responses),
            browser=version,
            seed=200,
            checking=checking,
            duplicate=duplicate,
            identity=200,
            final=dict(duplicate, login=True),
            loginPath=True,
            sameEpoch=True,
            commands=0,
        )
        if status != 401:
            expected["stale"] = before
        exact(row, expected, "Changed old value, session check, or signed-out result")
    return rows


def report(matrix, folder):
    pins, _, _, info = driver.base.sources(matrix)
    inputs = dict(
        batch=driver.base.ID,
        group="A",
        main=pins["main"],
        web=info["frontendSha256"],
        run=info["run"],
        runner=digest(Path(driver.__file__)),
    )
    attempts = {}
    for key, fixture in driver.CASES.items():
        root = folder / key
        record = json.loads((root / "run.json").read_bytes(), object_pairs_hook=unique)
        hashes = driver.verify(root / "src/frontend", pins["main"], inputs["web"])
        require(
            re.fullmatch("[a-f0-9]{32}", record["attempt"])
            and re.fullmatch(r"v\d+\.\d+\.\d+", record["node"]),
            "Invalid runtime or attempt",
        )
        if not attempts:
            inputs.update(source=hashes, node=record["node"])
        exact(inputs["source"], hashes, "Mixed source")
        log, errors = root / "events.jsonl", root / "private.log"
        require(not errors.read_bytes(), "Review private error log")
        identity = dict(
            case=key,
            attempt=record["attempt"],
            fixture=digest(Path(driver.__file__).with_name(fixture)),
            output=digest(log),
            errors=digest(errors),
            exit=0,
        )
        exact(record, dict(inputs, **identity), "Mixed receipts")
        rows = [json.loads(line, object_pairs_hook=unique) for line in log.read_text().splitlines()]
        verify = source_cases if key == "source" else browser_cases
        attempts[key] = dict(identity, cases=verify(rows))
    require(len({v["attempt"] for v in attempts.values()}) == 2, "Reused attempt")
    return dict(
        inputs=inputs,
        sharedRunner=digest(Path(driver.base.__file__)),
        syntheticCodes=CODES,
        attempts=attempts,
        issue="INT-100",
        backendTested=False,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--export", action="store_true")
    args = cli.parse_args()
    result = report(args.matrix.resolve(strict=True), args.folder)
    if args.export:
        with DOC.open("x") as stream:
            print(json.dumps(result, indent=2), file=stream)
    else:
        exact(json.loads(DOC.read_bytes(), object_pairs_hook=unique), result, "Changed summary")
    print("022 A synthetic controls verified")
