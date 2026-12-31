"""Attest the partial 023 B/D matrix and run SSH and service cross-checks using pinned selectors."""

from argparse import ArgumentParser
import json
from pathlib import Path
from types import SimpleNamespace

from batch import ROOT, read_pins, require
from candidate_controls import bound
import decision_022
import decision_service_results as reader
import decision_services as driver
from evidence import context, checked_group
from scripts.build.common import digest
import ssh_021

ID = "9c1010a622fe47028f65f421caf1ce2a"
LOCK = "1d49eeb2ecb2b722dcbef20207900e481128938a1acd65b0217b21c9886e24f9"
DOC = ROOT / "docs/acceptance/023"
FIRST_SELECTOR = "13fe68006ddb8923ad955e854c241afcaa6ca5cc63eb986149eb642ec8c415bf"
FIRST_ATTEMPTS = {
    "ssh": "c5e08daf480d42d582021b5c982f2a2d",
    "service": "80d22ed944874897af24acc9a678f702",
}


def selector(kind, attempt):
    # Only the two already archived attempts used the pre-read-fix executable.
    return FIRST_SELECTOR if FIRST_ATTEMPTS[kind] == attempt else digest(Path(__file__))


def fixed(batch):
    pins = ROOT / "integration/batches/023.json"
    require(batch == "023" and digest(pins) == LOCK, "Wrong 023 selector")
    return read_pins(pins)


def attest(matrix):
    pins = fixed("023")
    source = context(matrix, pins)
    version, _, freeze = source
    require(
        version["batch"] == ID
        and version == reader.load(DOC / "versions.json")
        and freeze == reader.load(DOC / "freeze.json"),
        "Unverified freeze",
    )
    groups = {g: checked_group(matrix, source, g)[1] for g in "BD"}
    require(len({proof["run"] for proof in groups.values()}) == 2, "Missing independent slot")
    return dict(
        **freeze, partial=True, groups=groups, **{k: version[k] for k in ("branches", "framework", "sources")}
    )


def ssh(args):
    # The reuse is limited to the private SSH runner and the report format.
    # Resolve the reviewed program, actual FE scripts and verifier from 023.
    def current(alias):
        require(alias == "021", "Unexpected SSH selector")
        return fixed("023")

    bindings = dict(fixed=current, PINS={"021": (LOCK, ID, "B")})
    args.observe_forms = False
    if not args.read:
        return bound(ssh_021.run, **bindings)(args)
    result = bound(ssh_021.verify, **bindings)(args.matrix, args.output, False)
    result["selector"] = selector("ssh", result["attempt"])
    output(DOC / "ssh.json", result, args.export)
    return int(any(row["state"] != "passed" for row in result["rows"]))


def prepare(folder, group, pins):
    # Compare the new programs to the exact 022 fault inputs. No server is
    # built from the fixture's scripts. Driver.run verifies the mounted binary.
    old = decision_022.fixed("022")
    require(pins == fixed("023") and pins["main"] == old["main"] and group in ("B", "D"), "Wrong 022 inputs")
    return driver.prepare(folder, group, old)


def service(args):
    bindings = dict(fixed=fixed, prepare=prepare, PINS={"023": (LOCK, ID, "BD")})
    if not args.read:
        run = bound(driver.run, **bindings)
        return run("023", args.matrix, args.output)
    output(DOC / "matrix.json", attest(args.matrix), False)
    content = reader.collect(args.output)
    probe = SimpleNamespace(**(vars(driver) | bindings))
    counts = bound(reader.verify, probe=probe)("023", content)
    data = dict(
        selector=selector("service", content["attempt"]), fixtures=decision_022.fixed("022"), result=content
    )
    output(DOC / "service.json", data, args.export)
    print(dict(counts))
    return int(bool(counts["difference"]))


def output(path, record, export):
    if export:
        with path.open("x") as stream:
            print(json.dumps(record, sort_keys=True, indent=2), file=stream)
    require(
        json.dumps(reader.load(path), sort_keys=True) == json.dumps(record, sort_keys=True),
        "Different observations",
    )


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=("matrix", "ssh", "service"))
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path, nargs="?")
    cli.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    cli.add_argument("--read", action="store_true")
    cli.add_argument("--export", action="store_true")
    a = cli.parse_args()
    a.matrix = a.matrix.resolve(strict=True)
    if a.action == "matrix":
        output(DOC / "matrix.json", attest(a.matrix), a.export)
    else:
        require(a.output is not None and (not a.export or a.read), "Expected private input")
        a.output = a.output.absolute()
        raise SystemExit((ssh if a.action == "ssh" else service)(a))
