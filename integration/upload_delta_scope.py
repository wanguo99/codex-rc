"""Keep explicit upstream W links, main contracts and conservative transfer checks apart."""

from collections import defaultdict
import csv
import re

from batch import require
from coverage_index import latest
from feature_delta_sources import content
from upload_delta_sources import BASIS, FIX, HEAD, NOTES, earlier_rows

UPLOAD_W = {"W16-" + n for n in "160 162 178 179 186 191 192".split()}
UPLOAD_F = {"F11-023", "F11-024", "F11-025", "F11-026", "F13-010"}
TERM_EXTRA = {"W23-" + n for n in "092 093 094 095 106 206 349".split()}
LABELS = {
    "terminal": "008 精确关联",
    "lazy": "009 精确关联",
    "updated": "台账追加",
    "issues": "新增问题点名",
    "workspace": "历史用例内定位",
    "upload": "上传说明点名",
    "anchors": "源码变更行",
    "extra": "008 保守抽取",
    "same": "同上传 F",
    "transport": "直连 H101",
    "requires": "前置 H101",
}


def previous(pins, book):
    sets, features = {}, {}
    for n, name in (("008", "terminal"), ("009", "lazy")):
        rows = earlier_rows(n, pins[n])
        sets[name] = {r["W"] for r in rows if r["范围"] == "精确关联"}
        features[name] = {r["F"] for r in earlier_rows(n, pins[n], "features.tsv") if r["范围"] == "精确关联"}
        assigned = {f for w in sets[name] for f in book.owners(w)}
        require(features[name] == assigned | ({"F20-005"} if n == "008" else set()), "Review prior F anchors")
        if n == "008":
            require(
                TERM_EXTRA <= {r["W"] for r in rows if r["范围"] == "保守复验"},
                "Unexpected terminal reference",
            )
    return sets, {k: sorted(v) for k, v in features.items()}


def upload_ids(text):
    numbers = re.findall(r"对应 W16-([0-9、]+)。", text)
    require(
        len(numbers) == 1 and numbers[0].split("、") == sorted(w[4:] for w in UPLOAD_W),
        "Review explicit upstream upload references",
    )
    return set(UPLOAD_W)


def reviewed_sets(pins, book, anchors, history, lines, issues):
    sets, prior = previous(pins, book)
    older = list(
        csv.DictReader(
            content(BASIS, "docs/comparison/007/ledger/remaining.tsv").splitlines(), delimiter="\t"
        )
    )
    old = {r["交互"] for r in older if r["原状态"] == "已验证通过" and r["新状态"] == "部分验证"}
    require(len(old) == len(older) == 19 and not old & lines.keys(), "Review earlier ledger status changes")
    upload = upload_ids(content(HEAD, NOTES).splitlines()[580])
    require({f for w in upload for f in book.owners(w)} == UPLOAD_F, "Review upload responsibilities")
    mapped = {row[0] for row in anchors["hits"]}
    current = upload & lines.keys()
    require(
        current == upload - {"W16-192"}
        and mapped == {"W16-178", "W16-192"}
        and all(latest(book.ledger[w])["commit"] == FIX for w in current)
        and latest(book.ledger["W16-192"])["evidence"]["references"] == ["frontend-fe13-results.jsonl:489"],
        "Changed upstream upload observations",
    )
    require(
        set(issues[79]["ids"]) == upload - {"W16-191", "W16-192"}
        and set(issues[80]["ids"]) == upload - {"W16-160", "W16-191", "W16-192"}
        and set(issues[74]["ids"]) <= sets["terminal"]
        and set(issues[76]["ids"]) == sets["lazy"],
        "Review handoff references",
    )
    mounted = set(history["workspaceReferences"])
    for key, refs in history["workspaceReferences"].items():
        require(
            book.owners(key) == set(refs["features"]) and set(refs["checks"]) <= set(book.ui[key]["checks"]),
            "Prior workspace references changed",
        )
    sets.update(
        updated=set(lines),
        issues={w for i in issues.values() for w in i["ids"]},
        workspace=mounted,
        upload=upload,
        anchors=mapped,
        extra=TERM_EXTRA,
        same={w for w in book.active if UPLOAD_F & book.owners(w)},
    )
    for rel in ("transport", "requires"):
        sets[rel] = {w for w in book.active if "H101" in book.ui[w][rel]}
    require(
        not sets["transport"] & sets["requires"]
        and not any("H101" in book.ui[w]["examples"] for w in book.active),
        "Review H101 usage",
    )
    return sets, prior


def scope(pins, book, anchors, history, lines, issues):
    sets, prior = reviewed_sets(pins, book, anchors, history, lines, issues)
    direct = set.union(*(v for k, v in sets.items() if k not in {"extra", "same", "transport", "requires"}))
    allids = set.union(*sets.values())
    extra = allids - direct
    upload = sets["same"] | sets["transport"] | sets["requires"]
    require(
        allids <= book.active and upload & direct == UPLOAD_W and not TERM_EXTRA & upload, "Changed W scope"
    )
    issue_links = defaultdict(list)
    for row in issues.values():
        for key in row["ids"]:
            issue_links[key].append(row["issue"])
    output = []
    for key in sorted(allids):
        w = book.ui[key]
        reasons = [name for k, name in LABELS.items() if key in sets[k]]
        output.append(
            [
                key,
                w["name"],
                sorted(book.owners(key)),
                "来源点名" if key in direct else "保守复验",
                reasons,
                lines.get(key),
                issue_links.get(key),
                latest(book.ledger[key])["status"],
                w["transport"],
                w["requires"],
                w["examples"],
                w["trigger"],
                w["result"],
                w["otherwise"],
            ]
        )
    counts = {k: len(v) for k, v in sets.items()}
    counts.update(
        named=len(direct),
        conservative=len(extra),
        all=len(allids),
        allF=len({f for w in allids for f in book.owners(w)}),
        uploadScope=len(upload),
        historyIntersection=len(sets["workspace"] & set(issues[78]["ids"])),
    )
    return output, dict(
        counts=counts,
        previousExactF=prior,
        historyIntersection=sorted(sets["workspace"] & set(issues[78]["ids"])),
        uploadW=sorted(UPLOAD_W),
        uploadF=sorted(UPLOAD_F),
    )
