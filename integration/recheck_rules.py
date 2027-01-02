"""Join the approved 017 decisions to the pinned main inventory. Never import historical verdicts."""

import json
import re

from batch import ROOT, git, require

BASE = "8e1e7347c34440738a87baf6ce4a6781f71cebd7"
DECISIONS = "468e1543aec065c0807447a795c1ae7492becb34"
EXPECTED = [
    "INT-016",
    "INT-037",
    "INT-044",
    "INT-003",
    "INT-028",
    "INT-030",
    "INT-031",
    "INT-036",
    "INT-042",
    "INT-019",
    "INT-020",
    "FE13-I113",
    "FE13-I114",
    "S1",
    "S2",
    "S3",
]
PUBLISH = ROOT / "docs/issues/recheck-rules.tsv"


def read(source, path):
    return git(ROOT, "show", source + ":" + path).decode()


def compile_rules():
    source = read(DECISIONS, "docs/issues/017-decisions.md")
    record = read(BASE, "docs/product-inventory/reports/verification.md")
    entries = {}
    for block in source.split("\n#### ")[1:]:
        key = block.split("　")[0]
        require(key not in entries, "Repeated decision")
        text = block.split("\n## ")[0]
        rule = re.findall(r"^- \*\*确认方案\*\*　(.+)", text, re.M)
        limits = re.findall(r"^- \*\*复验边界\*\*　(.+)", text, re.M)
        require(len(rule) == 1, "Unresolved rule " + key)
        prefix = "**" + key + " " if key.startswith("S") else "| " + key + " |"
        matches = [line for line in record.splitlines() if line.startswith(prefix)]
        require(matches, "Missing main mapping " + key)
        mapping = matches[0].replace("W24-191、192", "W24-191、W24-192") + " " + text.split("确认方案")[0]
        refs = sorted(set(re.findall(r"\b(?:[FW]\d\d-\d{3}|H\d{3}|[ET]\d{2})\b", mapping)))
        if not key.startswith("S"):
            require(len(limits) == 1 and refs, "Incomplete acceptance rule")
        entries[key] = [
            ",".join(refs) or "交付",
            rule[0],
            re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", limits[0]) if limits else "按分步准入核验",
        ]
    require(set(entries) == set(EXPECTED), "Incomplete decision set")
    return entries


def render(entries):
    lines = ["节点\t决策\t主线定位\t验收预期\t拒绝路径及复验范围"]
    for number, key in enumerate(EXPECTED, 272):
        values = entries[key]
        for ref in values[0].split(","):
            if ref == "交付":
                continue
            folder = "features" if ref.startswith("F") else "interactions"
            domain = ROOT / "docs/product-inventory" / folder / (ref[:3] + ".jsonl")
            if ref.startswith(("H", "E", "T")):
                domain = ROOT / "docs/product-inventory/contracts/web.jsonl"
            rows = [json.loads(line) for line in domain.read_text().splitlines()]
            require(sum(r["id"] == ref for r in rows) == 1, "Missing or repeated " + ref)
        lines.append("\t".join([f"IT{number}", key, *values]))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    require(PUBLISH.read_text() == render(compile_rules()), "Review changed 017 rule mapping")
    print("13 product rules and 3 delivery decisions. No execution credit.")
