"""015 read-correlation diagnostics. An unpaired control is not proof of its caller."""

from hashlib import sha256
import re

from batch import require
import upload_destination_results as direct
import upload_focus_delay_results as delayed
import upload_focus_reads as reads


def scenario(label):
    require(label in reads.profiles(reads.LANE), "Unexpected read control")
    group, engine, view, mode = label.split("-")
    case = reads.observe.CASES.get(mode, "hold")
    return group, engine, view, mode, case


def validate(label, row):
    group, engine, _, mode, case = scenario(label)
    steps = delayed.STEPS if case == "hold" else direct.CHECKS
    fields = {"label", "exit", "start", "finish", "log", "result", "checks", "host", "reads"}
    require(row["checks"] == list(steps)[: len(row["checks"])], "Wrong check order")
    if row["exit"]:
        require(
            set(row) == fields | {"partial", "line", "reason"}
            and row["result"] == "unobserved"
            and row["reason"] == "timeout"
            and type(row["line"]) is int
            and 0 < row["line"] < 500,
            "Review incomplete reads",
        )
        direct.native(row["host"], group, case)
        direct.verify_partial(row["partial"])
        counts = row["partial"]
    else:
        classify = delayed.verdict if case == "hold" else direct.verdict
        require(
            set(row) == fields | {"browser", "page"}
            and row["checks"] == list(steps)
            and row["browser"] == direct.ENGINES[engine]
            and row["result"] == classify(group, case, row["page"], row["host"]),
            "Mismatch in the underlying destination or engine",
        )
        counts = row["page"]["transport"]
    reads.observe.counts(row["reads"], counts, reads.VARIANTS.get(mode, mode))


def parser(folder):
    def load(lane, label, code, text, served):
        require(lane == reads.LANE and re.fullmatch("[A-Za-z0-9-]+", label), "Unexpected classification")
        group, engine, view, mode, case = scenario(label)
        entry = dict(exit=code, log=sha256(text.encode()).hexdigest())
        report, host = reads.observe.fields(
            mode, entry, folder / (label + ".log"), served, (group, engine, view, case), reads.scripts
        )
        page = report["checks"][0]["scope"]
        correlation = page["transport"].pop("provenance")
        row = dict(host=host, reads=correlation, checks=[v["id"] for v in report["checks"]])
        if code:
            return dict(
                **row,
                result="unobserved",
                reason=report["kind"],
                line=report["line"],
                partial=direct.partial_counts(page, group, case),
            )
        require(
            not report.get("failed") and "boundary" not in report and "rejected" not in report,
            "Incomplete browser cleanup",
        )
        classify = delayed.verdict if case == "hold" else direct.verdict
        return dict(
            **row, result=classify(group, case, page, host), page=page, browser=report["browserVersion"]
        )

    return load
