"""Dependency downloads are separate from network-disabled build jobs."""

import os
from pathlib import Path
import shutil
import tempfile

from .common import digest, key, locked, private, read, require, write
from .containers import image, run
from .dependency_checks import npm_installed, npm_inventory


def npm(task, work, folder="/work/src/frontend"):
    web = work / Path(folder).relative_to("/work")
    direct = npm_inventory(web)
    cache = private(task.downloads / "npm")
    with locked(cache):
        run(
            task,
            work,
            'npm --prefix "$WEB" ci --prefer-offline --no-audit --no-fund',
            env={"WEB": folder, "npm_config_cache": "/cache/npm"},
            network=not task.offline,
            label="install",
            mounts=[(cache, "/cache/npm", True)],
        )
    npm_installed(web, direct)


def wheel_files(folder):
    require(folder.is_dir() and folder.resolve() == folder, "Unsafe Python wheel directory")
    files = {}
    for wheel in folder.iterdir():
        require(
            wheel.is_file() and not wheel.is_symlink() and wheel.suffix == ".whl",
            "Unexpected member in Python wheel cache",
        )
        files[wheel.name] = digest(wheel)
    require(files, "Empty Python wheel cache")
    return files


def wheelhouse(task, work, tests, candidate):
    """Publish a wheel set only after pip finished. Never share a virtual environment."""
    cache = private(task.downloads)
    root = private(cache / "wheels")
    requirements = ["requirements.lock", "requirements-package-probe.txt"]
    if tests:
        requirements.append("requirements-dev.txt")
    if candidate:
        requirements.append("requirements-test.txt")
    inputs = {name: task.data["locks"][name] for name in requirements}
    if tests:
        # requirements-dev.txt includes the separate test-client lock.
        inputs["requirements-test.txt"] = task.data["locks"]["requirements-test.txt"]
    identity = key("wheels-v1", image(task), inputs)
    complete = root / identity
    with locked(root):
        if not os.path.lexists(complete):
            if task.offline:
                # An operator can also supply a flat wheelhouse for disconnected builds.
                wheels = list(root.glob("*.whl"))
                require(
                    wheels and all(w.is_file() and not w.is_symlink() for w in wheels),
                    "Missing offline Python wheels for the selected image and requirements",
                )
                return root
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                stage = Path(tmp)
                files = private(stage / "files")
                run(
                    task,
                    work,
                    "python -m pip wheel --prefer-binary --wheel-dir /cache/wheels "
                    + " ".join("-r " + name for name in requirements),
                    mounts=[(files, "/cache/wheels", True), (private(cache / "pip"), "/cache/pip", True)],
                    env={"PIP_CACHE_DIR": "/cache/pip"},
                    network=True,
                    label="install",
                )
                write(stage / "proof.json", dict(key=identity, files=wheel_files(files)))
                stage.rename(complete)
        else:
            print(f"Rechecking Python wheels {identity}", flush=True)
        files = complete / "files"
        require(
            complete.resolve() == complete
            and read(complete / "proof.json") == dict(key=identity, files=wheel_files(files)),
            "Invalid Python wheel cache: " + identity,
        )
        return files


def python(task, work, *, tests=False, candidate=False):
    wheels = wheelhouse(task, work, tests, candidate)
    install = """sed '/^--find-links /d' requirements.lock > /work/offline.lock
python -m venv /work/venv
export PIP_NO_INDEX=1 PIP_FIND_LINKS=/cache/wheels
/work/venv/bin/python -m pip install -q -r /work/offline.lock -r requirements-package-probe.txt"""
    if tests:
        install += " -r requirements-dev.txt"
    if candidate:
        install += "\n/work/venv/bin/python -m pip install -q --no-deps --target /work/test-client -r requirements-test.txt"
    mode = "tests" if tests else "candidate" if candidate else "runtime"
    run(
        task,
        work,
        install
        + "\n/work/venv/bin/python -m pip check"
        + f"\n/work/venv/bin/python -B -m scripts.build.dependency_checks {mode}",
        mounts=[(wheels, "/cache/wheels", False)],
        label="python",
    )


def browsers(task, work, web="frontend"):
    cache = private(task.downloads / "browsers")
    with locked(cache):
        run(
            task,
            work,
            '"$WEB/node_modules/.bin/playwright" install --only-shell chromium',
            env={
                "WEB": web,
                "PLAYWRIGHT_BROWSERS_PATH": "/cache/browsers",
                "PLAYWRIGHT_SKIP_BROWSER_GC": "1",
            },
            mounts=[(cache, "/cache/browsers", True)],
            network=not task.offline,
            label="install",
        )
        shutil.copytree(cache, work / "browsers", symlinks=True)
