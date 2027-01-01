"""F24-099/161. Pure checks for one stock portable transition, without recovery inputs.

The caller authenticates the previous export and the clean build receipt. Keep
the existing bounded gzip/Brotli audit in prepare(). Pass verify_staged the
same previous tree minus only the optional encodings rejected by that audit.
All supplied eligible representations must survive byte for byte.
"""

from dataclasses import dataclass
import hashlib
import json
import re

INDEX = "index.html"
MANIFEST = "portable-release.json"
ASSETS = "assets/"
LIMIT = 3
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PATH = re.compile(r"(?:[\w-]+/)*[\w-]+(?:\.[\w-]+)*", re.ASCII)
_NAME = re.compile(r"[\w-]+(?:\.[\w-]+)*-[\w-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)", re.ASCII)
_FIELDS = {
    "format",
    "commit",
    "previousCommit",
    "previousIndexSha256",
    "currentIndexSha256",
    "retained",
    "assetHistory",
    "shared",
}
Tree = dict[str, bytes]
History = tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class HistoryPlan:
    """Names are basenames as in portable-release.json. Generations are newest first."""

    previous_active: frozenset[str]
    current: frozenset[str]
    shared: tuple[str, ...]
    retained: tuple[str, ...]
    history: History
    evicted: frozenset[str]
    reusable: bool

    @property
    def immutable(self) -> frozenset[str]:
        return self.current.union(self.retained)

    @property
    def origins(self) -> dict[str, str]:
        """The two manifest groups, keyed by dist path for the inventory check."""
        return {ASSETS + n: "shared" for n in self.shared} | {ASSETS + n: "retained" for n in self.retained}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _commit(value):
    return isinstance(value, str) and _COMMIT.fullmatch(value) is not None


def _stamp(commit):
    return f'<meta name="codex-rc-build" content="{commit}">\n</head>'.encode("ascii")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "Duplicate manifest key")
    return obj


# On the stock ASCII filename alphabet, localeCompare('en') orders punctuation
# before digits and compares case only after the entire primary key matches.
_PUNCTUATION = str.maketrans("_-.", "\x01\x02\x03")


def _english(name):
    return name.lower().translate(_PUNCTUATION), name.swapcase()


def _inventory(files: Tree) -> frozenset[str]:
    _require(isinstance(files, dict) and INDEX in files, "Missing workbench index")
    names = set()
    for path, data in files.items():
        _require(isinstance(path, str) and _PATH.fullmatch(path), "Invalid workbench path")
        _require(type(data) is bytes and data, "Invalid workbench bytes")
        if path.startswith(ASSETS) and _NAME.fullmatch(path.removeprefix(ASSETS)):
            names.add(path.removeprefix(ASSETS))
    files[INDEX].decode("utf-8")
    _require(names, "Missing immutable assets")
    for path in files:
        if path.endswith((".gz", ".br")):
            plain = path[:-3]
            _require(
                plain.startswith(ASSETS)
                and plain.removeprefix(ASSETS) in names
                and plain.endswith((".js", ".css")),
                "Orphan or ineligible encoding",
            )
    return frozenset(names)


def _records(files, names):
    rows = []
    for name in names:
        data = files[ASSETS + name]
        rows.append({"name": name, "bytes": len(data), "sha256": _sha(data)})
    return rows


def _group(files, names, rows):
    _require(isinstance(rows, list), "Invalid asset group")
    seen = set()
    for row in rows:
        _require(
            isinstance(row, dict)
            and isinstance(row.get("name"), str)
            and row["name"] in names
            and type(row.get("bytes")) is int,
            "Invalid immutable record",
        )
        seen.add(row["name"])
    _require(len(rows) == len(seen), "Duplicate immutable record")
    _require(rows == _records(files, sorted(seen, key=_english)), "Wrong immutable record or order")
    return seen


def _prior(files: Tree, names: frozenset[str], commit: str) -> tuple[frozenset[str], History]:
    index = files[INDEX]
    if MANIFEST not in files:
        _require(b"codex-rc-build" not in index.lower(), "Previous marker without manifest")
        return names, ()

    try:
        report = json.loads(files[MANIFEST].decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Invalid previous manifest") from exc
    _require(isinstance(report, dict) and report.keys() == _FIELDS, "Unexpected manifest fields")
    _require(
        type(report["format"]) is int
        and report["format"] == 1
        and report["commit"] == commit
        and _commit(report["previousCommit"])
        and report["previousCommit"] != commit
        and isinstance(report["previousIndexSha256"], str)
        and _SHA256.fullmatch(report["previousIndexSha256"])
        and report["currentIndexSha256"] == _sha(index),
        "Previous release identity mismatch",
    )
    _require(
        index.count(_stamp(commit)) == index.lower().count(b"codex-rc-build") == index.count(b"</head>") == 1,
        "Invalid previous build marker",
    )

    shared = _group(files, names, report["shared"])
    retained = _group(files, names, report["retained"])
    active = names.difference(retained)
    _require(active and shared <= active, "Missing active assets or overlapping manifest groups")
    groups = report["assetHistory"]
    _require(isinstance(groups, list) and len(groups) <= LIMIT, "Invalid history length")
    history = []
    covered = set()
    for group in groups:
        _require(
            isinstance(group, list) and group and all(isinstance(n, str) and n in names for n in group),
            "Unknown history member or empty generation",
        )
        # JS Array.sort() on ASCII names is distinct from the record collation.
        _require(sorted(set(group)) == group, "Unsorted or duplicate history member")
        generation = tuple(group)
        _require(generation not in history and set(group) != active, "Duplicate or active generation")
        history.append(generation)
        covered.update(group)
    _require(covered - active == retained, "Retained assets outside history")
    # An immediate backend-only predecessor equals active and is elided from
    # history. Older generations can overlap active without being shared.
    _require(
        shared == active or (history and shared == active.intersection(history[0])),
        "Inconsistent immediate shared assets",
    )
    return active, tuple(history)


def generations(files: Tree, commit: str) -> History:
    """Read and validate a release's self-description, independently of provenance."""
    _require(_commit(commit), "Invalid Web revision")
    return _prior(files, _inventory(files), commit)[1]


def verify_previous_index(previous: Tree, previous_commit: str, expected_sha256: str) -> str:
    """Bind a trusted pre-stamp or exact receipt to an authenticated export.

    Return the actual index digest. Only the original, unique insertion may
    separate it from a clean receipt. Staging always binds the actual digest.
    """
    _require(_commit(previous_commit), "Invalid previous commit")
    _require(isinstance(expected_sha256, str) and _SHA256.fullmatch(expected_sha256), "Invalid index receipt")
    _prior(previous, _inventory(previous), previous_commit)
    index = previous[INDEX]
    actual = _sha(index)
    if actual != expected_sha256:
        _require(
            MANIFEST in previous
            and _sha(index.replace(_stamp(previous_commit), b"</head>")) == expected_sha256,
            "Previous index differs from receipt",
        )
    return actual


def plan_history(previous: Tree, clean: Tree, previous_commit: str, commit: str) -> HistoryPlan:
    """Compute the next immutable inventory from a full export and an unstamped dist."""
    _require(_commit(previous_commit) and _commit(commit) and previous_commit != commit, "Invalid commits")
    old = _inventory(previous)
    active, history = _prior(previous, old, previous_commit)
    current = _inventory(clean)
    index = clean[INDEX]
    _require(
        MANIFEST not in clean and b"codex-rc-build" not in index.lower() and index.count(b"</head>") == 1,
        "Expected a clean, stampable index",
    )
    for name in old & current:
        _require(previous[ASSETS + name] == clean[ASSETS + name], "Immutable asset content differs")

    # Remove the active set before truncation. A restored older generation
    # leaves its former slot available to the next distinct predecessor.
    generations = (tuple(sorted(active)), *history)
    upcoming = tuple(g for g in generations if frozenset(g) != current)[:LIMIT]
    inherited = frozenset().union(*upcoming) - current
    return HistoryPlan(
        previous_active=active,
        current=current,
        shared=tuple(sorted(active & current, key=_english)),
        retained=tuple(sorted(inherited, key=_english)),
        history=upcoming,
        evicted=old - current - inherited,
        reusable=previous == clean,
    )


def verify_staged(
    previous: Tree, clean: Tree, staged: Tree, previous_commit: str, commit: str
) -> HistoryPlan:
    """Return the independently computed plan only for an exact stock result.

    The Rust backend-only shortcut may leave a completely identical clean
    tree unstamped. A stamped previous tree with history never takes that path.
    """
    plan = plan_history(previous, clean, previous_commit, commit)
    _require(_inventory(staged) == plan.immutable, "Unexpected staged immutable inventory")
    if plan.reusable and staged == clean:
        return plan

    expected = clean.copy()
    for name in plan.retained:
        path = ASSETS + name
        expected[path] = previous[path]
        if path.endswith((".css", ".js")):
            for suffix in (".gz", ".br"):
                if path + suffix in previous:
                    expected[path + suffix] = previous[path + suffix]
    expected[INDEX] = clean[INDEX].replace(b"</head>", _stamp(commit))
    report = {
        "format": 1,
        "commit": commit,
        "previousCommit": previous_commit,
        "previousIndexSha256": _sha(previous[INDEX]),
        "currentIndexSha256": _sha(expected[INDEX]),
        "retained": _records(previous, plan.retained),
        "assetHistory": plan.history,
        "shared": _records(previous, plan.shared),
    }
    # The stock writer uses JSON.stringify(report, null, 2) plus one LF.
    # Comparing bytes also catches duplicate keys, reordered arrays and type drift.
    expected[MANIFEST] = (json.dumps(report, indent=2) + "\n").encode("ascii")
    _require(staged.keys() == expected.keys(), "Missing or extra staged files")
    _require(staged[INDEX] == expected[INDEX], "Wrong staged index or marker")
    _require(staged[MANIFEST] == expected[MANIFEST], "Wrong staged manifest")
    _require(staged == expected, "Wrong staged file content")
    return plan
