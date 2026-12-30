"""Bind the approved 010 candidate to the isolated service, local and E04 fixtures."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from batch import BE, FE, INT, ROOT, git, read_pins, require, validate
from candidate_series import CANDIDATES, joint_sources
from observations import inputs_for
from scripts.build.common import digest

NUMBER = "010"
BATCH = "98c1af6c168e4b39a98d1f5aa26a67f4"
MATRIX = "40a0e693580caab9910849825763773f13ed8796a64a36ba8ce72dc17e76d535"
PINS = {
    FE: "7b73c57cfefd52cd07a0a1e485b2f6ae6a04360f",
    BE: "cae2643a52434faa51f41bb3566dc2fc7e86dab3",
    "main": "315a1e8b986f4692015035fe19a591ed0c86f46a",
    INT: "8ec1d1c8f1942dbeb08b129007a86b12f44f91e9",
}
PIN_FILE = ROOT / f"integration/batches/{NUMBER}.json"
BOOK = ROOT / "docs/acceptance" / NUMBER
COMPARISON = ROOT / "docs/comparison" / NUMBER
TOOLS = ROOT / "integration"
HARNESSES = {
    "models": "models_lab",
    "local-helpers": "local_helpers",
    "catalog-version": "catalog_version",
    "reference-Y": "reference_cases",
    "direct": "reference_lab",
    "maintenance": "maintenance",
}
FROZEN_FILES = {f"{name}.py" for name in HARNESSES.values()} | {
    "web_lab.py",
    "reference_direct.py",
    "reference_queues.py",
    "queue_lab.py",
    "queue_capacity.rs",
    "catalog_version.mjs",
    "models_probe.py",
    "rollback_probe.py",
}


def reviewed():
    require(
        CANDIDATES.get(NUMBER) == (BATCH, MATRIX)
        and PIN_FILE.resolve() == PIN_FILE
        and read_pins(PIN_FILE) == PINS
        and digest(BOOK / "matrix.json") == MATRIX,
        "Review new sources or matrix",
    )
    validate(PINS)
    matrix, inventory = inputs_for(BOOK, PINS)
    require(
        matrix["batch"] == BATCH and set(matrix["groups"]) == set("ABCD") and inventory,
        "Need all four programs and unchanged definitions",
    )
    return matrix


def check_files():
    # The model probe imports runtime_pair and interaction_pair, not the six edited frontend tools.
    for rev, tree in (
        (PINS[FE], "53b63655567a8f1301faa821cc319d8c7c98fe3c"),
        (PINS[BE], "2423c0f8a419be1a322b13c57f7fe3540cfa9f8c"),
    ):
        require(
            git(ROOT, "rev-parse", rev + ":scripts").decode().strip() == tree,
            "Review different service helper inputs",
        )
    for name in sorted(FROZEN_FILES):
        path = TOOLS / name
        require(
            path == path.resolve()
            and path.read_bytes() == git(ROOT, "show", PINS[INT] + ":integration/" + name),
            "Unreviewed fixture: " + name,
        )


def harness(task):
    """Import the byte-checked harness privately. Only the reviewed candidate selectors differ."""
    require(task in HARNESSES, "Unknown method probe")
    check_files()
    name = HARNESSES[task]
    spec = spec_from_file_location("_candidate_" + name, TOOLS / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    if task == "models":
        require(
            (module.BASE08, module.REFRESH_MAIN) == (PINS[BE], PINS["main"]), "Different service fixtures"
        )
        module.MODEL_WEB = PINS[FE]
        module.reviewed_sources(PINS)
    elif task == "local-helpers":
        module.MATRICES = {PINS[BE]: (NUMBER, MATRIX)}
        require(module.reviewed_matrix(PINS)["batch"] == BATCH, "Different local inputs")
    elif task == "catalog-version":
        module.MATRICES = {NUMBER: (BATCH, MATRIX)}
        require(module.frozen(NUMBER)[0] == PINS, "Different E04 inputs")
    return module


def run(task, matrix, output, history=None, browsers=None):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use a private unprivileged venv")
    matrix = matrix.resolve(strict=True)
    inputs = [ROOT, matrix, Path(sys.prefix)]
    if task == "catalog-version":
        require(history and browsers, "Use verified read-only history and browser inputs")
        history, browsers = history.resolve(strict=True), browsers.resolve(strict=True)
        inputs.extend((history, browsers))
    output = output.absolute()
    require(
        output == output.resolve() and not any(output.is_relative_to(src) for src in inputs),
        "Use a new private folder",
    )
    published = reviewed()
    manifest, batch, _ = joint_sources(NUMBER, matrix)
    require(manifest == PIN_FILE and batch == BATCH, "Mismatched matrix")
    lab = harness(task)
    output.mkdir(mode=0o700)
    folder = output / "lab"
    args = SimpleNamespace(pins=PIN_FILE, matrix=matrix, private=folder, output=output / (task + ".json"))
    if task == "local-helpers":
        status = int(not lab.run(PINS, folder))
        (folder / "local-helpers.json").rename(args.output)
    elif task == "catalog-version":
        status = lab.run(matrix, history, browsers, folder, NUMBER)
        (folder / "report.json").rename(args.output)
    else:
        status = lab.run(args)
    require(type(status) is int and status in (0, 1) and reviewed() == published, "Unexpected result")
    check_files()
    (output / "status").write_text(f"{status}\n")
    print(task, status, digest(args.output))
    return status


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("task", choices=sorted(HARNESSES))
    cli.add_argument("matrix", type=Path)
    cli.add_argument("private", type=Path)
    cli.add_argument("--history", type=Path)
    cli.add_argument("--browsers", type=Path)
    opts = cli.parse_args()
    sys.exit(run(opts.task, opts.matrix, opts.private, opts.history, opts.browsers))
