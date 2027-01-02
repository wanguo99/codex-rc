"""Build a per-input comparison from *complete* service and archive runs.

Paths JSON has A/B/C/D objects, each with archived, standard, supplement,
retention directories and (only C/D) binary. Resolve relative paths against
that file. Compare a second Rust revision by invoking again with new C/D.
Use --services-only with a separate config omitting archived for a new build.
Never assign a historical replay to a different browser or backend binary.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from fe11_replay_review import GROUPS, NEGATIVE, compare, references
from fe11_service_review import combine, review
from matrix import require
from pair_evidence import ENGINES, ORDER, identities, resources

SCOPES = ("archived", "standard", "supplement", "retention")


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def status(entry):
    if not entry:
        return "absent"
    require(entry["status"] in ("pass", "observed", "failed"), "Incomplete result")
    if entry["status"] == "failed":
        fields = (
            "checks",
            "observations",
            "serviceChecks",
            "directW",
            "w",
            "negative",
            "gaps",
            "derived",
            "negativeSuffix",
        )
        require(not any(entry.get(k) for k in fields), "Failed evidence")
        return "failed"
    if entry.get("gaps"):
        return "gap"
    return entry["status"]


def compact(entry, *, order_ids=None):
    result = {"status": status(entry)}
    if result["status"] == "failed":
        return result | {k: entry[k] for k in ("failure", "stage", "runner") if k in entry}
    if result["status"] == "pass":
        observations = [(x["column"], x["id"], x["check"]) for x in entry["observations"]]
        browser = [x for x in entry["observations"] if x["column"] == "checks"]
        keys = identities(browser)
        denied = identities(x for x in browser if NEGATIVE.search(x["id"]))
        require(
            entry["checks"] == len(browser)
            and keys <= set(entry["w"])
            and entry.get("derived", []) == sorted(set(entry["w"]) - keys)
            and entry.get("negativeSuffix", []) == sorted(denied),
            "Wrong archive labels",
        )
        result["direct"] = sorted(keys - denied)
        for key in ("derived", "negativeSuffix"):
            if entry.get(key):
                result[key] = entry[key]
    else:
        observations = [(field, *x) for field in ("checks", "serviceChecks") for x in entry.get(field, [])]
        # A service-only check never establishes a browser result, including a negative one.
        negative = sorted({key for _, key, _ in observations if NEGATIVE.search(key)})
        browser = [{"id": key} for key, _ in entry.get("checks", [])]
        direct = identities(x for x in browser if x["id"] not in negative)
        denied = identities(x for x in browser if x["id"] in negative)
        require(
            entry["directW"] == sorted(direct)
            and entry["negative"] == negative
            and entry["gaps"] == [key for key in negative if key.lower().endswith(".gap")],
            "Wrong service labels",
        )
        result["direct"] = sorted(direct - denied)
        if denied:
            result["negativeSuffix"] = sorted(denied)
        for key in ("negative", "gaps"):
            if entry[key]:
                result[key] = entry[key]
    if not observations:
        # The legacy order recorder verifies a complete structured trace via order_checks,
        # without emitting any named browser checks. Keep only its derived references.
        require(order_ids and result.get("derived") == order_ids, "Empty successful record")
    result["count"] = len(observations)
    result["digest"] = sha256(encode(observations).encode()).hexdigest()
    return result


def reduce_rows(scope, rows, versions):
    require(scope in SCOPES, "Unknown comparison scope")
    seen = set()
    for row in rows:
        engine = row["engine"]
        name = row["name"]
        key = (name, engine)
        require(engine in ENGINES and key not in seen, "Duplicate input or unknown engine")
        seen.add(key)
        order_ids = None
        if scope == "archived":
            if name == f"pair_probe-{row['backend']}-{engine}":
                order_ids = sorted([*ORDER, "W09-117"] if engine == "chromium" else ORDER)
                require(row["expectedW"] == order_ids, "Unexpected order labels")
            groups = {k for k, v in GROUPS.items() if v == row["backend"]}
            require(groups and groups == set(row) & set(GROUPS), "Incomplete archive comparison")
        else:
            groups = set(row) & set(GROUPS)
            require(
                groups == set(GROUPS)
                or (
                    scope == "standard"
                    and groups == {"A"}
                    and name in {"report-early-end-default", "report-early-end-narrow"}
                ),
                "Incomplete service comparison",
            )
        record = dict(scope=scope, name=name, engine=engine)
        for k in ("references", "expectedW"):
            if k in row:
                record[k] = row[k]
        for g in sorted(groups):
            entry = row[g]
            if entry["status"] == "pass":
                require(scope == "archived" and entry["w"] == row["expectedW"], "Wrong archive references")
            elif entry["status"] == "observed":
                require(scope != "archived", "Unverified archive")
            record[g] = compact(entry, order_ids=order_ids)
            if record[g]["status"] != "failed":
                version = entry.get("version", entry.get("browserVersion"))
                require(version and versions.setdefault(engine, version) == version, "Mixed engines")
        yield record


def summary(rows):
    result = {}
    for scope in SCOPES:
        subset = [r for r in rows if r["scope"] == scope]
        result[scope] = data = {}
        for g in GROUPS:
            entries = [r[g] for r in subset if g in r]
            data[g] = Counter(e["status"] for e in entries)
        for a, b in ("AB", "CD"):
            data[a + b] = Counter(
                "/".join(r.get(k, {}).get("status", "absent") for k in [a, b])
                for r in subset
                if a in r or b in r
            )
    return result


def coverage(rows):
    result = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for n, row in enumerate(rows, 2):
        for g in GROUPS:
            if g not in row:
                continue
            e = row[g]
            if e["status"] == "failed":
                # Service stage labels refer to the last checkpoint reached, not a failing W.
                for key in row.get("expectedW", []) if row["scope"] == "archived" else ():
                    result[key][g]["failed"].append(n)
                continue
            for kind in ("direct", "negativeSuffix", "derived"):
                for key in e.get(kind, []):
                    field = "withGap" if kind == "direct" and e["status"] == "gap" else kind
                    result[key][g][field].append(n)
    return result


def build(config, *, services_only=False):
    paths = json.loads(config.read_text())
    require(set(paths) == set(GROUPS), "Expected A through D")
    folders = {}
    scopes = SCOPES[1:] if services_only else SCOPES
    for g, files in paths.items():
        expected = set(scopes) | ({"binary"} if g in "CD" else set())
        require(set(files) == expected, "Missing inputs")
        folders[g] = {key: (config.parent / file).resolve(strict=True) for key, file in files.items()}
    require(
        len({files[k] for files in folders.values() for k in scopes}) == 4 * len(scopes),
        "Duplicate service paths",
    )
    versions = {}
    if services_only:
        assets = {g: resources(f["standard"].parent.parent / "frontend/dist") for g, f in folders.items()}
        rows = []
    else:
        archives = {k: f["archived"] for k, f in folders.items()}
        past, assets = compare(references(), archives, sources=True)
        rows = list(reduce_rows("archived", past, versions))
    require(assets["A"] == assets["C"] and assets["B"] == assets["D"], "Mismatched frontend builds")
    for suite in SCOPES[1:]:
        runs = {}
        for g, f in folders.items():
            runs[g] = review(
                g, f[suite], f.get("binary"), supplement=suite == "supplement", retention=suite == "retention"
            )
            require(all(runs[g][0][k] == v for k, v in assets[g].items()), "Changed frontend")
        rows.extend(reduce_rows(suite, combine(runs), versions))
    require(set(versions) == set(ENGINES), "Missing engine")
    binaries = {g: sha256(folders[g]["binary"].read_bytes()).hexdigest() for g in "CD"}
    require(len(rows) == (0 if services_only else 4839) + 234 + 306 + 12, "Review changed scenario counts")
    rows.sort(key=lambda r: (SCOPES.index(r["scope"]), r["name"], r["engine"]))
    totals = summary(rows)
    return dict(
        versions=versions, assets=assets, binaries=binaries, summary={k: totals[k] for k in scopes}
    ), rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--services-only", action="store_true")
    args = parser.parse_args()
    head, rows = build(args.config, services_only=args.services_only)
    print(encode(head))
    for row in rows:
        print(encode(row))


if __name__ == "__main__":
    main()
