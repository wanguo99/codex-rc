"""Validation of per-browser, per-service results from the isolated FE10 fixtures."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

from fe11_snapshot import progress_views
from matrix import PROGRESS, ROOT, require


ARCHIVE = PROGRESS.with_name("frontend-fe10-2.jsonl")
RECEIPTS = PROGRESS.with_name("frontend-fe10-2-receipts.jsonl")
DRAFTS = PROGRESS.with_name("frontend-fe10-2-drafts.jsonl")
DEADLINES = PROGRESS.with_name("frontend-fe10-2-deadlines.jsonl")
LAYOUT = PROGRESS.with_name("frontend-fe10-3.jsonl")
PANELS = PROGRESS.with_name("frontend-fe10-3-panels.jsonl")
SHORT = PROGRESS.with_name("frontend-fe10-3-short.jsonl")
FINAL = PROGRESS.with_name("frontend-fe10-7.jsonl")
FOCUS_BUILD = PROGRESS.with_name("frontend-fe10-7-focus.jsonl")
BADGE_BUILD = PROGRESS.with_name("frontend-fe10-7-badges.jsonl")
# Most recent observations first. Keep an earlier result when later
# targeted runs did not repeat every branch for the same W.
PAIR_ARCHIVES = (DEADLINES, DRAFTS, RECEIPTS, ARCHIVE)
PAIRED_STAGES = {
    "FE10.2": PAIR_ARCHIVES,
    "FE10.3": (SHORT, PANELS, LAYOUT),
    "FE10.7": (BADGE_BUILD, FOCUS_BUILD, FINAL),
}
ENGINES = ("chromium", "firefox", "webkit")
SERVICES = ("python", "rust")
ASSETS = ("manifestSha256", "publicFiles", "compressedSha256", "compressedFiles")
SCENARIOS = {
    "FE_H079_STRICT_ATTEMPT": {"1"},
    "FE8_START_ACTIVE": {"1"},
    "FE8_RELEASE_BETWEEN": {"1"},
    "FE9_ASSET": {"failed", "held", "expired"},
    "FE9_BINDING": {"account", "config"},
    "FE9_EXISTING": {"1"},
    "FE9_OBSERVATION": {"late"},
    "FE9_SCOPE": {"capacity", "epoch", "switch"},
}
ORDER = ("W09-106", "W09-107", "W09-116", "W09-199", "W09-200", "W09-225")


@dataclass(frozen=True)
class Scenario:
    entry: str
    backend: str
    args: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()

    def __post_init__(self):
        require(
            bool(re.fullmatch(r"[a-z0-9_]+_pair|runtime_pair_targets|pair_probe", self.entry)), "Bad entry"
        )
        require(self.backend in SERVICES, "Bad service")
        require(len(self.env) <= 1 and all(v in SCENARIOS.get(k, ()) for k, v in self.env), "Bad variant")
        if "FE_H079_STRICT_ATTEMPT" in dict(self.env):
            require(self.entry == "status_deadline_pair", "Wrong deadline entry")
        # No paths, credentials, executable selection or arbitrary flags from the ledger.
        args = self.args[:-1] if self.args[-1:] == ("--narrow",) else self.args
        valid = args in ((), ("--gesture", "all"), ("--inline",), ("--touch",), ("--off",), ("--simulation",))
        if len(args) == 2:
            flag, value = args
            if flag in ("--family", "--case"):
                valid = bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", value))
            if flag == "--simulation":
                valid = value in {"temporary", "persistent", "revoked"}
        require(valid, "Bad arguments")
        if self.entry.startswith("terminal_"):
            off = self.entry == "terminal_pair" and not args
            if self.entry == "terminal_status_pair":
                off = args == (("--off",) if self.backend == "python" else ())
            simulation = self.backend == "python" and args[:1] == ("--simulation",)
            require(off or simulation, "Terminal case must be disabled or synthetic")

    @property
    def name(self):
        return "-".join(
            [
                self.entry,
                *(a.removeprefix("--") for a in self.args),
                *(k.lower() + "-" + v for k, v in self.env),
                self.backend,
            ]
        )

    @property
    def script(self):
        return Path("scripts/frontend_acceptance") / (self.entry + ".py")

    @classmethod
    def from_record(cls, item):
        scenario = cls(
            item["entry"], item["backend"], tuple(item["args"]), tuple(sorted(item.get("env", {}).items()))
        )
        require(
            item["id"] == scenario.name and (ROOT / scenario.script).is_file(),
            "Missing or mismatched pair entry",
        )
        return scenario


def read_reports(path):
    if path == PROGRESS:
        return progress_views(path)[0]
    return [json.loads(line) for line in path.read_text().splitlines()]


def resources(dist):
    """Recompute the exact path and raw content manifest checked over TLS by runtime_pair."""
    plain, encoded = sha256(), sha256()
    count = 0
    copies = {"br": 0, "gzip": 0}
    for path in sorted(dist.rglob("*")):
        if not path.is_file() or path.suffix in {".br", ".gz"}:
            continue
        name = path.relative_to(dist).as_posix()
        if name not in {"index.html", "sw.js", "manifest.webmanifest"} and not name.startswith(
            ("assets/", "icons/")
        ):
            continue
        plain.update(name.encode() + b"\0" + sha256(path.read_bytes()).digest())
        count += 1
        for coding, suffix in (("br", ".br"), ("gzip", ".gz")):
            variant = path.with_name(path.name + suffix)
            if variant.is_file():
                encoded.update((name + suffix).encode() + b"\0" + sha256(variant.read_bytes()).digest())
                copies[coding] += 1
    require((dist / "index.html").is_file() and count > 1, "Build the frontend first")
    return dict(
        publicFiles=count,
        manifestSha256=plain.hexdigest(),
        compressedFiles=copies,
        compressedSha256=encoded.hexdigest(),
    )


def order_checks(engine, backend, reports):
    """H114 and H016 use the original action recorder instead of registry_fixture."""
    modes = ("python", "simulated-rust") if backend == "python" else ("rust",)
    expected = Counter((mode, targets) for mode in modes for targets in (1, 2))
    require(Counter((r["mode"], r["targets"]) for r in reports) == expected, "Order probe coverage mismatch")
    for row in reports:
        active = row["mode"] == "python"
        if active and row["targets"] == 2:
            require(
                row.get("emptyButtons") == {"fresh": 2, "peer": 2, "reset": 3},
                "Empty toolbar persistence mismatch",
            )
        require(
            row["put"] == (200 if active else 422)
            and row["revision"] == int(active)
            and row["peerNotification"] is active,
            "Preference acceptance mismatch",
        )
        requests = ["PUT"] if active else ["PUT", "GET"]
        require(
            row["beforeReopen"] == requests and row["afterReopen"] == requests + ["GET"],
            "Unexpected preference retry",
        )
        moves = [("down", False), ("up", False), ("drag", False), ("drag", True)]
        if engine == "chromium":
            moves.append(("touch", True))
        require(
            row["moves"]
            == [
                dict(
                    action=a,
                    narrow=n,
                    notice=not active,
                    rereads=0 if active else row["targets"],
                    status=200 if active else 405,
                )
                for a, n in moves
            ],
            "Unexpected order write or reread",
        )
    return set(ORDER) | ({"W09-117"} if engine == "chromium" else set())


def identities(checks):
    return {m[1] for c in checks if (m := re.match(r"^(W\d{2}-\d{3})(?!\d)", c["id"]))}


def summarize(scenario, engine, reports, assets, version):
    require(engine in ENGINES and version and reports, "Missing browser evidence")
    require(
        all(
            row["engine"] == engine
            and row["browserVersion"] == version
            and not set(row) & {"failed", "boundary", "rejected"}
            for row in reports
        ),
        "Failed or different browser",
    )
    if scenario.entry == "pair_probe":
        order_checks(engine, scenario.backend, reports)
        return [{k: v for k, v in row.items() if k not in {"browserVersion", "engine"}} for row in reports]
    expected_rows = 4 if scenario.entry == "enrollment_pair" else 1
    require(len(reports) == expected_rows, "Incomplete pair reports")
    result = []
    for row in reports:
        require(
            row["backend"] == scenario.backend and row["checks"] and row["limits"], "Missing service evidence"
        )
        require(all(row[k] == assets[k] for k in ASSETS), "Different embedded frontend")
        # Record only the fixed, human-readable assertions, input and viewport.
        doc = {
            k: row[k]
            for k in ("checks", "serviceChecks", "limits", "case", "viewport", "viewports")
            if k in row
        }
        for check in doc["checks"] + doc.get("serviceChecks", []):
            require(
                check["id"]
                and check["scope"]
                and re.fullmatch(
                    r"scripts/frontend_acceptance/[a-zA-Z0-9_-]+\.(?:mjs|py):[1-9]\d*", check["check"]
                ),
                "Missing assertion location",
            )
        result.append(doc)
    return result


def assertion_key(check):
    item = dict(check)
    item["check"] = item["check"].rsplit(":", 1)[0]
    # Only the measured cancellation instant varies in this assertion.
    # Keep the caller and HTTP deadlines as well as the verified interval.
    if item["id"] == "W22-149" and item["check"].endswith("/status_deadline_pair.mjs"):
        pattern = r"原信号在 (\d+) ms 撤销"
        actual = re.search(pattern, item["scope"])
        require(actual and 11500 <= int(actual[1]) < 15500, "H079 outside observed deadline")
        item["scope"] = re.sub(pattern, "原信号按期撤销", item["scope"])
    return json.dumps(item, sort_keys=True)


def signature(row):
    normalized = dict(row)
    for key in ("checks", "serviceChecks"):
        if key in row:
            normalized[key] = sorted(assertion_key(check) for check in row[key])
    return json.dumps(normalized, sort_keys=True)


def matches(current, expected):
    # Compare multisets so that changing a device, replacing a dedicated
    # assertion with a shared check, or dropping a repeated action fails.
    return Counter(map(signature, current)) == Counter(map(signature, expected))


def variants(item):
    indexed = {}
    for variant in item["variants"]:
        require(variant["engines"] and variant["reports"], "Empty browser group")
        for engine in variant["engines"]:
            require(engine in ENGINES and engine not in indexed, "Duplicate or unknown browser")
            indexed[engine] = variant["reports"]
    require(indexed.keys() == set(ENGINES), "Incomplete three-engine evidence")
    return indexed


def w_ids(scenario, engine, reports):
    if scenario.entry == "pair_probe":
        return order_checks(engine, scenario.backend, reports)
    if scenario.entry == "status_deadline_pair":
        checks = [c["id"] for report in reports for c in report["checks"]]
        strict = "FE_H079_STRICT_ATTEMPT" in dict(scenario.env)
        require(
            checks.count("W22-149") == 1 and checks.count("W22-149.attempt") == int(strict),
            "Wrong H079 deadline assertion",
        )
    if scenario.entry == "find_quota_pair":
        key = "W12-278" if "--narrow" in scenario.args else "W12-001"
        expected = (
            [f"{key}.late-quota", "FE10.quota.layout"]
            if scenario.backend == "python"
            else [f"{key}.quota-blocked"]
        )
        require(
            len(reports) == 1 and [c["id"] for c in reports[0]["checks"]] == [*expected, "FE3.account.scope"],
            "Missing local search, layout or quota gate assertion",
        )
    if scenario.entry == "receipt_parallel_pair":
        require(
            len(reports) == 1
            and [c["id"] for c in reports[0]["checks"]]
            == ["FE6.parallel.probe", "FE6.parallel.auto", "FE6.parallel.cancel", "FE3.account.scope"],
            "Missing independent polling or cancellation check",
        )
        return {"W21-102", "W21-159"}
    return {k for row in reports for k in identities(row["checks"])}
