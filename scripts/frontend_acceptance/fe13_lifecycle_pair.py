"""INT-032/033. Observe locked batches or stop after one refused creation on an isolated Python target."""

import argparse
import asyncio
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from catalog_batch_round_pair import RoundTarget
from creation_receipts_pair import CreationTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run
from task_fixture_pair import READS


class Rejected(CreationTarget):
    linked = False

    async def rpc(self, ws, method, params):
        value = await super().rpc(ws, method, params)
        if method == "model/list":
            value["data"][0]["supportedReasoningEfforts"] = [{"reasoningEffort": "high"}]
        if method == "fs/getMetadata":
            self.linked = value.get("isSymlink") is True
        return value

    def verify(self, mode):
        # The original target retries successfully. Here the first refusal ends the case.
        assert mode == "python" and self.auth and set(self.paths) == {self.expected_path}
        assert all(command == "/usr/bin/id -u" for command in self.commands)
        assert not self.responses and not self.unexpected
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=("round", "rejected"), required=True)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Run unprivileged with assertions enabled")
    output, checks, hosts = StringIO(), [], []

    def factory(home):
        host = (RoundTarget if args.case == "round" else Rejected)(home)
        hosts.append(host)
        return host

    def check(ident, valid, scope):
        assert valid, ident
        ref = f"scripts/frontend_acceptance/fe13_lifecycle_pair.py:{sys._getframe(1).f_lineno}"
        checks.append({"id": ident, "check": ref, "scope": scope})

    complete = False
    try:
        with (
            TemporaryDirectory(prefix="lc-") as home,
            patch.dict(os.environ, RC_FE13_LIFECYCLE=args.case),
            redirect_stdout(output),
        ):
            asyncio.run(run(Path(home), None, args.narrow, factory, "fe13_lifecycle_pair.mjs"))
        (host,) = hosts
        if args.case == "round":
            writes = [
                f["method"] for f in host.frames if f.get("method") in {"thread/archive", "thread/unarchive"}
            ]
            check(
                "FE13.lifecycle.batch",
                writes == ["thread/archive"] * 2 + ["thread/unarchive"] * 2,
                "两条未加载记录各原生归档、取消归档一次。最终仍未接入，无新建、删除或发消息。",
            )
        else:
            steps = []
            for f in host.frames:
                method, params = f.get("method"), f.get("params", {})
                if method == "thread/list" and params.get("cwd") == "/workspace":
                    assert not params["archived"] and params["useStateDbOnly"]
                    steps.append(method)
                if method == "fs/getMetadata":
                    assert params == {"path": "/workspace"}
                    steps.append(method)
            check(
                "FE13.lifecycle.link",
                steps == ["thread/list", "fs/getMetadata"] and host.linked,
                "提交时按当前账号复查所选常用目录，再查一次原生元数据，实返符号链接。",
            )
            check(
                "FE13.lifecycle.refused",
                not host.created
                and not host.calls("thread/start")
                and host.loaded == {ACTIVE}
                and host.saved == {ACTIVE, SAVED}
                and not {f.get("method") for f in host.frames}
                - READS
                - {"model/list", "fs/getMetadata", "thread/unsubscribe"},
                "原生创建零次。只有明确允许的读取和既有会话订阅，没有改名、改设置、发消息或代答。",
            )
        complete = True
    finally:
        if output.getvalue():
            report = json.loads(output.getvalue())
            if not complete:
                report.setdefault("failed", "native")
            print(json.dumps(dict(report, case=args.case, serviceChecks=checks), ensure_ascii=False))


if __name__ == "__main__":
    main()
