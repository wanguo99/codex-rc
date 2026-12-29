"""Build and run the native packaging probe in a clean working directory."""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter


def require_clean(result):
    """Don't ship a bundle which warns even when invoked successfully."""
    if result.returncode:
        sys.stderr.write(result.stderr.decode("utf-8", errors="replace"))
        result.check_returncode()
    if result.stderr.strip():
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip())


def reject_image_math(archive):
    """Check both bundled Python modules and shared libraries before starting the binary."""
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    for name in (*modules, *archive.toc):
        if re.search(r"(?:^|[./\\])(?:ImageMath|_imagingmath)(?:\.|$)", name):
            raise RuntimeError("Unexpected Pillow ImageMath in the Linux executable")


def verify_web(archive, assets):
    """Check the bytes PyInstaller will extract, including compressed representations."""
    expected = {
        "web/" + path.relative_to(assets).as_posix(): path for path in assets.rglob("*") if path.is_file()
    }
    actual = {name for name in archive.toc if name.startswith("web/")}
    if actual != expected.keys():
        raise RuntimeError("The embedded Web file list does not match the staged assets")
    for name, path in expected.items():
        if archive.extract(name) != path.read_bytes():
            raise RuntimeError(f"Incorrect embedded Web file: {name}")
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--service", action="store_true", help="Build the complete portable Codex RC entry point"
    )
    parser.add_argument(
        "--candidate", action="store_true", help="Build Codex RC with the staged portable release assets"
    )
    parser.add_argument("--desktop", action="store_true", help="Build the windowed Windows controller.")
    parser.add_argument("--frontend", choices=("frontend", "rust-frontend"), default="frontend")
    parser.add_argument("--source", type=Path, help="Use the declared predecessor checkout.")
    parser.add_argument("--sqlite-library", type=Path, help="Embed a verified Linux libsqlite3.so.0.")
    args = parser.parse_args()
    if args.desktop and (sys.platform != "win32" or args.service or args.candidate or args.source):
        parser.error("--desktop requires a native Windows build from the current source")
    root = args.source.resolve(strict=True) if args.source else Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    assets = root / args.frontend / "dist"
    if not (assets / "index.html").is_file():
        parser.error("Build frontend/dist before packaging")
    service = args.service or args.candidate
    name, entry = (
        ("codex-rc", "platform-central-entry.py")
        if service
        else ("codex-rc-platform-probe", "platform-package-probe.py")
    )
    if args.candidate:
        if not (assets / "portable-release.json").is_file():
            parser.error("Prepare the portable release assets before packaging")
        name += "-windows-amd64" if sys.platform == "win32" else "-linux-amd64"
    if args.desktop:
        name, entry = "codex-rc-desktop", "platform-desktop-entry.py"
    # AsyncSSH 2.25 registers these modules via importlib during import.
    algorithms = ("sk_eddsa", "sk_ecdsa", "eddsa", "ecdsa", "rsa", "dsa", "kex_dh", "kex_rsa")
    hidden_imports = [f"--hidden-import=asyncssh.{module}" for module in algorithms]
    if sys.platform == "win32":
        # Native file metadata and Windows SSH dependencies can load this helper dynamically.
        hidden_imports += ["--hidden-import", "win32timezone"]
    extras = ["--windowed"] if args.desktop else []
    if sys.platform == "linux":
        # Only the RC host adapter uses iphlpapi. Windows SSH is platform independent.
        extras += ["--exclude-module", "codex_rc.platform.windows"]
        # ImageMath is unused and affected by CVE-2026-137940.
        extras += ["--exclude-module", "PIL.ImageMath", "--exclude-module", "PIL._imagingmath"]
    example_digest = None
    if args.candidate:
        # Use the committed template bytes on both hosts, independent of the
        # native Git checkout's line ending conversion.
        public_example = output / "build" / "public-example" / "central.toml"
        public_example.parent.mkdir(parents=True, exist_ok=True)
        example = subprocess.check_output(["git", "show", "HEAD:examples/central.toml"], cwd=root)
        public_example.write_bytes(example)
        example_digest = hashlib.sha256(example).hexdigest()
        extras += ["--add-data", f"{public_example}:examples"]
        for file in (
            "install-github-update.py",
            "github-release.pub",
            "binary-release.py",
            "github-update.py",
            "publish-central.py",
        ):
            extras += ["--add-data", f"{root / 'scripts' / file}:updater"]
        for file in ("web_identity.py", "update_state.py"):
            extras += ["--add-data", f"{root / 'backend/codex_rc/server' / file}:updater"]
    # PyInstaller logs its startup banner before parsing command-line flags.
    # PyInstaller traverses a set when ordering base_library.zip. Stabilize
    # that order only in the bundler, leaving the service and tests unchanged.
    build_environment = os.environ | {"PYI_LOG_LEVEL": "WARN", "PYTHONHASHSEED": "1"}
    sqlite_version = None
    if args.sqlite_library:
        sqlite_path = args.sqlite_library.resolve(strict=True)
        if sys.platform != "linux" or sqlite_path.name != "libsqlite3.so.0":
            parser.error("--sqlite-library requires a Linux libsqlite3.so.0.")
        extras += ["--add-binary", f"{sqlite_path}:."]
        paths = [str(sqlite_path.parent), build_environment.get("LD_LIBRARY_PATH", "")]
        build_environment["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, paths))
        version_function = ctypes.CDLL(str(sqlite_path)).sqlite3_libversion
        version_function.restype = ctypes.c_char_p
        sqlite_version = version_function().decode("ascii")
    bundle = subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--name",
            name,
            "--distpath",
            str(output),
            "--workpath",
            str(output / "build"),
            "--specpath",
            str(output / "build"),
            "--paths",
            str(root / "backend"),
            "--add-data",
            f"{assets}:web",
            *extras,
            *hidden_imports,
            str(root / "scripts" / entry),
        ],
        cwd=root,
        env=build_environment,
        stderr=subprocess.PIPE,
    )
    require_clean(bundle)
    suffix = ".exe" if sys.platform == "win32" else ""
    executable = output / (name + suffix)
    if sys.platform == "linux":
        from PyInstaller.archive.readers import CArchiveReader

        archive = CArchiveReader(str(executable))
        reject_image_math(archive)
        embedded = verify_web(archive, assets)
    if args.desktop:
        if not executable.is_file() or not executable.stat().st_size:
            raise RuntimeError("The Windows desktop package was not created.")
        return
    environment = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        environment.pop(key, None)
    with TemporaryDirectory(prefix="codex-rc-native-中文 ") as temp:
        # Keep the working directory and unpack location outside the checkout.
        environment["TEMP" if sys.platform == "win32" else "TMPDIR"] = temp
        if sys.platform == "win32":
            environment["TMP"] = temp
        start = perf_counter()
        command = [executable, "--help"] if service else [executable]
        result = subprocess.run(command, cwd=temp, env=environment, capture_output=True, timeout=70)
        require_clean(result)
        if service:
            if b"--data-dir" not in result.stdout or b"--check" not in result.stdout:
                raise RuntimeError("The packaged Codex RC command did not start.")
            maintenance = subprocess.run(
                [executable, "reconcile-restore", "--inspect", "--restore-dir", Path(temp) / "missing"],
                cwd=temp,
                env=environment,
                capture_output=True,
                timeout=70,
            )
            if maintenance.returncode != 1 or b"Recovery state unavailable." not in maintenance.stderr:
                raise RuntimeError("The packaged maintenance command did not preserve its failure status.")
            evidence = {"entry": "service", "help": True, "maintenanceExitStatus": True}
            if args.candidate:
                report = subprocess.run(
                    [executable, "--package-info"],
                    cwd=temp,
                    env=environment,
                    capture_output=True,
                    timeout=70,
                )
                require_clean(report)
                evidence["resources"] = json.loads(report.stdout)
                evidence["sqliteVersion"] = evidence["resources"].pop("sqliteVersion")
                if (
                    evidence["resources"]["updateKeySha256"]
                    != hashlib.sha256((root / "scripts/github-release.pub").read_bytes()).hexdigest()
                ):
                    raise RuntimeError("Unexpected embedded update key")
                if evidence["resources"]["exampleSha256"] != example_digest:
                    raise RuntimeError("The embedded example does not match its committed source.")
                if sqlite_version and evidence["sqliteVersion"] != sqlite_version:
                    raise RuntimeError("The candidate did not load the selected bundled SQLite runtime.")
        else:
            evidence = json.loads(result.stdout)
        if sys.platform == "linux":
            evidence["verifiedWebFiles"] = embedded
        evidence["coldRunSeconds"] = round(perf_counter() - start, 3)
    with executable.open("rb") as stream:
        evidence["packageSha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    evidence["packageBytes"] = executable.stat().st_size
    evidence["buildDependencies"] = {
        name: version(name)
        for name in (
            "PyInstaller",
            "pyinstaller-hooks-contrib",
            "fastapi",
            "uvicorn",
            "asyncssh",
            "websockets",
        )
    }
    if args.candidate:
        evidence["buildPlatform"] = {
            "system": platform.system(),
            "machine": platform.machine(),
            "libc": platform.libc_ver(),
        }
    evidence["commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    evidence["trackedSourceModified"] = bool(
        subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, text=True)
    )
    if args.candidate and (
        evidence["trackedSourceModified"] or evidence["resources"]["commit"] != evidence["commit"]
    ):
        raise RuntimeError("A candidate must use its clean, committed source and matching frontend.")
    report = json.dumps(evidence, indent=2, sort_keys=True)
    (output / "evidence.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
