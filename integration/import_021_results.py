"""Read the original and first-request INT-016 reports without mixing B, D or retries."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from batch import require
from decision_service_results import load
from decision_services import fixed, PINS
from evidence import checked_group, context
import import_021 as probe
from scripts.build.common import digest

EXPECTED = dict(step=6, code=1, expected=1, fallback=0, reconnect=1, blocked=0, errors=0)


def check(row, group, proof, strict):
    code = probe.first_read() if strict else probe.original.import_browser()
    require(
        row["batch"] == PINS["021"][1]
        and row["run"] == proof["run"]
        and row["web"] == proof["frontendSha256"]
        and row["binary"] == proof["binarySha256"]
        and row["browser"] == sha256(code.encode()).hexdigest()
        and row["group" if group == "B" else "pair"] == group
        and row["accepted"] is True
        and type(row["exit"]) is int
        and row["exit"] == 0
        and json.dumps(row["observation"], sort_keys=True) == json.dumps(EXPECTED, sort_keys=True),
        "Wrong input, missing step or unsuccessful recovery",
    )
    if group == "B":
        migration = row["summary"]
        require(
            row["phases"] == ["upgraded", "offline", "verified"]
            and migration["oldSessionRevoked"] is True
            and migration["unchangedPassword"] is True
            and migration["initialAuth"] == 0
            and migration["manualAuth"] == 1
            and migration["afterRestart"] == 2
            and migration["epochs"] == 2
            and (migration["before"], migration["after"], migration["backup"]) == (24, 25, 24),
            "Incomplete Python upgrade",
        )


def read(folder, group, proof, pins, strict, target):
    manifest = load(folder / "019.json")
    files = manifest["evidence"]
    name = "upgrade.json" if group == "B" else "import-ui.json"
    require(
        manifest["pins"] == pins
        and manifest["batch"] == PINS["021"][1]
        and manifest["groups"] == [group]
        and manifest["exit"] == 0
        and manifest["mode"] == ("upgrade" if group == "B" else "import")
        and set(files) == ({name} if group == "B" else {name, "service.json"})
        and all(digest(folder / k) == v for k, v in files.items()),
        "Mixed receipts",
    )
    row = load(folder / name)
    check(row, group, proof, strict)
    result = dict(
        selector="first" if strict else "original",
        manifest=digest(folder / "019.json"),
        files=files,
        group=group,
        run=row["run"],
        binary=row["binary"],
        web=row["web"],
        browser=row["browser"],
        exit=row["exit"],
        observation=row["observation"],
        output=row["log"],
    )
    if group == "B":
        stem = folder / "B-upgrade-chromium-desktop"
        require(
            row["log"] == digest(stem.with_suffix(".out"))
            and row["errors"] == digest(stem.with_suffix(".err"))
            and row["summary"]["assets"] == probe.original.sandbox.tls_files(target / "frontend/dist"),
            "Changed Python evidence",
        )
        result.update(
            phases=row["phases"], summary=row["summary"], errors=row["errors"], client=row["client"]
        )
    else:
        service = load(folder / "service.json")
        summary = service["results"]
        attempts = summary["attempts"]["import_recovery"]
        require(
            row["pins"] == service["pins"] == pins
            and service["suites"] == ["import_recovery"]
            and service["log"] == row["log"] == digest(folder / "result.log")
            and service["exit"] == 0
            and summary["attempted"] == len(attempts) == 1
            and not summary["initialFailures"]
            and not summary["remainingFailures"]
            and not summary["noHttpSamples"]
            and attempts[0]["mode"] == "initial"
            and attempts[0]["exit"] == 0
            and attempts[0]["samples"] > 0
            and attempts[0]["log"] == row["detail"] == digest(folder / "captures/import_recovery.log")
            and attempts[0]["capture"] == digest(folder / "captures/import_recovery.json"),
            "Changed Rust evidence",
        )
        result.update(
            detail=row["detail"],
            capture=attempts[0]["capture"],
            samples=attempts[0]["samples"],
            driver=row["driver"],
        )
    return result


def archive(matrix, root):
    pins = fixed("021")
    src = context(matrix, pins)
    require(src[0]["batch"] == PINS["021"][1], "Different freeze")
    groups = {g: checked_group(matrix, src, g) for g in "BD"}
    rows = [
        read(root / (prefix + g), g, groups[g][1], pins, prefix == "first", groups[g][0])
        for prefix in ("import", "first")
        for g in "BD"
    ]
    return dict(batch=src[0]["batch"], pins=pins, entry=digest(Path(probe.__file__)), rows=rows)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(archive(args.matrix, args.root), sort_keys=True, indent=2))
