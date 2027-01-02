"""Run the fixed developer launcher against fake interpreters. Read two deployment examples as data."""

import argparse
import configparser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tomllib

from batch import BE, ROOT, git, read_pins, require, validate

MAIN = "315a1e8b986f4692015035fe19a591ed0c86f46a"
MATRICES = {
    "dc3b2d55a05ae1e7d5e245beead5f465daf20618": (
        "001",
        "50e85cde47bae57445075ea3f1a9763d4107434e02317da89fbd39ebadf30156",
    ),
    "cae2643a52434faa51f41bb3566dc2fc7e86dab3": (
        "007",
        "59ca50adfe042d10b999dbb90702586a1a637bbe538f25843c8865e282e9c448",
    ),
}
WRAPPER = "scripts/codex-rc"
INSTALLER = "scripts/install-shared-release.sh"
SERVICE = "examples/usr-local/codex-rc-frpc.service"
TEMPLATE = "examples/usr-local/frpc.toml"
SOURCES = {
    WRAPPER: "9d8475dd12af6d02bbea79d4b7c194b5f2c82e0c12b255705b5f495028e87345",
    INSTALLER: "69db8fbd5b27c2e59170ee6d850d207ea078fd4aa216562326b20c3ae4490086",
    SERVICE: "862e8d249b39400e8e8dd7669f4b30baab1452afd54c5343a02f4cf81a74cbd0",
    TEMPLATE: "938b100d1ca8ae9e9c083147ed575fcbfb63b90526c0c21d4f62803052e10d89",
}
REPO = "/case/rc demo"
VENV = REPO + "/.venv/bin/python"
FALLBACK = "/case/tools/python3"
ORIGINS = {
    "inside": (REPO, "./scripts/codex-rc"),
    "absolute": ("/case/other", REPO + "/scripts/codex-rc"),
    "relative": ("/case/other/space here", "../../rc demo/scripts/codex-rc"),
    "symlink": ("/case/other", "./entry"),
}
LITERALS = ["", "two words", "--key=value", "--", "中文", "line\nbreak", "*.txt", "$literal", "a'b", '"']
STUB = rb"""#!/bin/sh
set -eu
printf '%s\0' "$0" "$PWD" "$PYTHONPATH" "$#" "$@"
exit "$STUB_EXIT"
"""


def templates(unit, config):
    """Treat these frozen formats as text. No client or service manager is called."""
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.optionxform = str
    parsed.read_string(unit)
    data = tomllib.loads(config)
    base = "/usr/local/codex-rc/frpc"
    startup = [base + "/bin/frpc", "-c", base + "/config/frpc.toml"]
    service = parsed["Service"]
    return {
        "unitScope": not parsed.defaults()
        and set(parsed.sections()) == {"Unit", "Service", "Install"}
        and set(parsed["Unit"]) == {"Description", "After"}
        and parsed["Unit"]["After"].split() == ["network-online.target", "codex-rc.service"]
        and dict(parsed["Install"]) == {"WantedBy": "default.target"},
        "ownCommand": service["WorkingDirectory"] == base and service["ExecStart"].split() == startup,
        "ownRestart": dict(service)
        == dict(
            Type="simple",
            WorkingDirectory=base,
            ExecStart=" ".join(startup),
            Restart="on-failure",
            RestartSec="5",
            UMask="0077",
            NoNewPrivileges="true",
        ),
        "exampleOnly": set(data) == {"serverAddr", "serverPort", "auth", "transport", "proxies"}
        and data["serverAddr"] == "frps.example.invalid"
        and data["serverPort"] == 7000,
        "separateFile": data["auth"]
        == {
            "method": "token",
            "tokenSource": {"type": "file", "file": {"path": base + "/config/token"}},
        },
        "tls": data["transport"] == {"tls": {"enable": True}} and data["transport"]["tls"]["enable"] is True,
        "oneMapping": data["proxies"]
        == [
            dict(
                name="codex-rc-unified-7002", type="tcp", localIP="127.0.0.1", localPort=7002, remotePort=7002
            )
        ],
    }


def installation(text):
    """Check the reviewed declaration sites only. This is not a shell interpreter."""
    lines = [""] + text.splitlines()
    require(len(lines) == 68, "Review changed installer before using these positions")
    return {
        "fixedDestinations": lines[29:31]
        == ["command=/usr/local/sbin/codex-rc-release", "policy=/etc/sudoers.d/codex-rc-release"],
        "launcherOptions": lines[37:42]
        == [r"case \$# in", "  0) ;;", r'  1) [ "\$1" = --check ] || exit 2 ;;', "  *) exit 2 ;;", "esac"],
        "policyOptions": '%s "", %s --check\\n' in lines[48]
        and lines[48].endswith('"$delegate" "$owner" "$command" "$command" > "$work/policy"'),
        "checkBeforeCopy": lines[50] == 'visudo -cf "$work/policy"'
        and lines[52] == 'for name in "$command" "$policy"; do'
        and 'cmp -s "$name" "$work/launcher"' in lines[55]
        and 'cmp -s "$name" "$work/policy"' in lines[55]
        and "exit 1" in lines[55],
        "newFilesOnly": all(
            lines[n].startswith(f'if [ ! -e "${name}" ]; then install ')
            and lines[n].endswith(f"installed_{name}=1; fi")
            for n, name in ((60, "command"), (61, "policy"))
        ),
        "recheckAndCleanup": lines[62:67]
        == [
            "if ! visudo -c; then",
            '  [ "$installed_policy" = 0 ] || rm -f -- "$policy"',
            '  [ "$installed_command" = 0 ] || rm -f -- "$command"',
            "  exit 1",
            "fi",
        ],
    }


def fixture(folder, wrapper, layout):
    require(sha256(wrapper).hexdigest() == SOURCES[WRAPPER], "Unreviewed executable")
    require(layout in {"venv", "missing", "nonexec", "neither"}, "Unexpected layout")
    repo = folder / "rc demo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "backend").mkdir()
    (folder / "other/space here").mkdir(parents=True)
    (folder / "other/entry").symlink_to("../rc demo/scripts/codex-rc")
    for directory in (repo, folder / "other", folder / "other/space here"):
        (directory / "literal.txt").touch()
    files = [(repo / WRAPPER, wrapper, 0o700)]
    if layout != "neither":
        files.append((folder / "tools/python3", STUB, 0o700))
    if layout in {"venv", "nonexec"}:
        files.append((repo / ".venv/bin/python", STUB, 0o700 if layout == "venv" else 0o600))
    for path, data, mode in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)


def sandbox(folder, origin, args, code):
    cwd, entry = ORIGINS[origin]
    opts = [
        "/usr/bin/bwrap",
        "--die-with-parent",
        "--new-session",
        "--unshare-pid",
        "--unshare-net",
        "--clearenv",
        "--setenv",
        "PATH",
        "/case/tools:/bin",
        "--setenv",
        "STUB_EXIT",
        str(code),
        "--setenv",
        "PYTHONPATH",
        "/ignored",
    ]
    # No host PATH, account data, Python, client, real repository or writable fixture.
    for name, dest in (
        ("/usr/bin/dash", "/bin/sh"),
        ("/usr/bin/dirname", "/bin/dirname"),
        ("/usr/bin/readlink", "/bin/readlink"),
        ("/lib64/ld-linux-x86-64.so.2", None),
        ("/lib/x86_64-linux-gnu/libc.so.6", None),
        (folder, "/case"),
    ):
        opts.extend(["--ro-bind", name, dest or name])
    return subprocess.run(
        [*opts, "--remount-ro", "/", "--chdir", cwd, "--", entry, *args],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        env={"PATH": "/usr/bin:/bin"},
        timeout=10,
    )


def evaluate(job, layout, origin, args, code):
    absent = layout == "neither"
    expected = 127 if absent else code
    path = VENV if layout == "venv" else FALLBACK
    # NUL framing preserves empty strings, literal globs and embedded newlines.
    values = [path, ORIGINS[origin][0], REPO + "/backend", str(len(args) + 2), "-m", "codex_rc.cli", *args]
    raw = b"" if absent else b"".join(v.encode() + b"\0" for v in values)
    error_ok = job.stderr.endswith(b"exec: python3: not found\n") if absent else not job.stderr
    return dict(
        layout=layout,
        origin=origin,
        args=len(args),
        expectedExit=expected,
        exit=job.returncode,
        output=sha256(job.stdout).hexdigest(),
        outputMatches=job.stdout == raw,
        stderrBytes=len(job.stderr),
        stderrMatches=error_ok,
        matched=job.returncode == expected and job.stdout == raw and error_ok,
    )


def launcher(private, wrapper):
    rows = []
    for layout in ("venv", "missing", "nonexec", "neither"):
        folder = private / layout
        fixture(folder, wrapper, layout)
        cases = [(origin, args, 0) for origin in ORIGINS for args in ([], LITERALS)]
        if layout in ("venv", "missing"):
            cases.append(("absolute", LITERALS, 37))
        elif layout == "neither":
            cases = [("inside", [], 0)]
        for origin, args, code in cases:
            try:
                rows.append(evaluate(sandbox(folder, origin, args, code), layout, origin, args, code))
            except subprocess.TimeoutExpired:
                rows.append(
                    dict(
                        layout=layout,
                        origin=origin,
                        args=len(args),
                        expectedExit=127 if layout == "neither" else code,
                        timeout=True,
                        matched=False,
                    )
                )
    require(len(rows) == 27, "Missing launcher cases")
    return dict(scope="stub", cases=rows, matched=sum(row["matched"] for row in rows))


def reviewed_matrix(pins):
    require(pins[BE] in MATRICES, "Review new matrix")
    number, expected = MATRICES[pins[BE]]
    matrix = (ROOT / "docs/acceptance" / number / "matrix.json").read_bytes()
    require(sha256(matrix).hexdigest() == expected, "Wrong matrix")
    record = json.loads(matrix)
    require({k: v["commit"] for k, v in record["branches"].items()} == pins, "Wrong pins")
    return record


def run(pins, private):
    os.umask(0o077)
    require(__debug__ and os.geteuid() != 0, "Use an unprivileged account")
    private = private.absolute()
    require(
        private == private.resolve() and not private.is_relative_to(ROOT),
        "Use a new private directory outside the checkout",
    )
    validate(pins)
    require(pins["main"] == MAIN, "Review new main before executing")
    record = reviewed_matrix(pins)
    src = {path: git(ROOT, "show", MAIN + ":" + path) for path in SOURCES}
    require({path: sha256(data).hexdigest() for path, data in src.items()} == SOURCES, "Changed input")
    require(git(ROOT, "ls-tree", MAIN, WRAPPER).startswith(b"100755 blob "), "Launcher mode changed")
    private.mkdir(mode=0o700)
    static = {
        "F24-079": installation(src[INSTALLER].decode()),
        "F24-130": templates(src[SERVICE].decode(), src[TEMPLATE].decode()),
    }
    cases = {key: dict(scope="static", runtime="not-run", checks=checks) for key, checks in static.items()}
    trial = cases["F24-131"] = launcher(private, src[WRAPPER])
    result = dict(
        batch=record["batch"],
        main=MAIN,
        sources=SOURCES,
        harness=sha256(Path(__file__).read_bytes()).hexdigest(),
        features=cases,
    )
    with (private / "local-helpers.json").open("x", encoding="utf-8") as out:
        print(json.dumps(result, indent=2, sort_keys=True), file=out)
    print("F24-131", trial["matched"], "/", len(trial["cases"]), "F24-079 and F24-130 static only")
    return trial["matched"] == len(trial["cases"]) and all(all(values.values()) for values in static.values())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pins", type=Path)
    cli.add_argument("private", type=Path)
    args = cli.parse_args()
    raise SystemExit(0 if run(read_pins(args.pins), args.private) else 1)
