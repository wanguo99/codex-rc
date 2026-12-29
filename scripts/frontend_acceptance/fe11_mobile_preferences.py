"""Replay the 6cf115d1 supplement against one explicit, already built fixture tree."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEVEN = "b0d28770005b7a04d531484ca880cb068217c9d2"
EIGHT = "0f7d36abaeb9396d601aa7a9a6b046bb763d4f23"
NINE = "9a6b3eb9054b0a53fbc4e7b03a20eef9bd8d80c4"
TEN = "a739f6876b80bd2afe03dad3f58fd4d906fbc999"
CHANGE = "6cf115d16b79ff296255dbec5bf97348ab746141"
ITEMS = """F15-016 F21-018 F21-021 F21-022 F21-032 F22-037
W09-096 W09-097 W09-100 W09-104 W18-584 W18-585 W18-586 W18-587 W18-603 W18-604 W18-605 W22-094""".split()
ENGINES = ("chromium", "firefox", "webkit")
PROBE = "fe11_mobile_preferences.mjs"
# The line numbers below deliberately pin key executed assertions to this revision.
# Observe all hits, not just these mandatory witnesses.
NODE = {
    "store": (
        "session-list-store",
        "^(W08-032/035 (denial|configuration|a late preferences)|W08-032 observing a new account|W09-096/097|W09-098/104|W09-104 retiring|W09-097/100|a slow first preference"
        "|preference timeout keeps pins|temporary preferences recover server pins"
        "|preference retry limits|RC users sharing an SSH|an incomplete response never|unverified account ordering)",
        22,
        [
            917,
            945,
            970,
            985,
            986,
            991,
            1034,
            1051,
            1178,
            1542,
            4634,
            4658,
            4683,
            4691,
            4698,
            4925,
            4955,
            4957,
            4962,
            4964,
            4969,
            4997,
            5001,
            5038,
            5061,
            5066,
            5067,
        ],
    ),
    "dock": (
        "workspace/mobile-interactions",
        "^(layout:|W18-)",
        5,
        [77, 78, 152, 153, 154, 180, 226, 450, 485, 486, 547, 637, 638],
    ),
    "read": (
        "workspace/session-preferences",
        "^preferences: (a response beyond five seconds|transient read contention)",
        2,
        [341, 343, 344, 345, 366, 367, 368],
    ),
    "tap": (
        "workspace/interaction-delivery",
        "^interactions: dismissible notifications leave the last mobile session tappable",
        1,
        [211, 212, 213],
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_source(root, revision):
    verification = "docs/product-inventory/changes/verification.jsonl"
    paths = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "--full-tree",
            "-r",
            "-z",
            revision,
            "--",
            "frontend",
            "backend",
            "tests",
            verification,
        ],
        cwd=HERE,
    )
    require(paths, "No reference source")
    for record in paths.rstrip(b"\0").split(b"\0"):
        header, name = record.decode().split("\t", 1)
        data = (root / name).read_bytes()
        blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        require(blob == header.split()[-1], f"Source drift from {revision}: {name}")
    rows = [json.loads(line) for line in (root / verification).read_text().splitlines()]
    changed = [r for r in rows if r["commit"] == CHANGE]
    require(len(changed) == 1 and Counter(changed[0]["items"]) == Counter(ITEMS), "Wrong product delta")
    return changed[0]["result"]


def fingerprint(front):
    dist = front / "dist"
    require((dist / "index.html").is_file(), "Missing production index.html")
    manifest = {
        file.relative_to(dist).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(dist.rglob("*"))
        if file.is_file()
    }
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def check_hits(hits, filename, lines, repeats=None):
    for line in lines:
        key = f"{filename}:{line}"
        require(hits.get(key, 0) > 0, "No runtime assertion at " + key)
    for line, count in (repeats or {}).items():
        key = f"{filename}:{line}"
        require(hits.get(key) == count, "Wrong assertion count at " + key)


def check_tap(log, expected):
    rows = re.findall(r"^ok (\d+) - (.+)$", log, re.M)
    require([int(n) for n, _ in rows] == list(range(1, expected + 1)), "Incomplete TAP sequence")
    titles = [title for _, title in rows]
    require(
        len(set(titles)) == expected and not re.search(r"^not ok |# (SKIP|TODO)", log, re.M),
        "Missing or duplicate case",
    )
    for metric in ("tests", "pass", "fail", "cancelled", "skipped", "todo"):
        count = expected if metric in ("tests", "pass") else 0
        require(re.findall(rf"^# {metric} (\d+)$", log, re.M) == [str(count)], "Invalid TAP " + metric)
    return titles


def check_probes(engine, rows):
    order = ["H073", "list", "anchors", "keyboard"]
    require([r["probe"] for r in rows] == order, "Incomplete probe sequence")
    require(
        all(r["engine"] == engine and r["writes"] == 0 for r in rows), "Wrong browser or unexpected mutation"
    )
    read, listing, anchors, keyboard = rows
    require(
        read["requests"] == {"east": 2, "west": 3}
        and read["confirmedPins"] == 2
        and read["timeoutNotices"] == 1,
        "H073 result",
    )
    # Exact deadline boundaries use the store's controlled clock. This also
    # rules out accidentally running an accelerated browser fixture.
    require(
        len(read["delays"]) == 3
        and min(read["delays"]) >= 14900
        and len(read["retries"]) == 2
        and min(read["retries"]) >= 1950,
        "H073 real timers",
    )
    require(0 < read["visibleByMs"] < min(read["delays"]), "Late first listing")
    inset = 34 if engine == "chromium" else None
    reserve = inset or 0
    require(listing["inset"] == inset and listing["approval"] and listing["tapped"], "Unsafe list")
    require(
        (listing["padding"], listing["scroll"]) == (34 + reserve, 26 + reserve)
        and abs(listing["gap"] - 18 - max(8, reserve)) < 2,
        "List geometry",
    )
    require(
        len(anchors["gaps"]) == 6
        and all(abs(a - b) < 2 for a, b in zip(anchors["gaps"], [64] * 5 + [8], strict=True)),
        "Dock anchors",
    )
    require(
        len(keyboard["edges"]) == 2 and all(abs(g - 8) < 1 for g in keyboard["edges"]), "Keyboard geometry"
    )


def execute(front, out, name, command, engine=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RC_", "CODEX_", "NODE_", "PLAYWRIGHT_"))}
    if "PLAYWRIGHT_BROWSERS_PATH" in os.environ:
        env["PLAYWRIGHT_BROWSERS_PATH"] = os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    env["FE11_MOBILE_HITS"] = str(out / (name + ".hits.json"))
    if engine:
        env["PLAYWRIGHT_BROWSER"] = engine
    print(name, flush=True)
    proc = subprocess.run(
        command,
        env=env,
        cwd=front.parent if name == "service" else front,
        text=True,
        capture_output=True,
        timeout=140,
        check=False,
    )
    (out / (name + ".log")).write_text(proc.stdout + proc.stderr)
    proc.check_returncode()
    if name == "service":
        return json.loads(proc.stdout)
    return proc.stdout, json.loads(Path(env["FE11_MOBILE_HITS"]).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", required=True, type=Path)
    parser.add_argument("--revision", choices=(SEVEN, EIGHT, NINE, TEN), required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--expect-dist", help="Require the supplied SHA256 of the sorted asset manifest")
    args = parser.parse_args()
    front = args.frontend.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir(mode=0o700, parents=True)
    require(front.name == "frontend", "Select the frontend directory")
    official = check_source(front.parent, args.revision)
    digest = fingerprint(front)
    if args.expect_dist:
        require(digest == args.expect_dist, "Unexpected production build")
    evidence = {
        "commit": args.revision,
        "dist": digest,
        "change": CHANGE,
        "items": ITEMS,
        "originalResult": official,
        "runs": {},
    }
    runs = evidence["runs"]
    hits = execute(
        front, out, "service", [sys.executable, "-B", "-I", HERE / "fe11_mobile_preferences_backend.py"]
    )
    check_hits(
        hits,
        "tests/test_preference_slots.py",
        [52, 76, 79, 82, 115, 138, 150, 152, 154, 158, 160, 173, 194, 208, 209, 211],
    )
    check_hits(hits, "tests/test_self_enrollment.py", [1358], {1374: 2})
    check_hits(hits, "tests/test_management.py", [143, 223])
    check_hits(hits, "tests/test_catalog_controls.py", [476])
    check_hits(
        hits,
        "scripts/frontend_acceptance/fe11_mobile_preferences_backend.py",
        [43, 44, 45, 46, 61, 65],
        {31: 32, 55: 5},
    )
    runs["service"] = {"tests": 15, "hits": hits}
    node = ["node", "--import", HERE / "fe11_mobile_preferences_trace.mjs"]

    def group(key, engine=None):
        name = engine + "-" + key if engine else key
        test, pattern, count, lines = NODE[key]
        cmd = [
            *node,
            "--test",
            "--test-concurrency=1",
            "--test-reporter=tap",
            "--test-name-pattern=" + pattern,
            "tests/" + test + ".mjs",
        ]
        log, hits = execute(front, out, name, cmd, engine)
        titles = check_tap(log, count)
        filename = "workspace/question-cards" if key == "tap" else test
        repeats = {986: 5, 4634: 2, 5001: 2, 5038: 2} if key == "store" else None
        check_hits(hits, "frontend/tests/" + filename + ".mjs", lines, repeats)
        runs[name] = {"titles": titles, "hits": hits}

    group("store")
    for engine in ENGINES:
        for key in ("dock", "read", "tap"):
            group(key, engine)
        name = engine + "-probes"
        log, hits = execute(front, out, name, [*node, HERE / PROBE, "--frontend", front], engine)
        rows = [json.loads(line) for line in log.splitlines()]
        check_probes(engine, rows)
        check_hits(
            hits,
            "scripts/frontend_acceptance/" + PROBE,
            [89, 113, 118, 119, 120, 122, 124, 126, 130, 137, 138, 187, 188, 189, 233],
            {44: 4, 53: 24, 291: 2},
        )
        runs[name] = {
            "observations": rows,
            "safeAreaOverride": "34px" if engine == "chromium" else "unsupported",
            "hits": hits,
        }
    require(fingerprint(front) == digest, "Build changed during run")
    (out / "summary.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n")
    print("6F/12W supplement complete against " + args.revision + " dist " + digest)


if __name__ == "__main__":
    main()
