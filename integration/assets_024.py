"""INT-072. Run the original static-resource controls with the 024 login helper."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import asset_origin as driver
import asset_origin_package as package
import asset_origin_results as results
from batch import ROOT, read_pins, require
from candidate_controls import bound
from evidence import checked_group, context
from replay_trace import HELD_024, REGISTRY_024
from scripts.build.common import digest, read


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--read", action="store_true")
    args = cli.parse_args()
    root = args.matrix.resolve(strict=True)
    output = args.output.absolute()
    pins = read_pins(ROOT / "integration/batches/024.json")
    public = read(ROOT / "docs/acceptance/024/matrix.json")
    src = context(root, pins)
    pair = {g: checked_group(root, src, g) for g in "AB"}
    require(
        src[0]["batch"] == public["batch"] and {g: p for g, (_, p) in pair.items()} == public["groups"],
        "Wrong 024 inputs",
    )
    fixtures = driver.FIXTURE | {"registry_fixture.mjs": REGISTRY_024, "held_response.mjs": HELD_024}
    tools = package.tools() | {Path(__file__).name: digest(Path(__file__))}
    config = SimpleNamespace(BATCH=public["batch"], FIXTURE=fixtures, MODE=driver.MODE)
    if not args.read:

        def install(temp, matrix, target, pins, group, proof):
            base = bound(driver.install, FIXTURE=fixtures)
            src = base(temp, matrix, target, pins, group, proof)
            import shutil

            shutil.copyfile(package.__file__, src / "restart_018_probe.py")
            launcher = Path(__file__).with_name("reconcile_state.py").read_text()
            with (src / "reconcile_state.py").open("x") as out:
                out.write(launcher.replace('["/rc/A", "-c", config]', f'["/rc/{group}", "-c", config]'))
            return src

        run = bound(
            driver.run,
            install=install,
            tools=lambda: tools,
            sources=lambda _: (pins, pair),
            BATCH=config.BATCH,
            FIXTURE=fixtures,
        )
        rc = run(root, output, (Path.home() / ".cache/ms-playwright").resolve(strict=True))
        if rc:
            return rc
    report = bound(results.collect, driver=config)((pins, pair), output, tools, single_file=True)
    with (output / "verified.json").open("x") as f:
        json.dump(report, f, sort_keys=True, indent=2)
    print({g: len(item["pages"]) for g, item in report["observations"].items()}, report["ruleExit"])
    return report["ruleExit"]


if __name__ == "__main__":
    raise SystemExit(main())
