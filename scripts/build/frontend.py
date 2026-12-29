"""Build a clean Web tree once for each verifiable set of Web inputs."""

import json
import shutil
import tempfile
from pathlib import Path

from . import dependencies
from .artifacts import manifest, receipt, verify_web, web_key
from .common import Task, digest, fresh, locked, main, read, require, write
from .containers import image, run, workspace


def budget(text, refactored):
    marker = "PASS all clean-build size budgets" if refactored else "PASS local clean-build size budgets"
    data, sep, tail = text.rpartition(marker)
    require(sep and not tail.strip(), "Incomplete frontend size checks")
    checks = json.loads(data)
    extra = {}
    if refactored:
        full, indirect = checks.pop("full"), checks.pop("indirect")
        require(
            isinstance(indirect, list)
            and set(full) == {"workspace", "workspaceWithControllers"}
            and all(isinstance(n, int) and 0 <= n <= checks[k]["max"] for k, n in full.items()),
            "Incomplete dependency budget",
        )
        extra = {"full": full, "indirect": indirect}
    require("cleanDist" in checks and "workspaceWithControllers" in checks, "Missing required size checks")
    for name, check in checks.items():
        require(
            type(check["actual"]) is int
            and type(check["max"]) is int
            and 0 <= check["actual"] <= check["max"],
            f"Invalid or failed budget: {name}",
        )
    return {"checks": checks, **extra}


def generate(task, dest):
    with workspace(task, source=False) as work:
        web = work / "src/frontend"
        shutil.copytree(task.src / task.frontend, web)
        dependencies.npm(task, work)
        run(
            task,
            work,
            """npm --prefix frontend run build
node frontend/scripts/check-build-budget.mjs > /work/result/budget.txt""",
            env={"VITE_CODEX_RC_BUILD": task.data["sources"][task.frontend]["commit"]},
            label="compile",
        )
        refactored = task.frontend == "rust-frontend"
        report = budget((work / "result/budget.txt").read_text(), refactored)
        if refactored:
            shutil.copyfile(web / ".vite/budget-graph.json", dest / "budget-graph.json")
        assets = manifest(web / "dist")
        total = sum((web / "dist" / p).stat().st_size for p in assets["files"])
        require(report["checks"]["cleanDist"]["actual"] == total, "Budget used a different resource tree")
        shutil.copytree(web / "dist", dest / "dist")
        write(dest / "assets-manifest.json", assets)
        write(dest / "budget-report.json", report)
        lock = read(web / "package-lock.json")
        write(
            dest / "dependency-report.json",
            dict(
                version=read(web / "package.json")["version"],
                packages=len(lock["packages"]) - 1,
                lockSha256=digest(web / "package-lock.json"),
            ),
        )


def cache_files(folder, adaptive):
    expected = {"assets-manifest.json", "budget-report.json", "dependency-report.json"}
    if adaptive:
        expected.add("budget-graph.json")
    require({p.name for p in folder.iterdir()} == expected | {"dist"}, "Unexpected frontend cache member")
    hashes = {}
    for name in expected:
        path = folder / name
        require(not path.is_symlink() and path.is_file(), "Non-regular frontend receipt")
        hashes[name] = digest(path)
    return hashes


def build():
    task = Task().load()
    builder = image(task)
    cache_id = web_key(task, builder)
    adaptive = task.frontend == "rust-frontend"
    with receipt(task) as details, locked(task.cache / "web" / cache_id) as cache:
        artifact = cache / "complete"
        hit = artifact.exists()
        if not hit:
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                stage = Path(tmp)
                bundle = stage / "bundle"
                bundle.mkdir()
                generate(task, bundle)
                verify_web(bundle)
                write(stage / "proof.json", {"key": cache_id, "files": cache_files(bundle, adaptive)})
                stage.rename(artifact)
        bundle = artifact / "bundle"
        require(
            artifact.resolve() == artifact
            and bundle.resolve() == bundle
            and read(artifact / "proof.json") == {"key": cache_id, "files": cache_files(bundle, adaptive)},
            "Invalid frontend cache evidence",
        )
        assets = verify_web(bundle)
        fresh(task.result)
        shutil.copytree(bundle, task.result, dirs_exist_ok=True, symlinks=True)
        require(
            verify_web(task.result) == assets
            and cache_files(task.result, adaptive) == read(artifact / "proof.json")["files"],
            "Frontend cache changed during publication",
        )
        details.update(
            frontend=task.data["sources"][task.frontend],
            frontendSha256=assets["sha256"],
            frontendFiles=len(assets["files"]),
            image=builder,
            cacheKey=cache_id,
            cacheHit=hit,
        )
        write(task.result / "build-evidence.json", task.record(**details))
        print(f"{task.frontend}: {'reused' if hit else 'compiled'} {assets['sha256']}")


if __name__ == "__main__":
    main(build)
