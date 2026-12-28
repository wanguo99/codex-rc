r"""List or replay isolated FE9 terminal fixtures. Output one JSON object per trial.

    python -B scripts/frontend_acceptance/terminal_scenarios.py list
    python -B scripts/frontend_acceptance/terminal_scenarios.py run --backend python \
        --engine firefox --scenario detach --viewport narrow

Rust requires --rust-binary pointing to the local executable embedding frontend/dist.
Only the two disabled-terminal scenarios support Rust. No URL or credentials are accepted.
"""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
BASE = Path("scripts/frontend_acceptance")
ENGINES = ("chromium", "firefox", "webkit")
VIEWS = {"desktop": ("mouse", 1360, 840), "narrow": ("touch", 390, 844)}
GUARD = "FE3.account.scope"


class Scenario(NamedTuple):
    # W23 suffixes, inclusive ranges. Repeated checks matter. No desktop means
    # narrow only. An omitted narrow column inherits the desktop checks.
    desktop: str | None
    narrow: str | None = None
    setting: str = ""


SCENARIOS = {
    "asset.expired": Scenario("11 85-86", setting="FE9_ASSET=expired"),
    "asset.failed": Scenario("8", setting="FE9_ASSET=failed"),
    "asset.held": Scenario("7 9-10 62 85-86", setting="FE9_ASSET=held"),
    "authority": Scenario("115-116 130"),
    "binding.account": Scenario("15", setting="FE9_BINDING=account"),
    "binding.config": Scenario("14", setting="FE9_BINDING=config"),
    "block": Scenario("80-82", "80 83"),
    "cancel": Scenario("98-100"),
    "candidate": Scenario(None, "397 631-640 643-645 665-670"),
    "chords": Scenario(None, "176 185-188 217 261-328"),
    "clipboard": Scenario("200 203 207-216 218-226", "201 203 207-216 218-226"),
    "consumer": Scenario("17-18 71-72 101"),
    "control_only": Scenario("5"),
    "controls": Scenario("673-674", "359-361 378-393 399 405-406"),
    "detach": Scenario("104 121 123 127", "104 121 394 398 400-403"),
    "fault": Scenario("79 102-103 105-107 110-113 122", "79 102-103 105-107 110-113 122 396"),
    "flow": Scenario("64-65 73-74 145 147-151", "64-65 73-74 145 147-148"),
    "inspect.late": Scenario("375-376", setting="FE9_OBSERVATION=late"),
    "inspect.timeout": Scenario("33 329 372-374"),
    "keys": Scenario(None, "453-461 463-630"),
    "lifetime": Scenario("6 12 24 26 55 60 68 244-247 250 367 377", "6 12 24 26 55 60 68 367 377"),
    "main.off": Scenario("1"),
    "main.persistent": Scenario(
        "1 3 43 66 70 70 92-93 120 124 124-125 128-129 206",
        "1 4 43 66 70 70 92-93 120 124 124-125 128-129 206",
    ),
    "main.revoked": Scenario("1 3 43 59 70", "1 4 43 59 70"),
    "main.temporary": Scenario("1 3 43 67 70 124 124-126", "1 4 43 67 70 124 124-126"),
    "menu": Scenario("29-30 358 362 365-366 368-369", "29-30 358 362-364 368-369"),
    "native": Scenario(None, "152-175 257"),
    "notice": Scenario("354-355"),
    "paste_order": Scenario(
        "204 254-256 258-260 330-332 656",
        "205 254-255 258-260 330-331 333 350-351 647-653 655 657-659 675-676",
    ),
    "renderer": Scenario("61"),
    "replaced": Scenario("96-97 108 117-119"),
    "resume": Scenario("192-193 195 197-198 202 357", "192 194 197-199 202 654 660-664 671-672"),
    "scope.capacity": Scenario("53", setting="FE9_SCOPE=capacity"),
    "scope.epoch": Scenario("36", setting="FE9_SCOPE=epoch"),
    "scope.switch": Scenario("13 31", setting="FE9_SCOPE=switch"),
    "selection": Scenario("227-236", "237-243"),
    "selection_guard": Scenario("253 356", "253 334-337"),
    "shortcuts": Scenario(None, "177-184 189-191 410-452 462"),
    "slots.existing": Scenario(
        "41 44-48 50-51 54 63 87-89 95 114", "40-41 54 63 87 114 339-343 345-349", setting="FE9_EXISTING=1"
    ),
    "slots.new": Scenario(
        "41 44-47 49 51-52 54 57-58 63 87-89 95", "40-41 54 57 63 87 338-342 344 346-349 404"
    ),
    "status.simulated": Scenario("2 56 69 75-78 90-91 94 109", "2 56 69 75-78 90-91 94 109 395"),
    "status.off": Scenario("2"),
    "summary": Scenario("19-23 25 34 370-371"),
    "viewport": Scenario("131 133-137 248-249 251-252", "131-132 138-144 146 407-409 641-642 646"),
}


def interactions(ranges):
    for piece in ranges.split():
        start, _, end = piece.partition("-")
        for n in range(int(start), int(end or start) + 1):
            yield f"W23-{n:03}"


class Trial(NamedTuple):
    scenario: str
    backend: str
    engine: str
    viewport: str

    @property
    def mode(self):
        return "off" if self.scenario.endswith(".off") else "simulation"

    @property
    def script(self):
        entry = self.scenario.split(".")[0]
        return BASE / ("terminal_pair.py" if entry == "main" else f"terminal_{entry}_pair.py")

    def arguments(self, binary="$RUST_BINARY"):
        if self.backend == "rust":
            if self.mode != "off":
                raise ValueError("Rust requires disabled terminals")
            args = ["--rust-binary", str(binary)]
        elif self.mode == "off":
            args = [] if self.scenario == "main.off" else ["--off"]
        else:
            args = ["--simulation"]
            if self.scenario.startswith("main."):
                args.append(self.scenario.split(".")[1])
        return args + (["--narrow"] if self.viewport == "narrow" else [])

    def settings(self):
        config = {"PLAYWRIGHT_BROWSER": self.engine}
        if setting := SCENARIOS[self.scenario].setting:
            key, value = setting.split("=")
            config[key] = value
        return config

    def expected(self):
        spec = SCENARIOS[self.scenario]
        ranges = spec.desktop if self.viewport == "desktop" else spec.narrow or spec.desktop
        view = VIEWS[self.viewport][0]
        ids = list(interactions(ranges))
        if self.scenario == "paste_order" and view == "mouse" and self.engine == "chromium":
            ids.extend(["W23-352", "W23-353"])
        if self.scenario == "main.off":
            ids.extend(["FE9-off-menu", "FE9-off-transport"])
        if self.scenario == "selection":
            ids.append("FE9.copy.counts")
        # Two scenarios open an independent client in the opposite viewport.
        peer = "touch" if view == "mouse" else "mouse"
        other = []
        if self.scenario == "main.persistent":
            ids.append("FE9-peer-survivor")
            other = [*interactions("1 4 16 28 32 42" if peer == "touch" else "1 3 16 27 32 42"), GUARD]
        elif self.scenario == "main.revoked":
            other = ["W23-001", "FE9-revoke-target", GUARD]
        return Counter([(view, k) for k in [*ids, GUARD]] + [(peer, k) for k in other])


def trials():
    for name, spec in SCENARIOS.items():
        for backend in ("python", "rust"):
            if backend == "rust" and not name.endswith(".off"):
                continue
            for engine in ENGINES:
                for view in VIEWS:
                    if view == "narrow" or spec.desktop:
                        yield Trial(name, backend, engine, view)


def build_info(dist):
    """Match runtime_pair.verify_dist's public and compressed manifests locally."""
    plain, encoded = hashlib.sha256(), hashlib.sha256()
    count = 0
    copies = {"br": 0, "gzip": 0}
    for path in sorted(dist.rglob("*")):
        if not path.is_file() or path.suffix in (".br", ".gz"):
            continue
        name = path.relative_to(dist).as_posix()
        if name not in ("index.html", "sw.js", "manifest.webmanifest") and not name.startswith(
            ("assets/", "icons/")
        ):
            continue
        count += 1
        plain.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
        for key, suffix in (("br", ".br"), ("gzip", ".gz")):
            file = path.with_name(path.name + suffix)
            if file.is_file():
                encoded.update((name + suffix).encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
                copies[key] += 1
        if copies["br"] != copies["gzip"]:
            raise ValueError("Missing compressed variant")
    if not (dist / "index.html").is_file() or count < 2 or not copies["br"]:
        raise ValueError("Incomplete frontend/dist")
    return dict(
        publicFiles=count,
        compressedFiles=copies,
        manifestSha256=plain.hexdigest(),
        compressedSha256=encoded.hexdigest(),
    )


def verify(trial, build, data):
    """Accept only a complete fixture report and return metadata, never page content."""
    errors = {"failed", "line", "kind", "boundary", "rejected", "error"}
    if not isinstance(data, dict) or data.keys() & errors:
        raise ValueError("fixture")
    version = data.get("browserVersion")
    if (
        data.get("backend") != trial.backend
        or data.get("engine") != trial.engine
        or not isinstance(version, str)
        or not re.fullmatch(r"\d+(?:\.\d+){1,4}", version)
    ):
        raise ValueError("identity")
    if any(data.get(key) != value for key, value in build.items()):
        raise ValueError("build")
    expected = trial.expected()
    checks = data.get("checks")
    if not isinstance(checks, list) or len(checks) != expected.total():
        raise ValueError("count")
    scripts = {trial.script.with_suffix(".mjs"), BASE / "registry_fixture.mjs"}
    sources = {p: (ROOT / p).read_text().splitlines() for p in scripts}
    views = {method: dict(width=w, height=h) for method, w, h in VIEWS.values()}
    result = []
    for item in checks:
        if not isinstance(item, dict):
            raise ValueError("check")
        key, method, site = item.get("id"), item.get("input"), item.get("check")
        if not isinstance(key, str) or not isinstance(method, str) or expected[method, key] <= 0:
            raise ValueError("id")
        expected[method, key] -= 1
        if (
            item.get("viewport") != views[method]
            or not isinstance(item.get("scope"), str)
            or not item["scope"].strip()
        ):
            raise ValueError("viewport")
        path = BASE / "registry_fixture.mjs" if key == GUARD else trial.script.with_suffix(".mjs")
        if not isinstance(site, str) or not re.fullmatch(re.escape(str(path)) + r":[1-9]\d{0,5}", site):
            raise ValueError("source")
        number = int(site.rsplit(":", 1)[1])
        if number > len(sources[path]) or not re.search(r"\bcheck\(", sources[path][number - 1]):
            raise ValueError("source")
        result.append(dict(id=key, input=method, check=site))
    return dict(browserVersion=version, checks=result, **build)


def execute(trial, build, binary):
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "XDG_RUNTIME_DIR", "PLAYWRIGHT_BROWSERS_PATH")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(trial.settings(), PYTHONPATH="backend:scripts:tests", PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-B", str(trial.script), *trial.arguments(binary)]
    # The browser can print a passing report before the mock SSH side checks
    # all frames. Never credit a report until the Python child has exited.
    try:
        child = subprocess.run(
            cmd,
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )
    except subprocess.TimeoutExpired:
        return dict(ok=False, error="timeout")
    except OSError:
        return dict(ok=False, error="launch")
    if child.returncode:
        return dict(ok=False, error="child", exitCode=child.returncode)
    try:
        report = json.loads(child.stdout)
    except (ValueError, RecursionError):
        return dict(ok=False, error="json", exitCode=0)
    try:
        return dict(ok=True, exitCode=0, **verify(trial, build, report))
    except (OSError, UnicodeError):
        return dict(ok=False, error="source", exitCode=0)
    except ValueError as exc:
        return dict(ok=False, error=str(exc), exitCode=0)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False
    )
    parser.add_argument("action", choices=("list", "run"))
    parser.add_argument("--backend", choices=("python", "rust"))
    parser.add_argument("--engine", choices=(*ENGINES, "all"))
    parser.add_argument(
        "--scenario",
        choices=("all", "off", "simulation", *SCENARIOS),
        metavar="NAME",
        help="all, off, simulation or a scenario name from list",
    )
    parser.add_argument("--viewport", choices=(*VIEWS, "all"))
    parser.add_argument("--rust-binary", type=Path)
    args = parser.parse_args(argv)
    run = args.action == "run"
    if run and not all((args.backend, args.engine, args.scenario, args.viewport)):
        parser.error("run requires --backend, --engine, --scenario and --viewport")
    selected = [
        t
        for t in trials()
        if (args.backend is None or args.backend == t.backend)
        and args.engine in (None, "all", t.engine)
        and args.viewport in (None, "all", t.viewport)
        and args.scenario in (None, "all", t.mode, t.scenario)
    ]
    if not selected:
        parser.error("No supported trials for this selection")
    if bool(args.rust_binary) != (run and args.backend == "rust"):
        parser.error("Specify --rust-binary only and always for a Rust run")
    binary = args.rust_binary
    if binary:
        if not binary.is_file() or not os.access(binary, os.X_OK):
            parser.error("Expected an executable local Rust fixture binary")
        binary = binary.resolve()
    if run:
        try:
            build = build_info(ROOT / "frontend/dist")
        except (ValueError, OSError):
            parser.error("Build frontend/dist including compressed assets first")
    for t in selected:
        row = dict(
            **t._asdict(),
            mode=t.mode,
            script=str(t.script),
            args=t.arguments(),
            env=t.settings(),
            expectedChecks=t.expected().total(),
        )
        if run:
            row.update(execute(t, build, binary))
        print(json.dumps(row, separators=(",", ":")), flush=True)
        if run and not row["ok"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
