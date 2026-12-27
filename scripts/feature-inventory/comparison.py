"""Join the handwritten per-feature reviews to fixed, verifiable Git sources.

Ordinary report builds are offline. Recording and checking source identities use
only Git objects in separately obtained local repositories. No checkout is needed.
"""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

from catalog import DOMAINS
from common import BASE, DOC, ROOT, GIT_ENV, read, require, write_json

ROOT_DOC = DOC / "comparison"
LOCK = ROOT_DOC / "source-lock.json"
REFS = ROOT / ".local/codex-review/refs"
ACTIONS = {
    "保留": "当前做法与约束相符，维持相应行为和回归检查。",
    "补齐": "主线已有可沿用的行为，Rust 仍需补实现或验收。",
    "调整": "现有实现或直接移植存在具体问题，建议改变处理方式。",
    "试验": "结论依赖真实设备、协议版本或负载，先设计对照验证。",
    "暂缓": "已有明确的范围限制或前置条件，满足条件后再评估。",
}
RELATIONS = {
    "同类": "参考项目解决相近的用户问题，可直接比较做法。",
    "机制": "借用能独立检验的局部实现，不能据此推断整个功能相同。",
    "边界": "参考做法的身份、运行环境或副作用不同，需要明确限制。",
    "独立": "本次没有采用外部实现作依据，只按 RC 的现有代码和约束判断。",
}
GIT_ID = re.compile("[0-9a-f]{40}")
SPAN = re.compile(r"([a-zA-Z0-9_.+/@\[\]-]+):([1-9][0-9]*)-([1-9][0-9]*)")
FEATURE = re.compile(r"F[0-9]{2}-[0-9]{3,}")


def lines(file, width):
    for num, raw in enumerate(read(file).splitlines(), 1):
        cells = raw.split("|")
        require(
            len(cells) == width
            and all(s and s == s.strip() and not re.search(r"[\x00-\x1f\x7f]", s) for s in cells),
            f"{file.name} 第 {num} 行应有 {width} 个有效字段",
        )
        yield cells


def digest(fields):
    return hashlib.sha256("|".join(fields).encode()).hexdigest()


@dataclass(frozen=True)
class Project:
    repo: str
    sha: str
    name: str
    scope: str

    @property
    def url(self):
        return f"https://github.com/{self.repo}/tree/{self.sha}"


@dataclass(frozen=True)
class Location:
    path: str
    first: int
    last: int

    @classmethod
    def parse(cls, item):
        match = SPAN.fullmatch(item)
        require(match, f"外部引用需要相对路径和完整行段 {item}")
        path, first, last = match.groups()
        require(not set(path.split("/")) & {"", ".", ".."} and int(first) <= int(last), item)
        return cls(path, int(first), int(last))

    def url(self, project):
        path = quote(self.path, safe="/@+")
        return f"https://github.com/{project.repo}/blob/{project.sha}/{path}#L{self.first}-L{self.last}"

    def __str__(self):
        return f"{self.path}:{self.first}-{self.last}"


@dataclass(frozen=True)
class Evidence:
    project: str
    spans: tuple[Location, ...]
    title: str
    fact: str
    scope: str


@dataclass(frozen=True)
class Review:
    action: str
    relation: str
    refs: tuple[str, ...]
    assessment: str
    proposal: str
    test: str


def external_index(source, sha, wanted):
    """Verify only regular files at the fixed commit, never the mutable checkout."""
    require(source.is_dir(), f"未找到参考仓库 {source.name}")

    def git(*args, payload=None):
        return subprocess.check_output(
            ["git", "--no-pager", "-C", str(source), *args], env=GIT_ENV, input=payload
        )

    require(git("rev-parse", "--show-prefix").strip() == b"", f"需独立 Git 仓库 {source.name}")
    require(git("rev-parse", "--verify", sha + "^{commit}").decode().strip() == sha, sha)
    index = {}
    for entry in git("ls-tree", "-rz", sha).split(b"\0"):
        if not entry:
            continue
        header, raw = entry.split(b"\t", 1)
        path = raw.decode(errors="surrogateescape")
        if path not in wanted:
            continue
        mode, kind, oid = header.decode().split()
        require(mode in ("100644", "100755") and kind == "blob", f"非常规文件 {path}")
        index[path] = oid
    require(index.keys() == wanted.keys(), f"{source.name} 找不到 {wanted.keys() - index.keys()}")
    batch = "".join(f"{oid}\n" for oid in index.values()).encode()
    output = git("cat-file", "--batch", payload=batch)
    pos = 0
    manifest = {}
    for path, oid in index.items():
        end = output.index(b"\n", pos)
        actual, kind, size = output[pos:end].decode().split()
        require((actual, kind) == (oid, "blob"), path)
        pos = end + 1
        end = pos + int(size)
        raw = output[pos:end]
        require(len(raw) == int(size) and b"\x00" not in raw and output[end : end + 1] == b"\n", path)
        computed = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        require(computed == oid, f"Git 对象校验失败 {path}")
        pos = end + 1
        # GitHub source lines are split on LF. Do not count a trailing LF twice.
        body = raw.removesuffix(b"\n").split(b"\n") if raw else []
        for span in wanted[path]:
            require(
                span.last <= len(body) and any(x.strip() for x in body[span.first - 1 : span.last]),
                f"{source.name} 定位越界或为空 {span}",
            )
        manifest[path] = [oid, len(body)]
    require(pos == len(output), "git cat-file 多余内容")
    return manifest


def parse_projects():
    projects = {}
    for key, repo, sha, name, scope in lines(ROOT_DOC / "projects.psv", 5):
        require(re.fullmatch("[a-z][a-z0-9_-]*", key) and key not in projects, key)
        require(re.fullmatch(r"[A-Za-z0-9-][A-Za-z0-9.-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*", repo), repo)
        require(GIT_ID.fullmatch(sha), f"必须固定完整 Git 提交 {repo}")
        require(all(p.name != name and p.repo != repo for p in projects.values()), repo)
        projects[key] = Project(repo, sha, name, scope)
    return projects


def parse_evidence(projects):
    sources = {}
    seen = set()
    for sheet in sorted((ROOT_DOC / "evidence").glob("*.psv")):
        require(re.fullmatch("[A-Z]", sheet.stem), sheet.name)
        for key, alias, ranges, title, fact, scope in lines(sheet, 6):
            require(re.fullmatch(sheet.stem + r"[0-9]{3,}", key) and key not in sources, key)
            require(alias in projects, f"{key} 未登记参考项目 {alias}")
            spans = tuple(map(Location.parse, ranges.split(";")))
            require(len(spans) == len(set(spans)) and (alias, spans) not in seen, f"{key} 重复来源组")
            seen.add((alias, spans))
            sources[key] = Evidence(alias, spans, title, fact, scope)
    require({e.project for e in sources.values()} == projects.keys(), "参考项目未使用")
    return sources


def parse_reviews(features, sources):
    home = ROOT_DOC / "reviews"
    require({x.stem for x in home.glob("*.psv")} == DOMAINS.keys(), "评审领域清单不一致")
    result = {}
    unique = [set(), set(), set()]
    for domain in sorted(DOMAINS):
        for key, action, kind, refs, current, proposal, test in lines(home / f"{domain}.psv", 7):
            require(key.startswith(domain + "-") and key not in result and key in features, key)
            require(action in ACTIONS and kind in RELATIONS, f"{key} 未知建议或对照关系")
            require((kind == "独立") == (refs == "-"), f"{key} 外部依据与对照关系不一致")
            ids = () if refs == "-" else tuple(refs.split(","))
            require(len(ids) == len(set(ids)) and set(ids) <= sources.keys(), f"{key} 证据无效 {ids}")
            for seen, cell in zip(unique, (current, proposal, test), strict=True):
                content = cell.rstrip("。")
                require(content not in seen and len(content) >= 10, f"{key} 需逐项判断 {cell}")
                seen.add(content)
                require(set(FEATURE.findall(cell)) <= features.keys(), f"{key} 关联功能不存在")
            result[key] = Review(action, kind, ids, current, proposal, test)
    require(list(result) == list(features), f"功能顺序或覆盖不一致 {result.keys() ^ features.keys()}")
    return result


class Comparison:
    def __init__(self, rows):
        self.projects = parse_projects()
        self.sources = parse_evidence(self.projects)
        self.features = {row[0]: row for row in rows}
        require(len(self.features) == len(rows), "重复功能")
        self.reviews = parse_reviews(self.features, self.sources)
        self.uses = defaultdict(list)
        self.related = {}
        for key, review in self.reviews.items():
            for ref in review.refs:
                self.uses[ref].append(key)
            self.related[key] = tuple(dict.fromkeys(self.sources[k].project for k in review.refs))
        require(self.uses.keys() == self.sources.keys(), f"未用证据 {self.sources.keys() - self.uses.keys()}")
        self.wanted = {alias: defaultdict(set) for alias in self.projects}
        for e in self.sources.values():
            for span in e.spans:
                self.wanted[e.project][span.path].add(span)
        self.total_spans = sum(len(e.spans) for e in self.sources.values())
        self.focus = []
        titles = set()
        for stage, title, ids, refs, why, how, test in lines(ROOT_DOC / "focus.psv", 7):
            keys = ids.split(",")
            citations = refs.split(",")
            require(title not in titles and stage in ("先核对", "核心联调", "先做试验", "投用前"), title)
            titles.add(title)
            require(set(keys) <= self.features.keys() and len(keys) == len(set(keys)), title)
            possible = {i for key in keys for i in self.reviews[key].refs}
            require(
                set(citations) <= possible and len(citations) == len(set(citations)),
                f"{title} 不相关引用 {set(citations) - possible}",
            )
            self.focus.append(
                dict(stage=stage, title=title, ids=keys, refs=citations, why=why, how=how, test=test)
            )
        require(self.focus, "重点建议缺失")
        self.examples = {}
        for alias, key, ref, idea, fit in lines(ROOT_DOC / "examples.psv", 5):
            require(alias in self.projects and alias not in self.examples, f"项目示例重复或未知 {alias}")
            require(key in self.reviews and ref in self.reviews[key].refs, f"功能与项目示例不符 {key} {ref}")
            require(self.sources[ref].project == alias, f"项目示例来源不符 {alias} {ref}")
            self.examples[alias] = dict(id=key, ref=ref, idea=idea, fit=fit)
        require(self.examples.keys() == self.projects.keys(), "请为每个参考项目选一项具体做法")

    def identities(self):
        return {
            "format": 1,
            "baseline": {key: BASE[key] for key in ("main", "rust")},
            "projects": {key: [p.repo, p.sha] for key, p in self.projects.items()},
            "features": {key: digest(x) for key, x in self.features.items()},
            "locations": {
                key: digest([entry.project, *map(str, entry.spans)]) for key, entry in self.sources.items()
            },
        }

    def snapshot(self, refs):
        return {
            **self.identities(),
            "files": {
                key: external_index(refs / key, p.sha, self.wanted[key]) for key, p in self.projects.items()
            },
        }

    def verify(self, refs=None):
        require(LOCK.is_file(), "未找到对照证据锁定清单，请先复查来源并登记")
        manifest = json.loads(read(LOCK))
        for label, expected in self.identities().items():
            actual = manifest.get(label)
            if isinstance(expected, dict):
                require(isinstance(actual, dict), label)
                stale = [
                    k for k in sorted(actual.keys() | expected.keys()) if expected.get(k) != actual.get(k)
                ]
                require(not stale, f"评审基线变化，需复核 {label} {stale[:15]}")
            else:
                require(actual == expected, label)
        tree = manifest["files"]
        require(tree.keys() == self.projects.keys(), "外部源码项目清单有差异")
        for alias, entries in self.wanted.items():
            require(tree[alias].keys() == entries.keys(), f"{alias} 路径清单有差异")
            for path, positions in entries.items():
                oid, size = tree[alias][path]
                require(
                    GIT_ID.fullmatch(oid)
                    and type(size) is int
                    and all(pos.last <= size for pos in positions),
                    f"{alias}/{path} 行数或文件标识不符",
                )
        if refs is not None:
            require(self.snapshot(refs) == manifest, "外部源码与锁定清单不符")

    def urls(self, ref):
        src = self.sources[ref]
        return [span.url(self.projects[src.project]) for span in src.spans]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--record-sources", action="store_true", help="Record exact source positions after manual review."
    )
    mode.add_argument(
        "--verify-sources", action="store_true", help="Recheck Git commits and all cited blobs locally."
    )
    p.add_argument(
        "--refs", type=Path, default=REFS, help="Parent directory of local repositories named by project key."
    )
    args = p.parse_args()
    reviews = Comparison(
        [line for domain in sorted(DOMAINS) for line in lines(DOC / "domains" / f"{domain}.psv", 14)]
    )
    if args.record_sources:
        write_json(LOCK, reviews.snapshot(args.refs))
    reviews.verify(args.refs if args.verify_sources else None)
    files = sum(map(len, reviews.wanted.values()))
    detail = (
        "Git blobs verified" if args.verify_sources or args.record_sources else "offline manifest verified"
    )
    print(
        f"{len(reviews.reviews)} features, {len(reviews.projects)} projects, {len(reviews.sources)} facts, {files} files, {reviews.total_spans} spans, {detail}"
    )


if __name__ == "__main__":
    main()
