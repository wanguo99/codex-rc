"""Assemble the selected server with the already verified frontend."""

import shutil

from . import dependencies
from .artifacts import copy_assets, export, frontend, receipt
from .common import Task, digest, fresh, main, read, require, write
from .containers import image, run, workspace


def python_service(task, assets):
    with workspace(task) as work:
        copy_assets(task, work / "src/frontend")
        dependencies.python(task, work)
        run(
            task,
            work,
            """python scripts/check-api-compat.py
python scripts/build-platform-probe.py /work/native --service --sqlite-library /opt/sqlite/libsqlite3.so.0
cp /work/native/{codex-rc,evidence.json} /work/result/""",
            label="assemble",
        )
        evidence = read(work / "result/evidence.json")
        require(
            evidence["commit"] == task.commit
            and evidence["verifiedWebFiles"] == len(assets["files"])
            and evidence["entry"] == "service"
            and evidence["help"]
            and evidence["maintenanceExitStatus"],
            "Incomplete Python service probe",
        )
        for name in ("codex-rc", "evidence.json"):
            shutil.copy2(work / "result" / name, task.result / name)
        return evidence["packageSha256"]


def assemble():
    task = Task().load()
    with receipt(task) as details:
        assets = read(frontend(task) / "assets-manifest.json")
        fresh(task.result)
        if task.rust:
            from .rust import build

            sha = build(task, assets)
            details.update(
                sourceCommit=task.data["sources"][task.backend]["commit"],
                webCommit=task.data["sources"][task.frontend]["commit"],
                buildProfile="build",
                sources=task.data["sources"],
                locks=task.data["locks"],
                packageInfoSha256=digest(task.result / "package-info.json"),
            )
        else:
            sha = python_service(task, assets)
        binary = task.result / "codex-rc"
        require(digest(binary) == sha and binary.stat().st_mode & 0o100, "Invalid server binary")
        details.update(
            frontend=task.data["sources"][task.frontend],
            backend=task.data["sources"][task.backend],
            frontendSha256=assets["sha256"],
            binarySha256=sha,
            binaryBytes=binary.stat().st_size,
            image=image(task, True),
        )
        write(task.result / "build-evidence.json", task.record(**details))
        if not (task.check / "candidate.json").exists():
            export(task, task.result)
        print(f"{task.backend}: embedded {assets['sha256']} in {sha}")


if __name__ == "__main__":
    main(assemble)
