"""Find exact assertion bodies in the same tests after lines move.

The old 44-row manifest stays at its original coordinates. Only the live
browser runner receives relocated coordinates. Neither mapping awards a pass.
"""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from fe11_baseline import BASE, require

SITES = Path(__file__).with_name("fe11_delta_sites.json")
SITES_SHA256 = "f8ec88dba62364e6c8ca8a51fbf3367cfffca7ee341f8246af4eaa5c7b0020a3"
PLAN = "frontend/tests/workspace/task-progress.mjs"
# Reviewed changes in the same named task-progress tests. W19-002 now
# reopens once more after resizing. W19-001 displays historical progress,
# still without controls for the unresumed thread. Keep the old signatures.
REVISED = {
    228: "c1111b51a9510bde8d5df39f6bb3cf314897769dca95a052cff37436aea729fa",
    646: "fd2ae9068095d17b98110427d346b54d11d1e86bf9d60f9d7f608f6f6c293fd1",
    647: "6f999435330509218c4d26d4d4bd8b504888f51c84888c7e65703cbef6e5d231",
}


def assertion(lines, i):
    """Read a complete Prettier-formatted assertion, including a multiline expected value."""
    line = lines[i]
    if not line.endswith(("(", "[")):
        return [line]
    indent = line[: len(line) - len(line.lstrip())]
    for end in range(i + 1, len(lines)):
        if lines[end] in (indent + ")", indent + "])"):
            return lines[i : end + 1]
    raise ValueError(f"Unterminated assertion at {i + 1}")


def signatures(lines):
    grouped = defaultdict(list)
    title = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith("test("):
            title = line.strip()
        if title and re.match(r"\s*(?:for \([^)]+\) )?assert\.\w+\(", line):
            expression = "\n".join(assertion(lines, i)).strip()
            grouped[title, expression].append(i)
    result = {}
    for (title, expression), sites in grouped.items():
        for i in sites:
            # Repeated expressions in the same test also require their own context.
            context = []
            if len(sites) > 1:
                context = [s.strip() for s in lines[:i] if s.strip() and not s.strip().startswith("//")][-2:]
            payload = "\n".join((title, *context, expression)).encode()
            result[i + 1] = sha256(payload).hexdigest()
    return result


def original_sites():
    def source(path):
        return subprocess.check_output(["git", "show", BASE + ":" + path]).decode().splitlines()

    selected = defaultdict(set)
    for row in map(json.loads, source("docs/progress/frontend-delta.jsonl")):
        for ref in row["checks"]:
            path, line = ref.rsplit(":", 1)
            selected[path].add(int(line))
    for path, numbers in sorted(selected.items()):
        sites = signatures(source(path))
        yield path, {str(n): sites[n] for n in sorted(numbers)}


def locate(sites, lines, path):
    found = defaultdict(list)
    for n, signature in signatures(lines).items():
        found[signature].append(n)
    result = {}
    for old, signature in sites.items():
        if path == PLAN and int(old) in REVISED:
            signature = REVISED[int(old)]
        positions = found[signature]
        require(len(positions) == 1, f"Review moved or ambiguous assertion {path}:{old}")
        result[f"{path}:{old}"] = f"{path}:{positions[0]}"
    require(len(result) == len(set(result.values())), f"Duplicate assertions in {path}")
    return result


def live_checks(root, cases):
    original = {ref for entry in cases.values() for ref in entry["checks"]}
    locations = {}
    manifest = SITES.read_bytes()
    require(sha256(manifest).hexdigest() == SITES_SHA256, "Archived assertion index changed")
    for path, sites in json.loads(manifest).items():
        require(path.startswith("frontend/tests/") and ".." not in Path(path).parts, path)
        locations.update(locate(sites, (root / path).read_text().splitlines(), path))
    require(locations.keys() == original, "Original assertion set changed")
    return locations


if __name__ == "__main__":
    print(json.dumps(dict(original_sites()), indent=2))
