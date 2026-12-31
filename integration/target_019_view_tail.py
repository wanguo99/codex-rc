"""INT-059. Keep the original timeline verdict separate from post-verdict sampling."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from batch import FE, ROOT, git, require
import load_lab as lab
from reading_frames import DRIVER, TEST
from scripts.build.common import digest
from target_019_layout import PINS, selected

ORDER = [("stock", g) for g in "ACB"] + [("after", g) for g in "ACB"]
DISTANCE = """  const distance = await tail()
  const followed = distance < 4
  const samples = await pane.evaluate(async (el) => {
    const rows = []
    for (let i = 0; i < 40; ++i) {
      await new Promise(requestAnimationFrame)
      rows.push([el.scrollHeight - el.scrollTop - el.clientHeight, el.scrollHeight, el.scrollTop, el.clientHeight])
    }
    return rows
  })
  console.log('DISTANCE ' + JSON.stringify({distance, samples}))"""


def after(raw):
    """Isolate the reading case, keeping every frame, interaction and assertion within it."""
    require(sha256(raw).hexdigest() == DRIVER, "Review altered timeline code")
    text = raw.decode()
    before = "    await withWorkspaceFixture(async (ctx) => {"
    sections = text.split(before)
    require(len(sections) == 4 and "const r = await reading(ctx)" in sections[2], "Missing reading fixture")
    keep = sections[0] + before + sections[2] + sections[3][sections[3].index("  }\n} catch (error)") :]
    check = "  const followed = (await tail()) < 4"
    require(
        keep.count(check) == 1 and "await row(67).waitFor()\n  await frames(page, 5)\n" + check in keep,
        "Changed tail condition",
    )
    return keep.replace(check, DISTANCE).encode()


def assembly(matrix):
    pins = selected("019")
    public = json.loads((ROOT / "docs/acceptance/019/matrix.json").read_bytes())
    ctx = lab.context(matrix, pins)
    require(ctx[0]["batch"] == public["batch"] == PINS["019"][1], "Unexpected matrix")
    programs = {g: lab.checked_group(matrix, ctx, g) for g in "ABC"}
    require(all(proof == public["groups"][g] for g, (_, proof) in programs.items()), "Changed builds")
    return ctx[0], programs


def run(matrix, output):
    os.umask(0o077)
    require(__debug__ and os.geteuid() and sys.prefix != sys.base_prefix, "Use locked venv")
    require(
        output == output.resolve()
        and output.is_relative_to(ROOT / ".local")
        and not output.is_relative_to(matrix)
        and not output.parent.stat().st_mode & 0o077,
        "Private folder required",
    )
    browsers = (Path.home() / ".cache/ms-playwright").resolve(strict=True)
    version, programs = assembly(matrix)
    web = {g: target / "frontend/dist" for g, (target, _) in programs.items()}
    raw = git(ROOT, "show", selected("019")[FE] + ":rust-frontend/" + TEST)
    variants = {"stock": raw, "after": after(raw)}
    output.mkdir()
    provenance = dict(
        attempt=uuid4().hex,
        batch=version["batch"],
        tool=digest(Path(__file__)),
        runner=digest(Path(lab.__file__)),
        frontend=selected("019")[FE],
    )
    (output / "inputs.json").write_text(json.dumps(dict(provenance, inputs=ORDER)))
    failed = False
    with TemporaryDirectory(dir=output) as temp, (output / "results.jsonl").open("x") as stream:
        root, _ = lab.prepare(Path(temp), programs["B"][0], version, "B", matrix, browsers)
        fixture = root / "frontend" / TEST
        require(fixture.read_bytes() == raw, "Wrong original timeline")
        for i, (mode, group) in enumerate(ORDER, 1):
            folder = output / str(i)
            folder.mkdir()
            fixture.write_bytes(variants[mode])
            proof = programs[group][1]
            require(
                lab.manifest(web[group])["sha256"] == proof["frontendSha256"]
                and fixture.read_bytes() == variants[mode],
                "Changed inputs",
            )
            row = lab.test(root / "frontend", "webkit", "timeline", group, None, folder, web, browsers)
            row.update(provenance, index=i, mode=mode, run=proof["run"], web=proof["frontendSha256"])
            print(json.dumps(row), file=stream, flush=True)
            failed |= row["exit"] != 0
    return int(failed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("matrix", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    raise SystemExit(run(args.matrix.resolve(strict=True), args.output.absolute()))
