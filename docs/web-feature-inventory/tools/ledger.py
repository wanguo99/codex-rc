"""Inventory scope, code partitions and physical replay on a disposable copy."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

from contracts import DOMAINS, TOOLS, lines, require, short_names, validate_ref
from snapshot import manifest
from linkage import resolve_requests

CATEGORIES = {
    "product": "运行实现",
    "style": "公共样式",
    "asset": "静态资源",
    "generated": "生成契约",
    "license": "许可声明",
    "test": "回归测试",
    "fixture": "隔离夹具",
    "tool": "构建工具",
    "config": "工程配置",
}
HOOKS = set(
    "watch watchEffect onMounted onBeforeUnmount addEventListener addListener setInterval setTimeout "
    "requestAnimationFrame ResizeObserver MutationObserver IntersectionObserver matchMedia dom-handler "
    "Worker WebSocket lazy network browser-lock html-control onScopeDispose onUnmounted queueMicrotask "
    "BroadcastChannel createElement createApp onData onBinary onResize onPaste removeEventListener removeListener".split()
)


def digest(data):
    return sha256(data).hexdigest()


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def pieces(data, path):
    return [data] if path.endswith(".png") else data.splitlines(keepends=True)


def ownership(catalog):
    aliases = short_names(catalog)
    files = {}
    current = None
    for line in lines(TOOLS / "ownership.txt"):
        name, scope, label = line.split(" ", 2)
        domains = [f"W{int(n):02d}" for n in scope.split(",")] if scope != "-" else []
        require(len(label) >= 4 and set(domains) <= DOMAINS.keys(), line)
        if name.startswith("+"):
            start = int(name[1:])
            require(start > current["groups"][-1][0], line)
        else:
            kind, sep, short = name.partition("*")
            if not sep:
                kind, short = "product", name
            path = "frontend/" + short if short in catalog else aliases.get(short)
            require(path and path not in files and kind in CATEGORIES, line)
            files[path] = current = {"kind": kind, "groups": []}
            start = 1
        require(domains or current["kind"] not in ("product", "style"), line)
        current["groups"].append((start, domains, label))
    return files


def bindings(original, entries, links):
    refs = defaultdict(lambda: defaultdict(set))
    evidence = defaultdict(lambda: defaultdict(set))
    related = defaultdict(set)
    for e in entries:
        key = e["id"]
        related[key[:3]].add(key)
        for ref in e["sources"]:
            path, a, b = validate_ref(original, ref)
            for i in range(a, b + 1):
                refs[path][i].add(key)
        for ref in e["checks"]:
            if ref.startswith("frontend/"):
                path, a, b = validate_ref(original, ref)
                for i in range(a, b + 1):
                    evidence[path][i].add(key)
    return refs, evidence, related


def covered(mapping, a, b):
    return sorted({key for line in range(a, b + 1) for key in mapping.get(line, ())})


def site_gaps(original, entries, catalog):
    # Demand a reference to the actual opening tag, never just its container or script.
    explicit = defaultdict(lambda: defaultdict(set))
    for e in entries:
        for ref in e["sources"]:
            path, a, b = validate_ref(original, ref)
            for i in range(a, b + 1):
                explicit[path][i].add(e["id"])
    for name, info in catalog.items():
        path = "frontend/" + name
        for a, b, kind, label, actions in info["hits"]:
            if not explicit[path].get(a):
                yield path, a, b, kind, label, actions


GUARDS = {"v-if", "v-else-if", "v-else", "v-show", "v-for", "branch"}
SUPPORT = {"v-bind", "v-slot", "v-html", "v-chart", "function", "callback", "@media", "@container"}
ACTIONS = {"v-on", "v-model"}
AUTOMATIC = HOOKS | {"signal"}


def refinements(catalog):
    aliases = short_names(catalog)
    mapping = {}
    for text in lines(TOOLS / "bindings.txt"):
        site, prefix, *keys = text.split()
        stem, pos = site.rsplit(":", 1)
        index = aliases[stem], int(pos), prefix
        require(keys and index not in mapping and keys == sorted(set(keys)), text)
        mapping[index] = keys
    return mapping


def anchors(path, item, direct, rules, partial):
    # These lists index individual syntax nodes, not just the opening tag.
    # Different directives can share a line. Explicit rules split independent
    # actions on the same line, while a v-model and its @change may be coupled.
    result = {"bindings": [], "automatic": [], "guards": [], "support": [], "platform": []}
    for a, b, kind, label in item["nodes"]:
        if kind not in ACTIONS | AUTOMATIC | GUARDS | SUPPORT | {"browser-operation"}:
            continue
        owners = covered(direct, a, b)
        if kind in ACTIONS:
            index = "bindings"
            key = (path, a, label.split("=", 1)[0])
            require(key in rules, ("Missing directive mapping", key))
            precise = rules.pop(key)
            if not partial:
                require(set(precise) <= set(owners), ("Directive owners", key, precise, owners))
            owners = sorted(set(precise) & set(owners))
        elif kind == "browser-operation":
            index = "platform"
            owners = sorted(direct.get(a, ()))
        elif kind in AUTOMATIC:
            index = "automatic"
        elif kind in GUARDS:
            index = "guards"
        else:
            index = "support"
        if not partial:
            require(owners, ("Unassigned syntax node", path, a, b, kind, label))
        row = [a, b, kind, owners]
        if index in {"bindings", "platform"}:
            row.append(label)
        result[index].append(row)
    return result


def partition(original, scan, entries, links, *, partial=False):
    cat = scan["catalog"]
    objects = {k: v for k, v in manifest().items() if k.startswith("frontend/")}
    require(objects.keys() == {"frontend/" + p for p in cat} and len(cat) == 326, "File set changed")
    owners = ownership(cat)
    refs, tests, domain_ids = bindings(original, entries, links)
    gaps = list(site_gaps(original, entries, cat))
    if not partial:
        require(objects.keys() == owners.keys(), sorted(objects.keys() ^ owners.keys()))
        require(not gaps, ("Unassigned template sites", gaps[:15]))
    users = defaultdict(set)
    for name, item in cat.items():
        for target in item["imports"]:
            users[target].add("frontend/" + name)
    records = []
    rules = refinements(cat)
    expressions = resolve_requests(original, cat, links)
    support_notes = {}
    for raw in lines(TOOLS / "support.txt"):
        ref, note = raw.split(" ", 1)
        require(ref not in support_notes and note.strip(), ref)
        support_notes[ref] = note
    test_notes = {}
    for raw in lines(TOOLS / "test-notes.txt"):
        ref, note = raw.split(" ", 1)
        require(ref not in test_notes and note.strip(), ref)
        test_notes[ref] = note
    for name, item in sorted(cat.items()):
        path = "frontend/" + name
        if path not in owners:
            continue
        desc = owners[path]
        data = (original / path).read_bytes()
        parts = pieces(data, path)
        total = len(parts)
        require(total > 0 and desc["groups"][-1][0] <= total, path)
        direct = refs.get(path) or tests.get(path) or {}
        fileids = covered(direct, 1, total)
        groups = desc["groups"]
        domains = sorted({d for _, group, _ in groups for d in group} | {k[:3] for k in fileids})
        sites = []
        for a, b, kind, label, actions in item["hits"]:
            sites.append([a, b, kind, label, actions, covered(direct, a, b)])
        points = anchors(path, item, direct, rules, partial) if desc["kind"] in {"product", "style"} else {}
        if path in expressions:
            points["requests"] = expressions[path]
        if desc["kind"] == "generated":
            points["contracts"] = item["units"]
        if desc["kind"] in {"test", "fixture"}:
            declarations = []
            for a, b, k, _ in item["nodes"]:
                if k != "test":
                    continue
                ref = f"{path}:{a}-{b}"
                related = covered(direct, a, b)
                reason = test_notes.pop(ref, "")
                if not partial:
                    require(related or reason, ("Test with no reviewed reference or rationale", ref))
                declarations.append([a, b, related, reason])
            points["declarations"] = declarations
        records.append(
            dict(
                record="file",
                file=path,
                blob=objects[path],
                sha256=digest(data),
                bytes=len(data),
                lines=total,
                kind=desc["kind"],
                domains=domains,
                uses=["frontend/" + p for p in item["imports"]],
                usedBy=sorted(users[name]),
                sites=sites,
                **points,
                counts=dict(sorted(Counter(n[2] for n in item["nodes"]).items())),
            )
        )
        # Manual groups delimit responsibilities. Finer cuts use declaration, listener, template,
        # CSS and direct entry coordinates. The raw file is never formatted or re-encoded.
        boundaries = {1, total + 1}
        tags = defaultdict(set)
        for a, b, kind, label in item["units"]:
            boundaries.update((a, b + 1))
            tags[a].add(kind)
        for a, b, kind, label in item["nodes"]:
            if kind in AUTOMATIC | ACTIONS or kind == "style" or kind.startswith("@"):
                boundaries.update((a, b + 1))
                tags[a].add(kind)
        for a, b, kind, *_ in item["hits"]:
            boundaries.update((a, b + 1))
            tags[a].add(kind)
        for a, ids in direct.items():
            if direct.get(a - 1) != ids:
                boundaries.add(a)
            if direct.get(a + 1) != ids:
                boundaries.add(a + 1)
        for i, (start, scope, why) in enumerate(groups):
            stop = groups[i + 1][0] if i + 1 < len(groups) else total + 1
            ids = covered(direct, start, stop - 1)
            area = sorted(set(scope) | {k[:3] for k in ids})
            if not partial:
                require(all(domain_ids[d] for d in area), f"Missing owner at {path}:{start}")
            group_row = dict(
                record="group", file=path, start=start, end=stop - 1, domains=area, reason=why, refs=ids
            )
            if not ids and desc["kind"] in {"product", "style"}:
                ref = f"{path}:{start}-{stop - 1}"
                if not partial:
                    require(ref in support_notes, ("Missing support rationale", ref))
                group_row["supportReason"] = support_notes.pop(ref, "")
            records.append(group_row)
            cuts = sorted({start, stop} | {n for n in boundaries if start < n < stop})
            for a, b in zip(cuts, cuts[1:]):
                raw = b"".join(parts[a - 1 : b - 1])
                own = covered(direct, a, b - 1)
                block = dict(
                    record="remove",
                    file=path,
                    start=a,
                    end=b - 1,
                    group=start,
                    bytes=len(raw),
                    sha256=digest(raw),
                )
                if own:
                    block["refs"] = own
                if tags[a]:
                    block["tags"] = sorted(tags[a])
                records.append(block)
    if not partial:
        require(not rules, ("Unresolved event selectors", rules))
        require(not test_notes, ("Stale helper or fixture notes", test_notes))
        require(not support_notes, ("Unexpected support rationale", sorted(support_notes)))
    return records, gaps


def inspect(records, original, *, partial=False):
    """Independent interval, contents and original blob verification before any write."""
    objects = {k: v for k, v in manifest().items() if k.startswith("frontend/")}
    blocks = {}
    current = group = None
    parts = []
    next_line = 1
    group_end = 0
    for row in records:
        path = row["file"]
        kind = row["record"]
        if kind == "file":
            if current:
                require(next_line == len(parts) + 1 and group_end == len(parts), current)
            require(path in objects and path not in blocks and row["blob"] == objects[path], path)
            data = (original / path).read_bytes()
            parts = pieces(data, path)
            require(
                row["sha256"] == digest(data) and row["bytes"] == len(data) and len(parts) == row["lines"],
                path,
            )
            current = path
            blocks[path] = dict(file=row, cuts=[], groups={})
            next_line, group_end, group = 1, 0, None
            continue
        a, b = row["start"], row["end"]
        require(path == current and a == next_line and a <= b <= len(parts), (path, a, b, next_line))
        if kind == "group":
            require(a == group_end + 1 and row["reason"].strip(), (path, a))
            group, group_end = a, b
            blocks[path]["groups"][a] = row
            continue
        require(kind == "remove" and group == row["group"] and b <= group_end, (path, a))
        raw = b"".join(parts[a - 1 : b])
        require(len(raw) == row["bytes"] and digest(raw) == row["sha256"], (path, a, b))
        blocks[path]["cuts"].append(row)
        next_line = b + 1
    require(current and next_line == group_end + 1 == len(parts) + 1, "Incomplete final range")
    require(partial or blocks.keys() == objects.keys(), "Unclassified files")
    return blocks


def replay(lab, records, *, closed=None, fresh=False, gaps=()):
    """Replay signed-off ranges. Inputs must already have passed validation against the book."""
    original = lab / "original"
    partial = closed is not None
    blocks = inspect(records, original, partial=partial)
    all_files = {p for p in manifest() if p.startswith("frontend/")}
    if fresh:
        work = Path(tempfile.mkdtemp(dir=lab, prefix="replay."))
        shutil.copytree(original / "frontend", work / "frontend")
    else:
        work = lab / "remaining"
    # Never open anything outside this copy for writing. Reject hard links, directory aliases,
    # hand changes and foreign files before touching *any* bytes.
    require(
        lab.resolve() == lab
        and work.parent == lab
        and work.resolve() == work
        and (work / "frontend").resolve() == work / "frontend",
        "Invalid replay area",
    )
    log = work / "removed.jsonl"
    require(not log.is_symlink() and (not log.exists() or log.stat().st_nlink == 1), "Bad removal log")
    seen = {}
    if log.exists():
        for raw in log.read_text().splitlines():
            row = json.loads(raw)
            key = (row["file"], row["start"], row["end"])
            require(key not in seen and key[0] in all_files, key)
            seen[key] = row["sha256"]
    done = set()
    for p in sorted({k[0] for k in seen}):
        require(p in blocks, (p, "Partial copy has unknown records"))
        cuts = blocks[p]["cuts"]
        for c in cuts:
            key = (p, c["start"], c["end"])
            require(seen.pop(key, None) == c["sha256"], ("Incomplete prior file", key))
        done.add(p)
    require(not seen, "Unexpected previous removal records")
    present = set()
    for f in (work / "frontend").rglob("*"):
        require(not f.is_symlink(), f)
        if f.is_dir():
            continue
        require(f.is_file() and f.stat().st_nlink == 1, f)
        p = f.relative_to(work).as_posix()
        require(p in all_files and f.read_bytes() == (original / p).read_bytes(), ("Changed copy", p))
        present.add(p)
    require(present == all_files - done, "Unexpected state of disposable copy")
    ineligible = {g[0] for g in gaps}
    unblock = set(DOMAINS if closed is None else closed)
    eligible = {
        p
        for p, b in blocks.items()
        if p not in ineligible
        and set(b["file"]["domains"]) <= unblock
        and (not partial or b["file"]["kind"] == "product")
    }
    # All referencing domains have signed off before a file is eligible. In the file,
    # remove directly referenced code in feature order, then shared declarations and support.
    removed = 0
    flags = os.O_APPEND | os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    with os.fdopen(os.open(log, flags, 0o600), "a") as audit:
        for p in sorted(eligible - done):
            target = work / p
            original_parts = pieces((original / p).read_bytes(), p)
            groups = blocks[p]["groups"]

            def order(c):
                ids = c.get("refs", [])
                return (not ids, ids[-1] if ids else "", -c["start"])

            with os.fdopen(os.open(target, os.O_RDWR | os.O_NOFOLLOW), "r+b") as stream:
                require(os.fstat(stream.fileno()).st_nlink == 1, p)
                for c in sorted(blocks[p]["cuts"], key=order):
                    i, j = c["start"] - 1, c["end"]
                    pos = sum(map(len, original_parts[:i]))
                    stream.seek(pos)
                    chunk = stream.read(c["bytes"])
                    require(
                        digest(chunk) == c["sha256"] and chunk == b"".join(original_parts[i:j]), (p, i, j)
                    )
                    tail = stream.read()
                    stream.seek(pos)
                    stream.write(tail)
                    stream.truncate()
                    stream.flush()
                    original_parts[i:j] = [b""] * (j - i)
                    audit.write(
                        dumps(
                            dict(
                                file=p,
                                start=i + 1,
                                end=j,
                                sha256=c["sha256"],
                                group=c["group"],
                                refs=c.get("refs", []),
                                domains=groups[c["group"]]["domains"],
                            )
                        )
                        + "\n"
                    )
                    removed += 1
                require(os.fstat(stream.fileno()).st_size == 0 and not any(original_parts), p)
            target.unlink()
            audit.flush()
    left = {f.relative_to(work).as_posix() for f in (work / "frontend").rglob("*") if f.is_file()}
    require(left == all_files - (eligible | done), "Unexpected residual files")
    require(partial or not left, sorted(left))
    return dict(area=work.name, removed=removed, files=len(eligible - done), remaining=len(left))
