"""Build an offline reading copy with no server, storage, network calls or extra dependencies."""

import argparse
import json
import os
from pathlib import Path
import tempfile

from contracts import DOMAINS, TOOLS, require
from query import directives
from snapshot import BASE, BOOK, ROOT


def load_rows(name):
    with (BOOK / (name + ".jsonl")).open(encoding="utf-8") as file:
        return [json.loads(raw) for raw in file]


def render():
    entries = load_rows("entries")
    contracts = {row["id"]: row for row in load_rows("api-index")}
    evidence = load_rows("test-evidence")
    updates = load_rows("changes")
    changes = {row["id"]: row for row in updates}
    require(evidence[0]["base"] == BASE, "Unexpected evidence base")
    tests = {row["id"]: row for row in evidence if "id" in row}
    ids = {row["id"] for row in entries}
    require(len(updates) == len(changes) and changes.keys() <= ids, "Invalid update index")
    require(all(v["kind"] in {"new", "revised", "refs"} for v in updates), "Invalid update class")
    require(len(ids) == len(entries), "Duplicate entry")
    bindings = list(directives(None, None))
    for item in bindings:
        require(set(item["refs"]) <= ids, item["source"])
    for row in entries:
        require(row["id"][:3] in DOMAINS, row["id"])
        for field in ("transport", "requires", "examples"):
            require(set(row[field]) <= contracts.keys(), row["id"])
        for field in ("tests", "python"):
            require(set(row["verification"][field]) <= tests.keys(), row["id"])
    changed = {}
    for row in load_rows("changed-files"):
        for side in ("old", "new"):
            for pair in row["hunks"]:
                part = pair[side]
                if not part:
                    continue
                for code in part["refs"]:
                    require(code in ids or code in contracts, ("Missing edit owner", code))
                    coords = changed.setdefault(code, {}).setdefault(row["file"], {"old": [], "new": []})
                    start, end = part["start"], part["end"]
                    coords[side].append(str(start) if start == end else f"{start}–{end}")
    data = json.dumps(
        dict(
            entries=entries,
            api=contracts,
            tests=tests,
            bindings=bindings,
            domains=DOMAINS,
            base=BASE,
            changes=changes,
            edited=changed,
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    # Treat source expressions, free text and test names as data, including literal HTML tags.
    source = (TOOLS / "browse.html").read_text(encoding="utf-8")
    require(source.count("@@BOOK@@") == 1, "Missing data element")
    return source.replace(
        "@@BOOK@@", data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="New .html file. Default is a private temporary page in .local"
    )
    args = parser.parse_args()
    content = render()
    os.umask(0o077)
    if args.output:
        if args.output.suffix.lower() != ".html" or args.output.exists():
            parser.error("Choose a new .html file")
        page = args.output.open("x", encoding="utf-8")
    else:
        directory = ROOT / ".local"
        directory.mkdir(exist_ok=True)
        page = tempfile.NamedTemporaryFile(
            dir=directory, prefix="codex-rc-web-", suffix=".html", encoding="utf-8", mode="w", delete=False
        )
    with page:
        page.write(content)
    print(Path(page.name).resolve())


if __name__ == "__main__":
    main()
