"""Build and run the native packaging probe in a clean working directory."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    assets = root / "frontend" / "dist"
    if not (assets / "index.html").is_file():
        parser.error("Build frontend/dist before packaging")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--name",
            "codex-rc-platform-probe",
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
            str(root / "scripts" / "platform-package-probe.py"),
        ],
        cwd=root,
        check=True,
    )
    suffix = ".exe" if sys.platform == "win32" else ""
    executable = output / ("codex-rc-platform-probe" + suffix)
    environment = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        environment.pop(key, None)
    with TemporaryDirectory(prefix="codex-rc-native-中文 ") as temp:
        # Keep the working directory and unpack location outside the checkout.
        environment["TEMP" if sys.platform == "win32" else "TMPDIR"] = temp
        if sys.platform == "win32":
            environment["TMP"] = temp
        start = perf_counter()
        result = subprocess.run([executable], cwd=temp, env=environment, capture_output=True, timeout=70)
        if result.returncode:
            sys.stderr.buffer.write(result.stderr)
            result.check_returncode()
        evidence = json.loads(result.stdout)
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
    evidence["commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    evidence["trackedSourceModified"] = bool(
        subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root, text=True)
    )
    report = json.dumps(evidence, indent=2, sort_keys=True)
    (output / "evidence.json").write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
