"""Check the exact dependencies of an installed build environment, without network access."""

from importlib import metadata
from importlib.util import find_spec
from pathlib import Path
import runpy
import sqlite3
import sys

from .common import read, require


def python_inventory(root, mode):
    """Check the active runtime lock and only the tools installed in this environment."""
    require(mode in {"runtime", "tests", "candidate", "rust-offline"}, "Unknown dependency set")
    # The standalone offline tool may only have pip's vendored packaging.
    if not getattr(find_spec("packaging"), "origin", None):
        import pip

        sys.path.append(str(Path(pip.__file__).parent / "_vendor"))
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    def pins(filename):
        for line in (root / filename).read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if filename == "requirements-dev.txt" and line == "-r requirements-test.txt":
                continue  # Checked separately in the same environment.
            dep = Requirement(line)
            if dep.marker and not dep.marker.evaluate():
                continue
            (pin,) = dep.specifier
            require(pin.operator == "==" and "*" not in pin.version, f"Unpinned dependency: {dep.name}")
            yield canonicalize_name(dep.name), pin.version

    policy = runpy.run_path(str(root / "scripts/audit-dependencies.py"))
    runtime = policy["locked_versions"]()
    require(runtime, "No active Python dependencies")
    for name, version in pins("requirements.txt"):
        require((name, version) in runtime, f"Runtime dependency outside lock: {name}=={version}")

    wanted = set(runtime)
    if mode != "rust-offline":
        wanted.update(pins("requirements-package-probe.txt"))
    if mode in {"tests", "rust-offline"}:
        wanted.update(pins("requirements-test.txt"))
        for name, version in pins("requirements-dev.txt"):
            # The standalone offline builder does not ship the online scanner.
            if mode != "rust-offline" or name != "pip-audit":
                wanted.add((name, version))
    for name, version in sorted(wanted):
        actual = metadata.version(name)
        require(actual == version, f"Installed Python version mismatch for {name}: {actual} != {version}")
    if mode == "candidate":
        # The package probe installs the test client separately from the runtime venv.
        installed = {
            (canonicalize_name(dist.name), dist.version)
            for dist in metadata.distributions(path=[str(root.parent / "test-client")])
        }
        require(installed == set(pins("requirements-test.txt")), "Installed test client differs from lock")
    require(sqlite3.sqlite_version == "3.54.1", "Unexpected SQLite runtime")


def npm_inventory(web):
    """Require exact direct pins in both the root declaration and resolved lock entries."""
    pkg = read(web / "package.json")
    lock = read(web / "package-lock.json")
    packages = lock["packages"]
    require(lock["lockfileVersion"] == 3 and len(packages) > 1, "Invalid npm lock")
    for field in ("name", "version", "dependencies", "devDependencies"):
        require(packages[""][field] == pkg[field], f"npm lock mismatch for {field}")
    direct = {}
    for field in ("dependencies", "devDependencies"):
        for name, version in pkg[field].items():
            resolved = packages.get("node_modules/" + name, {}).get("version")
            require(isinstance(version, str) and version == resolved, f"npm version mismatch for {name}")
            direct[name] = version
    return direct


def npm_installed(web, direct):
    for name, version in direct.items():
        folder = web / "node_modules" / name
        require(folder.resolve().is_relative_to(web / "node_modules"), f"Unexpected npm path for {name}")
        installed = read(folder / "package.json")
        require(
            installed.get("name") == name and installed.get("version") == version,
            f"Installed npm version mismatch for {name}: expected {version}",
        )


if __name__ == "__main__":
    python_inventory(Path.cwd(), sys.argv[1])
