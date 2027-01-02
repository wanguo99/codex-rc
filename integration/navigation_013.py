"""Apply the 013 selector to transport recovery and the 200-header/body interruption probe."""

import json
import sys

import blank_012 as blank
from batch import require
from candidate_controls import bound
from frontend_increment import reviewed
import navigation_012 as adjacent
import navigation_recovery as recovery

CASES = blank.CASES + ("body", "body-cancel")
BODY = {"limitsHeaders", "limitsFinished", "limitsInterrupted"}
DRIVERS = blank.DRIVERS | {
    "fe13_blank_pair.py": "5b4c3f23bba5826fb91a878b48c8d1f9108fd624f4272561efc068d76f21928f",
    "fe13_blank_pair.mjs": "b3f0c55a89b4d5c7914653b7e7264d12ee6e85c154e2f7d4f26d6d8cfddf0c0a",
}
FIXTURES = recovery.FIXTURES | {
    "http-transport.mjs": "720e7df62ca754c004fc337c08d0ed3b947c684cc3a8595d4d93cf1eb4a9ad96"
}


def inputs(schema):
    require(schema == "012", "Use the reviewed 012 transport schema")
    return reviewed("013")


def select(case):
    require(case in CASES, "Unexpected probe")
    return {"body": "held", "body-cancel": "cancel"}.get(case, case)


def command(group, case, view):
    cmd = blank.command(group, select(case), view)
    if case in ("body", "body-cancel"):
        cmd[cmd.index("--hold-limits")] = "--hold-limits-body"
    return cmd


def observations(raw, code, group, case, engine, view, count):
    extra = set()
    for line in raw.splitlines():
        if line.startswith(b"{"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and "checks" in r:
                extra = BODY & set(r.get("events", {}))
    require(not extra or case in ("body", "body-cancel"), "Unexpected body counters")
    row = bound(blank.observations, NAMES=blank.NAMES | extra)(
        raw, code, group, select(case), engine, view, count
    )
    if row["passed"] and case in ("body", "body-cancel"):
        events = row["events"]
        require(events.get("limitsHeaders") == 200, "Missing 200")
        if case == "body-cancel":
            require(
                events.get("limitsInterrupted") == 1 and not events.get("limitsFinished"), "Not interrupted"
            )
    return row


def main():
    require(len(sys.argv) > 1 and sys.argv[1] in ("http", "blank", "paired"), "Select http, blank or paired")
    mode = sys.argv.pop(1)
    projection = bound(recovery.projection, reviewed=inputs)
    if mode == "http":
        return bound(recovery.main, projection=projection, FIXTURES=FIXTURES, __file__=__file__)()
    if mode == "paired":
        return bound(adjacent.paired.cli, run=bound(adjacent.run, reviewed=inputs))()
    return bound(
        blank.main,
        CASES=CASES,
        DRIVERS=DRIVERS,
        command=command,
        observations=observations,
        projection=projection,
    )()


if __name__ == "__main__":
    sys.exit(main())
