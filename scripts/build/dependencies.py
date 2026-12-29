"""Dependency downloads are separate from network-disabled build jobs."""

import shutil

from .common import locked, private
from .containers import run


def npm(task, work, folder="/work/src/frontend"):
    cache = private(task.downloads / "npm")
    # npm verifies each installed package against the selected lockfile, even on cache hits.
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


def python(task, work, *, tests=False, candidate=False):
    cache = private(task.downloads)
    wheels = private(cache / "wheels")
    deps = "-r requirements.lock -r requirements-package-probe.txt"
    if tests:
        deps += " -r requirements-dev.txt"
    if candidate:
        deps += " -r requirements-test.txt"
    if not task.offline:
        with locked(wheels):
            run(
                task,
                work,
                "python -m pip wheel --prefer-binary --wheel-dir /cache/wheels " + deps,
                mounts=[(wheels, "/cache/wheels", True), (private(cache / "pip"), "/cache/pip", True)],
                env={"PIP_CACHE_DIR": "/cache/pip"},
                network=True,
                label="install",
            )
    install = """sed '/^--find-links /d' requirements.lock > /work/offline.lock
python -m venv /work/venv
export PIP_NO_INDEX=1 PIP_FIND_LINKS=/cache/wheels
/work/venv/bin/python -m pip install -q -r /work/offline.lock -r requirements-package-probe.txt"""
    if tests:
        install += " -r requirements-dev.txt"
    if candidate:
        install += "\n/work/venv/bin/python -m pip install -q --no-deps --target /work/test-client -r requirements-test.txt"
    run(
        task,
        work,
        install + "\n/work/venv/bin/python -m pip check",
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
