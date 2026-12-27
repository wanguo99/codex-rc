"""Assemble or compare immutable inputs, the exclusion log and all reading views."""

from collections import Counter
import re

from book import api_rows, finalized, prepared, reachable, records
from contracts import DOMAINS, mappings, read, require
from ledger import dumps, inspect, partition, replay
import pages
import observations
import proof
import revision
import menu
from snapshot import BOOK, check_area


def jsonlines(rows):
    return "".join(dumps(r) + "\n" for r in rows)


def anchors(markdown):
    headings = {
        line.lstrip("# ").lower().replace(" ", "-") for line in markdown.splitlines() if line.startswith("#")
    }
    ids = re.findall(r'<a id="([^"]+)"></a>', markdown)
    require(len(ids) == len(set(ids)), "Repeated Markdown anchor")
    return headings | set(ids)


def check_links(outputs):
    labels = {k: anchors(v) for k, v in outputs.items() if k.endswith(".md")}
    for key in labels:
        content = outputs[key]
        require(content.startswith("# ") and content.count("\n# ") == 0, key)
        for target in set(re.findall(r"\]\(([^)]+)\)", content)):
            name, _, fragment = target.partition("#")
            destination = ((BOOK / key).parent / name).resolve() if name else BOOK / key
            if not destination.is_relative_to(BOOK):
                require(
                    not fragment
                    and destination in {BOOK.parent / "api-v2.json", BOOK.parent / "events-v2.json"}
                    and destination.is_file(),
                    (key, target),
                )
                continue
            sub = destination.relative_to(BOOK).as_posix()
            require(sub in outputs or (sub in ("tools", "tests") and destination.is_dir()), (key, target))
            require(not fragment or fragment in labels[sub], (key, target))


def documents(entries, ledger, blocks, scan, evidence, summary, api):
    controls = records(BOOK / observations.OUTPUT)
    measured = observations.validate(scan, controls, {e["id"]: e for e in entries})
    changes = revision.compare(entries, api)
    changes_by_file = revision.compare_lines(ledger, api)
    files = {
        "changes.md": revision.page(entries, changes, changes_by_file),
        "menu.md": menu.page(entries),
        "changed-files.jsonl": jsonlines(changes_by_file),
        "changes.jsonl": jsonlines(changes),
        observations.OUTPUT: jsonlines(controls),
        "entries.jsonl": jsonlines(entries),
        "source-ledger.jsonl": jsonlines(ledger),
        "api-index.jsonl": jsonlines(api),
        "test-evidence.jsonl": jsonlines(evidence),
        "README.md": pages.home(entries, blocks, scan, summary, api, revision.UPSTREAM),
        "verification.md": pages.verification_page(entries, summary, api, measured),
        "api-mapping.md": pages.api_page(api),
        "sources.md": pages.source_page(blocks),
        "checks.md": pages.checks_page(summary),
        "residuals.md": pages.residuals_page(entries, blocks, scan, api),
    }
    for key in DOMAINS:
        files[f"domains/{key}.md"] = pages.domain_page(
            key, [e for e in entries if e["id"].startswith(key + "-")]
        )
    check_links(files)
    return files


def materialize(outputs, folder, write):
    for key, content in outputs.items():
        file = folder / key
        require(file.resolve() == file and (not file.exists() or file.stat().st_nlink == 1), file)
        raw = content.encode()
        if write:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
        else:
            require(file.is_file() and file.read_bytes() == raw, ("Stale inventory output", key))
    expected = {f for f in outputs if f.startswith("domains/")}
    require(
        expected == {"domains/" + p.name for p in (folder / "domains").glob("*.md")},
        "Unexpected domain pages",
    )


def verify_replay(lab, result, blocks):
    area = lab / result["area"]
    expected = {}
    for path, block in blocks.items():
        for cut in block["cuts"]:
            k = path, cut["start"], cut["end"]
            expected[k] = (
                cut["sha256"],
                cut["group"],
                cut.get("refs", []),
                block["groups"][cut["group"]]["domains"],
            )
    require(
        result["removed"] == len(expected) and result["files"] == len(blocks) and result["remaining"] == 0,
        result,
    )
    for row in records(area / "removed.jsonl"):
        key = row["file"], row["start"], row["end"]
        current = (row["sha256"], row["group"], row["refs"], row["domains"])
        require(expected.pop(key, None) == current, ("Mismatch in actual removal log", key))
    require(
        not expected and not any(p.is_file() for p in (area / "frontend").rglob("*")), "Incomplete removal"
    )
    check_area(lab)


def execute(action, lab, *, draft=None):
    original = lab / "original"
    scan = read(lab / "scan.json")
    reachable(scan)
    links = mappings(original, scan["catalog"])
    require(draft is None or action == "capture", "Only capture can use a pending inventory")
    rows = prepared(original, scan, records(draft or BOOK / "entries.jsonl"), links)
    if action == "capture":
        results = proof.collect(lab, rows, links)
    else:
        results = records(BOOK / "test-evidence.jsonl")
    summary = proof.verify(original, rows, links, results)
    summary["supplements"] = proof.supplements(scan, summary)
    entries = finalized(rows, summary)
    ledger, gaps = partition(original, scan, entries, links)
    api = api_rows(original, scan, entries, links, summary)
    blocks = inspect(ledger, original)
    require(not gaps, "Unassigned sites")
    outputs = documents(entries, ledger, blocks, scan, results, summary, api)
    materialize(outputs, BOOK, action in ("capture", "render"))
    if action == "compare":
        recorded = proof.collect(lab, entries, links)
        latest = proof.verify(original, entries, links, recorded)
        finalized(rows, latest)
        proof.supplements(scan, latest)
        proof.ensure_repeated(summary, latest)
        print("Fresh run verified", len(recorded))
    if action == "replay":
        # No mutation until all published ranges and references match the recomputation.
        result = replay(lab, ledger, fresh=True)
        verify_replay(lab, result, blocks)
        print(dumps(result))
    print(
        dumps(
            dict(
                entries=len(entries),
                files=len(blocks),
                api=len(api),
                checks=len(summary["checks"]),
                status=Counter(e["verification"]["status"] for e in entries),
                ledger=Counter(r["record"] for r in ledger),
            )
        )
    )
