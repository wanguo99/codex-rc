"""对比本地 Git 提交和固定盘点基线，列出需要人工复核的文件、行区间和功能。"""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from functools import cache
import hashlib
import io
import os
import re
import subprocess
import sys

from catalog import FIELDS, load, locations
from common import BASE, DOC, ROOT, WORK, read, require, write_json
from ledger import Ledger, table
from scan import ensure_scan

INVENTORY = ("docs/feature-inventory/", "scripts/feature-inventory/")
DOMAIN = re.compile(r"docs/feature-inventory/domains/(F\d\d)\.psv")
HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
OFFLINE = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_NO_REPLACE_OBJECTS": "1"}


def git(repo, *args):
    # Object-only reads. Do not contact a promisor remote in a partial clone.
    return subprocess.check_output(
        ["git", "--literal-pathspecs", *args],
        cwd=repo,
        env={**os.environ, **OFFLINE},
    )


def commit(repo, ref):
    return git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def tree(repo, ref, *paths):
    files = {}
    for record in git(repo, "ls-tree", "-rz", ref, "--", *paths).split(b"\0"):
        if record:
            header, path = record.split(b"\t", 1)
            mode, _, oid = header.decode().split()
            files[path.decode()] = (mode, oid)
    return files


def changes(repo, before, after, path):
    # With -U0 an insertion after line n is "-n,0". It never replaces line n.
    patch = git(
        repo,
        "diff-tree",
        "-r",
        "--no-commit-id",
        "--no-renames",
        "--no-color",
        "--no-ext-diff",
        "--no-textconv",
        "--ignore-submodules=none",
        "--submodule=short",
        "--diff-algorithm=myers",
        "--unified=0",
        "--inter-hunk-context=0",
        before,
        after,
        "--",
        path,
    )
    return [tuple(int(n or 1) for n in h.groups()) for h in HUNK.finditer(patch)]


def rows(sheets):
    result = {}
    for domain, text in sheets:
        for no, line in enumerate(text.splitlines(), 1):
            row = line.split("|")
            key = row[0]
            require(
                len(row) == len(FIELDS) and re.fullmatch(domain + r"-\d{3,}", key),
                f"{domain}.psv 第 {no} 行格式错误",
            )
            require(key not in result, f"重复功能编号 {key}")
            result[key] = row
    return result


def previous_rows(repo, ref):
    files = tree(repo, ref, "docs/feature-inventory/domains")
    result = rows(
        (match[1], git(repo, "cat-file", "blob", oid).decode())
        for path, (_, oid) in files.items()
        if (match := DOMAIN.fullmatch(path))
    )
    require(result, "选定版本缺少功能清单，不能检查编号连续性")
    return result


def row_pair_digest(before, after):
    """A continuity review applies only to the exact two rows compared."""
    return hashlib.sha256(("\n".join("|".join(r) for r in (before, after)) + "\n").encode()).hexdigest()


def continuity(doc, base):
    path = doc / "updates" / base["main"][:8] / "numbering.psv"
    checked = {}
    if path.is_file():
        for line in read(path).splitlines():
            key, digest, reason = line.split("|")
            require(
                key not in checked
                and re.fullmatch(r"F\d{2}-\d{3,}", key)
                and re.fullmatch(r"[0-9a-f]{64}", digest)
                and len(reason.strip()) >= 12,
                f"编号复核格式有误 {key}",
            )
            checked[key] = (digest, reason)
    return checked


def id_diff(before, after, checks=None):
    """A title move is a review signal. Identical wording alone cannot prove that IDs were reused."""
    modified, suspect, moved, out_of_order, non_append = [], [], [], [], []
    high, last = defaultdict(int), defaultdict(int)
    old_titles, new_titles = defaultdict(set), defaultdict(set)
    for key, row in before.items():
        old_titles[row[1]].add(key)
        high[key[:3]] = max(high[key[:3]], int(key[4:]))
    for key, row in after.items():
        new_titles[row[1]].add(key)
        domain, number = key[:3], int(key[4:])
        if number <= last[domain]:
            out_of_order.append(key)
        last[domain] = number
        if key not in before:
            if number <= high[domain]:
                non_append.append(key)
            continue
        old = before[key]
        if old != row:
            fields = [name for name, a, b in zip(FIELDS, old, row, strict=True) if a != b]
            modified.append({"id": key, "old_title": old[1], "title": row[1], "fields": fields})
            if old[1] != row[1] or (old[2] != row[2] and old[13] != row[13]):
                suspect.append(key)
    for title in sorted(old_titles.keys() & new_titles.keys()):
        old, new = old_titles[title], new_titles[title]
        if old - new and new - old:
            moved.append({"title": title, "from": sorted(old - new), "to": sorted(new - old)})
    deleted = sorted(before.keys() - after.keys())
    accepted = {
        key: checks[key][1]
        for key in suspect
        if checks and key in checks and checks[key][0] == row_pair_digest(before[key], after[key])
    }
    unresolved = [key for key in suspect if key not in accepted]
    return {
        "added": sorted(after.keys() - before.keys()),
        "modified": modified,
        "deleted": deleted,
        "possible_reuse": suspect,
        "reviewed": accepted,
        "unreviewed": unresolved,
        "possible_renumbering": moved,
        "out_of_order": out_of_order,
        "non_append": non_append,
        "blocked": bool(deleted or unresolved or moved or out_of_order or non_append),
    }


@cache
def inventory():
    # The index only describes the two pinned trees. Never parse or execute the candidate revision.
    with redirect_stdout(io.StringIO()):
        ensure_scan()
        ledger = Ledger(load())
        ledger.verify()
    for _, ids, _, _, _, refs in table("findings.psv", 6):
        for path, line in locations(12, refs):
            ledger.anchors[path][line].update(ids.split(","))
    return ledger


def span_ids(index, low, high):
    return {key for i, keys in index.items() if low <= i <= high for key in keys}


def exclusions(index, low, high):
    result = []
    for i in sorted(n for n in index if low <= n <= high):
        kind, note = index[i]
        if (
            result
            and result[-1]["end"] == i - 1
            and result[-1]["kind"] == kind
            and result[-1]["reason"] == note
        ):
            result[-1]["end"] = i
        else:
            result.append({"start": i, "end": i, "kind": kind, "reason": note})
    return result


def review(path, hunks, ledger, aligned):
    """Keep line hits, nearby insertion candidates, and mechanical line shifts distinct."""
    anchors = ledger.anchors.get(path, {})
    bindings = ledger.ranges.get(path, {})
    ignored = ledger.ignored.get(path, {})
    units = ledger.by_file[path]
    kind, domains, reason = ledger.files[path]
    result = {"scope": {"kind": kind, "domains": domains.split(","), "reason": reason}}
    direct, nearby, shifts = set(), set(), set()
    moved_exclusions = []
    fallback = False

    def shift(low, high, offset):
        if offset and low <= high:
            for index in (anchors, bindings):
                shifts.update(span_ids(index, low, high))
            for item in exclusions(ignored, low, high):
                moved_exclusions.append({**item, "offset": offset})

    if not aligned or not hunks:
        # Divergent copies, binary and mode-only changes have no trustworthy line correspondence.
        result["review"] = "基线副本内容不同" if not aligned else "无文本区段，核对内容或模式"
        result["exclusions"] = exclusions(ignored, 1, max(ignored, default=0))
        fallback = True
    else:
        offset = 0
        previous = 1
        for hunk in hunks:
            start, count = hunk["old"]
            end = start + count - 1
            low, high = (start, end) if count else (start, start + 1)
            refs = span_ids(anchors, low, high)
            ranges = span_ids(bindings, low, high)
            matched = [u for u in units if low <= u.end and u.start <= high]
            related = {key for u in matched if u.start >= low for key in u.ids}
            enclosing = {key for u in matched if u.start < low for key in u.ids}
            ids = refs | ranges | related
            hunk.update(
                match="changed" if count else "adjacent",
                references=sorted(refs),
                bindings=sorted(ranges),
                units=sorted(related),
                enclosing=sorted(enclosing - ids),
                exclusions=exclusions(ignored, low, high),
                auxiliary=sorted({u.kind for u in matched if not u.ids and u.note}),
            )
            (direct if count else nearby).update(ids)
            nearby.update(enclosing)
            if not ids and not enclosing and not hunk["exclusions"]:
                fallback = True
            shift(previous, start - 1 if count else start, offset)
            offset += hunk["new"][1] - count
            previous = start + count if count else start + 1
        shift(previous, max(max(index, default=0) for index in (anchors, bindings, ignored)), offset)
    if fallback:
        # For unbound lines expose all file-level candidates without asserting a behavior changed.
        nearby.update(key for mapping in (anchors, bindings) for keys in mapping.values() for key in keys)
        nearby.update(key for u in units for key in u.ids)
        result["file_review"] = True
    result.update(
        affected_ids=sorted(direct),
        candidate_ids=sorted(nearby - direct),
        relocate_ids=sorted(shifts - direct),
        relocate_exclusions=moved_exclusions,
    )
    return result


def compare(repo, baseline, target, primary, get_ledger=inventory):
    """Compare complete trees, including the frontend and backend shared by both commits."""
    files = []
    inventory_paths = []
    if baseline != target:
        before, after = tree(repo, baseline), tree(repo, target)
        for path in sorted(before.keys() | after.keys()):
            a, b = before.get(path), after.get(path)
            if a == b:
                continue
            if path.startswith(INVENTORY):
                inventory_paths.append(path)
                continue
            change = "added" if not a else "deleted" if not b else "modified"
            hunks = [{"old": [i, n], "new": [j, m]} for i, n, j, m in changes(repo, baseline, target, path)]
            file = {"path": path, "change": change, "before": a, "after": b, "hunks": hunks}
            if a is None:
                file["review"] = "新增文件，需人工归类"
            else:
                main = primary.get(path)
                aligned = main is None or main[1] == a[1]
                file.update(review(path, hunks, get_ledger(), aligned))
            files.append(file)
    result = {"baseline": baseline, "target": target, "files": files, "inventory_paths": inventory_paths}
    result["counts"] = dict(Counter(f["change"] for f in files))
    for kind in ("affected_ids", "candidate_ids", "relocate_ids"):
        result[kind] = sorted({key for f in files for key in f.get(kind, ())})
    result["candidate_ids"] = sorted(set(result["candidate_ids"]) - set(result["affected_ids"]))
    return result


def run(args, repo=ROOT, base=BASE, doc=DOC, get_ledger=inventory):
    report = {
        "format": 1,
        "notice": "行区间为 Git 的起始行和行数。改动范围均待人工复核，新增行只列邻近候选。编号复用提示需人工确认。",
    }
    if args.previous:
        ref = commit(repo, args.previous)
        current = rows((p.stem, read(p)) for p in sorted((doc / "domains").glob("F*.psv")))
        report["catalog"] = {
            "previous": ref,
            **id_diff(previous_rows(repo, ref), current, continuity(doc, base)),
        }
    primary = tree(repo, base["main"])
    for side in ("main", "rust"):
        target = commit(repo, getattr(args, side + "_ref") or base[side])
        report[side] = compare(repo, base[side], target, primary, get_ledger)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-ref", help="主线待核查的本地提交，默认固定基线")
    parser.add_argument("--rust-ref", help="Rust 待核查的本地提交，默认固定基线")
    parser.add_argument("--previous", help="与当前 domains 清单对照的历史清单所在 Git 提交")
    parser.add_argument(
        "--strict-ids", action="store_true", help="编号丢失、存在未复核的疑似复用或重排时返回 1"
    )
    parser.add_argument("--output", default="diff.json", help=".local/feature-inventory/ 内的 JSON 文件名")
    args = parser.parse_args(argv)
    if args.strict_ids and not args.previous:
        parser.error("--strict-ids 要求 --previous")
    if not re.fullmatch(r"[\w-]+\.json", args.output) or args.output in {
        "unassigned.json",
        "review.json",
        "asgi-slow.json",
        "index-check.json",
    }:
        parser.error("--output 需为独立的 JSON 文件名")
    output = WORK / args.output
    try:
        require(not output.is_symlink(), "拒绝覆盖符号链接")
        report = run(args)
        write_json(output, report)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    for side in ("main", "rust"):
        r = report[side]
        print(
            f"{side} 变更 {len(r['files'])} 个文件，涉及 {len(r['affected_ids'])} 项，候选 {len(r['candidate_ids'])} 项"
        )
    if args.previous:
        c = report["catalog"]
        print(
            f"清单新增 {len(c['added'])}，修改 {len(c['modified'])}，删除 {len(c['deleted'])}，"
            f"已复核 {len(c['reviewed'])}，编号存在未决项 {c['blocked']}"
        )
    print(output.relative_to(ROOT))
    return int(args.strict_ids and report["catalog"]["blocked"])


if __name__ == "__main__":
    sys.exit(main())
