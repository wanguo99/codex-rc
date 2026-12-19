"""Assemble the public Linux tarball from a verified native candidate."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def assemble(candidate: Path, output: Path, root: Path, commit: str):
    executable = candidate / "codex-rc-linux-amd64"
    evidence = candidate / "evidence.json"
    report = json.loads(evidence.read_text(encoding="utf-8"))
    resources = report["resources"]
    platform = report["buildPlatform"]
    template = root / "examples/central.toml"
    service = root / "examples/linux/codex-rc.service"
    if (
        report["commit"] != commit
        or resources["commit"] != commit
        or report["trackedSourceModified"]
        or platform["system"] != "Linux"
        or platform["machine"] != "x86_64"
        or report["packageSha256"] != digest(executable)
        or report["packageBytes"] != executable.stat().st_size
        or resources["exampleSha256"] != digest(template)
    ):
        raise ValueError("Linux candidate evidence does not match the archive inputs.")
    output.mkdir(parents=True, exist_ok=True)
    archive = output / "codex-rc-linux-amd64.tar.gz"
    sums = output / "SHA256SUMS"
    if archive.exists() or sums.exists():
        raise FileExistsError("Use a new Linux release output directory.")
    with TemporaryDirectory(dir=output) as temp:
        staging = Path(temp)
        files = {
            "codex-rc": executable,
            "README.md": root / "examples/linux/README.md",
            "codex-rc.toml.example": template,
            "codex-rc.service": service,
            "evidence.json": evidence,
        }
        for name, source in files.items():
            target = staging / name
            shutil.copyfile(source, target)
            target.chmod(0o755 if name == "codex-rc" else 0o644)
        if digest(staging / "codex-rc") != report["packageSha256"]:
            raise ValueError("Candidate changed during staging.")
        (staging / "SHA256SUMS").write_text(
            "".join(f"{digest(staging / name)}  {name}\n" for name in files), encoding="ascii"
        )
        with tarfile.open(staging / archive.name, "w:gz") as tar:
            for name in (*files, "SHA256SUMS"):
                entry = tar.gettarinfo(staging / name, arcname=name)
                entry.uid = entry.gid = 0
                entry.uname = entry.gname = "root"
                entry.mode = 0o755 if name == "codex-rc" else 0o644
                with (staging / name).open("rb") as stream:
                    tar.addfile(entry, stream)
        (staging / "archive.sha256").write_text(
            f"{digest(staging / archive.name)}  {archive.name}\n", encoding="ascii"
        )
        (staging / archive.name).rename(archive)
        (staging / "archive.sha256").rename(sums)
    print(f"Created {archive.name} ({archive.stat().st_size} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root):
        parser.error("Use a clean committed checkout.")
    assemble(args.candidate, args.output, root, commit)


if __name__ == "__main__":
    main()
