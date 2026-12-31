"""019. Source-only recovery tests for the exact Python tree used in A/B."""

import argparse
import ast
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from batch import ROOT, require
from evidence import context
from prepare_matrix import extract
import quality_018
from scripts.build.common import digest
import target_019_service as compare

MODULE = "test_commercial_runtime_recovery"
PIN = "5ac5ce5ecce1bface7c13f9048137b46b297772aa07010b0854df6fd1e631133"
RELATED = {
    "test_catalog_controls": (
        "15cbf625f047c5b7a2a3948dee1dcd5ac6bc29b3ad92300a861438278165db01",
        "CatalogControlTests",
        (
            "test_first_identity_loads_preferences_but_an_account_change_retires_the_epoch",
            "test_preferences_cas_target_account_and_revocation",
        ),
    ),
    "test_session_order": (
        "b96d4cc6de16b965b67aa0012ef27cd270991023287d8ad6a2b1da12dde3d439",
        "SessionOrderTests",
        (
            "test_first_pin_after_account_switch_cannot_clear_rank_using_cached_identity",
            "test_changed_native_account_cannot_reuse_saved_order",
            "test_first_account_is_rechecked_after_other_target_catalog_read",
            "test_account_switch_during_personal_lock_rejects_both_targets",
        ),
    ),
}


def run(matrix, output):
    require(
        os.geteuid() and __debug__ and sys.prefix != sys.base_prefix and sys.platform == "linux",
        "Private Linux venv required",
    )
    os.umask(0o077)
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix),
        "Use a new private directory",
    )
    pins, _ = compare.reviewed(compare.IDENTITY)
    batch = context(matrix, pins)[0]["batch"]
    output.mkdir(mode=0o700)
    with TemporaryDirectory(dir=output) as directory:
        source = Path(directory)
        extract(ROOT, pins["main"], source, ("backend", "tests", "scripts"))
        script = source / "tests" / (MODULE + ".py")
        require(digest(script) == PIN, "Review Python fixture")
        cases = sorted(
            x.name
            for x in ast.walk(ast.parse(script.read_text()))
            if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name.startswith("test_")
        )
        job = quality_018.command(MODULE, "A")
        for module, (expected, cls, names) in RELATED.items():
            require(digest(source / "tests" / (module + ".py")) == expected, "Review account fixture")
            job.extend(f"{module}.{cls}.{name}" for name in names)
            cases.extend(names)
        cases.sort()
        process = quality_018.run_browser(
            source, Path.home() / ".cache/ms-playwright", output, "chromium", MODULE, job
        )
    log = output / (MODULE + ".log")
    text = log.read_text()
    names = re.findall(r"^(test_\w+) \(test_\w+\.\w+\.", text, re.M)
    complete = (
        not process.returncode
        and sorted(names) == cases
        and f"Ran {len(cases)} tests in " in text
        and text.rstrip().endswith("OK")
    )
    report = dict(
        batch=batch,
        pins=pins,
        mode="python-source",
        module=MODULE,
        fixture=PIN,
        identity={k: v[0] for k, v in RELATED.items()},
        driver=digest(Path(__file__)),
        launcher=digest(Path(quality_018.__file__)),
        log=digest(log),
        exit=process.returncode,
        tests=cases,
        complete=complete,
    )
    with (output / "runtime.json").open("x") as stream:
        print(json.dumps(report, separators=(",", ":")), file=stream)
    print(MODULE, process.returncode, len(names), complete, flush=True)
    return int(not complete)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.absolute(), args.output.absolute()))
