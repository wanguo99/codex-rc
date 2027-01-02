"""逐项复算 009 至 010 的前端变更、007 台账差异与上游问题来源。仅读取固定输入。"""

import argparse
from collections import Counter
import json
from pathlib import Path

from batch import FE, require
from coverage_index import table
from feature_delta import Book
from feature_delta_sources import LEDGER, PRODUCT, RESULTS, UI
from scripts.build.common import digest
from upload_delta_evidence import RESERVED, citations, trace
from upload_delta_scope import scope
from upload_delta_sources import (
    BASIS,
    FIX,
    HEAD,
    ISSUES,
    MAIN,
    NEW_TEST,
    NOTES,
    RUST,
    compare_ledger,
    contracts,
    files,
    pinned,
)

HEADERS = {
    "files": "路径 分类 首次变更提交 新增行 删除行 010对象",
    "changes": "W 名称 007状态 007来源提交 007证据 010状态 010来源提交 010证据 台账行 追加结果行",
    "observations": "结果行 W F 上游组别 前端记录提交 对照后端 资源清单摘要 原状态 台账位置 输入 上游报告 限制 环境 设备 证据位置",
    "issues": "上游问题 联调预留 优先级 上游责任 上游状态 标题 F W 上游修订 输入 上游观察 代码依据 证据位置 建议分派 待复验",
    "scope": "W 名称 F 范围 关联依据 新结果行 新问题 010前端状态 直连 前置 示例 触发 主线结果 主线例外",
}


def source_records(issues):
    """Reserved links identify reports only. Ownership and independent outcomes are separate."""
    markers = {
        HEAD: [
            f"{NOTES}:579-589",
            f"{NEW_TEST}:152-225",
            "rust-frontend/tests/commercial-ui/commands.test.mjs:451-483",
            UI + "features/composer/projectFileUpload.ts:112-139",
            UI + "features/composer/useAttachments.ts:27-35",
            UI + "adapters/v2/commands.ts:98-111",
            UI + "workspace/SessionWorkspace.vue:723-742",
        ],
        MAIN: [
            "backend/codex_rc/server/project_files.py:123-131",
            "backend/codex_rc/server/project_files.py:162-219",
        ],
        RUST: [
            "rust/src/operations/project.rs:148-188",
            "rust/src/operations/project.rs:231-251",
            "rust/src/operations/project.rs:345-390",
        ],
    }
    for commit, refs in markers.items():
        citations(commit, refs)
    reports = {}
    for n, number in RESERVED.items():
        issue = issues[n]
        require(issue["issue"] == f"FE13-I{n:03d}" and issue["priority"] == "P0", "Review P0 source")
        reports[number] = dict(
            source=f"{HEAD}:{ISSUES}:{n}",
            issue=issue["issue"],
            status=issue["status"],
            upstreamChanges=issue["fixes"],
            grade=issue["priority"],
            reservedOnly=True,
            W=issue["ids"],
            F=issue["features"],
            protocols=["H086", "H101"],
            independentResult=None,
            observation=issue["actual"],
            condition=issue["input"],
            evidence=issue["evidence"],
            blockerReported=(n == 80),
        )
    return dict(references=markers, reports=reports)


def collect():
    pins = pinned()
    book = Book(pins["010"])
    changed, stats = compare_ledger(pins)
    repo, anchors, history = files(pins["009"][FE], book.ids)
    touched, observed, issues, lines, upstream = trace(pins, book, changed)
    candidates, meta = scope(pins, book, anchors, history, lines, upstream)
    require(
        meta["counts"]["named"] == 77 and meta["counts"]["conservative"] == 79,
        "Review the published conservative and named scope",
    )
    summary = dict(
        pins=pins,
        source=BASIS,
        anchorBase=PRODUCT,
        product=FIX,
        recordsAt=HEAD,
        runtime=False,
        sourcePaths=dict(ledger=LEDGER, results=RESULTS, issues=ISSUES, notes=NOTES),
        ledger=stats,
        anchors=anchors,
        scope=meta,
        contract=contracts(book),
        sourceRecords=source_records(upstream),
        observationsByGroup=Counter(r[3] for r in observed),
        ledgerEffect=Counter(r[8] for r in observed),
        priority=Counter(r[2] for r in issues),
        statusChanges=[r[0] for r in touched if r[2] != r[5]],
    )
    return summary, dict(files=repo, changes=touched, observations=observed, issues=issues, scope=candidates)


def publish(output, summary, records):
    require(records.keys() == HEADERS.keys(), "Incomplete input tables")
    output.mkdir()
    tables = {}
    for key, fields in HEADERS.items():
        path = output / f"upload-delta-{key}.tsv"
        rows = records[key]
        table(path, fields, rows)
        lines = path.read_text(encoding="utf-8").splitlines()
        require(
            len(lines) == len(rows) + 1
            and all(len(line.split("\t")) == len(fields.split()) for line in lines),
            "Expected one physical line per record",
        )
        tables[path.name] = dict(rows=len(rows), sha256=digest(path))
    with (output / "upload-delta.json").open("x", encoding="utf-8") as stream:
        json.dump(dict(summary, tables=tables), stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="新建输出目录")
    args = parser.parse_args()
    publish(args.output, *collect())
