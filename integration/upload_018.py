"""Private upload runs for 018. Keep the candidate, all original FE checks and the 017 tools immutable."""

from pathlib import Path
from types import SimpleNamespace

from batch import FE, INT, ROOT, git, read_pins, require
from candidate_controls import bound
from goal_flows import replace_once
import paired
import removal_recheck
import replay
import replay_trace
from scripts.build.common import digest
import upload_recheck as delivery

PINS = ROOT / "integration/batches/018.json"
PINS_DIGEST = "9991ede4fcd2a1ff8175fb5d91ca54662adff7d3f4a083712e45896936c7ab85"
REGISTRY_EXPORT = "301623d510153c8f0a3e482f48d5b427dc20cd0c421a5dabcd37c5713410f29e"
OBSERVER = "rust-frontend/tests/fe13/upload-observer.mjs"
SCENARIOS = {
    key: command
    for key, command in delivery.CASES.items()
    if key.startswith(("live-", "denied-", "settled-"))
} | {"uploads": paired.CASES["uploads"]}
SERVICES = """
        @asynccontextmanager
        async def listen(self):
            async with super().listen() as host:
                try:
                    yield host
                finally:
                    def exact(path, expected):
                        return not path.is_symlink() and path.is_file() and path.read_bytes() == expected
                    retry = self.directory / "cancel.bin"
                    landing.update(
                        saved=201 if exact(retry, RETRY) else 409 if exact(retry, CANCEL) else 0,
                        starts=len(self.calls("turn/start")), steers=len(self.calls("turn/steer")),
                        interrupts=len(self.calls("turn/interrupt")),
                        exact=sum(exact(self.directory / k, v) for k, v in PROJECT.items()),
                        protected=exact(self.directory / "protected.bin", b"protected"),
                        moved=len(list((self.directory / "example").iterdir())),
                        temporary=len(list(self.directory.glob(".codex-rc-upload-*.part"))),
                        verified=len(consumed) == 1,
                    )

"""


def fixed(path=PINS):
    require(digest(path) == PINS_DIGEST and digest(PINS) == PINS_DIGEST, "Expected frozen 018 sources")
    return read_pins(path)


def attachments(folder):
    # 018 already includes the previously reviewed removal handoff.
    for name, expected in removal_recheck.FILES.items():
        require(digest(folder / name) == expected, "Review changed FE11 upload driver")
    probe = Path(__file__).with_name("upload_018_probe.mjs")
    with (folder / probe.name).open("xb") as target:
        target.write(probe.read_bytes())
    page = folder / "attachment_pair.mjs"
    text = (
        "import { report } from './registry_fixture.mjs'\nimport { watchAttachments, measure } from './upload_018_probe.mjs'\n"
        + page.read_text()
    )
    text = replace_once(
        text, "  let chosen = 0,", "  const state = watchAttachments(page, report)\n  let chosen = 0,"
    )
    text = replace_once(text, "    requested++", "    state.requested++\n    requested++")
    text = replace_once(
        text, "    return transcript.epoch", "    state.selected.push(i)\n    return transcript.epoch"
    )
    text = replace_once(
        text,
        "  async function choose(control)",
        "  await measure(page, state)\n  async function choose(control)",
    )
    text = replace_once(
        text,
        "  if (requireUpload) return body.operationId",
        "  await measure(page, state)\n  if (requireUpload) return body.operationId",
    )
    page.write_text(text)
    project = folder / "project_upload_pair.mjs"
    text = replace_once(
        project.read_text(),
        "    if (onReceipt) await onReceipt(res)",
        """    if (res.request() !== uploads.at(-1)) throw Error('unmatched upload receipt')
    if (onReceipt) await onReceipt(res)""",
    )
    text = replace_once(
        text,
        "  const kept = again.res.status() === 409",
        """  Object.assign(report.attachment, {
    retry: again.res.status(), uploads: uploads.length, cancelled: cancelled === uploads[count],
  })
  const kept = again.res.status() === 409""",
    )
    project.write_text("import { report } from './registry_fixture.mjs'\n" + text)
    host = folder / "fe11_uploads_pair.py"
    text = replace_once(
        host.read_text(),
        "from attachment_pair import AttachmentTarget",
        "from contextlib import asynccontextmanager\nfrom attachment_pair import AttachmentTarget, CANCEL, RETRY, PROJECT",
    )
    text = replace_once(text, "    consumed = []", "    consumed = []\n    landing = {}")
    text = replace_once(
        text,
        "        async def wait_for_cancel(self):",
        SERVICES + "        async def wait_for_cancel(self):",
    )
    text = replace_once(
        text,
        "        report = json.loads(output.getvalue())",
        "        report = json.loads(output.getvalue())\n        report['landing'] = landing",
    )
    text = replace_once(
        text,
        "            partial = json.loads(output.getvalue())",
        "            partial = json.loads(output.getvalue())\n            partial['landing'] = landing",
    )
    compile(text, host.name, "exec")
    host.write_text(text)


def install(src, scenarios, group):
    pins = fixed()
    require(
        not (src / ".git").exists()
        and group in delivery.GROUPS
        and set(scenarios) <= {"clients", *SCENARIOS},
        "Use a separate 018 upload copy",
    )
    folder = src / "scripts/frontend_acceptance"
    for name in ("upload_recheck_pair.py", "upload_recheck_pair.mjs", "upload_recheck.py"):
        require(
            Path(__file__).with_name(name).read_bytes()
            == git(ROOT, "show", pins[INT] + ":integration/" + name),
            "Review changed upload instrumentation",
        )
    # Load the observer from 018 directly. The legacy installer's optional
    # observer path intentionally reads its own historical pin.
    core = [name for name in scenarios if name in delivery.CASES and not name.startswith("settled-")]
    delivery.install(src, ["clients", *core], group)
    if any(name.startswith("settled-") for name in scenarios):
        observer = folder / "upload_observer.mjs"
        with observer.open("xb") as stream:
            stream.write(git(ROOT, "show", pins[FE] + ":" + OBSERVER))
        require(
            digest(observer) == "3579c0b435c2e3bca5248de39724532a98cee9ba989391d8f38562d0ab4d448f",
            "Review changed H086 owner probe",
        )
    if "uploads" in scenarios:
        attachments(folder)
    require(digest(folder / "registry_fixture.mjs") == REGISTRY_EXPORT, "Unexpected probe registry")


def assess(row, report):
    if row["case"] != "uploads":
        return delivery.assess(row, report)
    if not row["passed"]:
        return False
    page = report.get("attachment", {})
    host = report.get("landing", {})
    view = row["view"]
    width, height, method = (390, 844, "touch") if view == "touch" else (1360, 840, "mouse")
    checks = row["checks"]
    drift = "FE11.uploads.drift" if row["group"] in "CD" else "FE6.3.directory.changed"
    saved = page.get("retry")
    return (
        len(checks) == 84
        and len(report["checks"]) == 83
        and all(
            c["input"] == method and c["viewport"] == dict(width=width, height=height)
            for c in report["checks"]
        )
        and [key for key in checks if key in removal_recheck.REQUIRED] == removal_recheck.REQUIRED
        and checks.count(drift) == 1
        and not any(key.endswith(".blocked") for key in checks)
        and page.get("selected") == [0, 1, 2, 0, 1, 0]
        and type(page.get("requested")) is int
        and page["requested"] == page.get("chosen") > 0
        and page.get("errors") == []
        and page.get("layout") == [dict(width=width, height=height, overflow=0, onScreen=True)] * 2
        and page.get("uploads") == 9
        and page.get("cancelled") is True
        and saved in (201, 409)
        and host
        == dict(
            saved=saved,
            starts=1,
            steers=0,
            interrupts=0,
            exact=4,
            protected=True,
            moved=0,
            temporary=0,
            verified=True,
        )
        and all(type(v) is (bool if k in ("protected", "verified") else int) for k, v in host.items())
    )


def main():
    parser = replay.parser(__doc__)
    for key, options in (
        ("groups", delivery.GROUPS),
        ("engines", paired.ENGINES),
        ("views", delivery.VIEWS),
        ("cases", SCENARIOS),
    ):
        parser.add_argument("--" + key, choices=options, nargs="+", default=list(options))
    args = parser.parse_args()
    fixed(args.pins)
    # Keep the shared trace hook on the reviewed registry plus a single export.
    trace = SimpleNamespace(
        __file__=replay_trace.__file__,
        check=replay_trace.check,
        install=bound(replay_trace.install, REGISTRY=REGISTRY_EXPORT),
    )
    return bound(replay.run, replay_trace=trace)(
        args, cases=SCENARIOS, prepare_extra=install, assess=assess, select_goals=None
    )


if __name__ == "__main__":
    raise SystemExit(main())
