"""INT-008. Exercise the reviewed removal fixture against the original B and D artifacts."""

from hashlib import sha256

from batch import FE, ROOT, git, read_pins, require
from goal_flows import replace_once
import paired
import replay

HANDOFF = "44429c9f4331235f6ecae61f744668103734005b"
INPUT = ROOT / "integration/batches/017.json"
FILES = {
    "attachment_pair.mjs": "cfbb8f65659ffaaa1ef5abb405868a902f68a13b4cfedd453050c8c67ede1530",
    "attachment_pair.py": "b8ce020e1b7b7b20947319d1cce17ad2d89430cbd483fb059373ccf45a0ff7ab",
    "project_upload_pair.mjs": "886e5a9adc1eab1835ac049eb624e1077854d2812d81b5bc4459b6f224aadfce",
    "fe11_uploads_pair.mjs": "a5810e6b1662f5e5de2d6715a69ce51323f66352241037214a7d3b1d9c2a3146",
    "fe11_uploads_pair.py": "67f476809cd247c291a8071dfcbd56507026da6756387f0cbb72eea72d3c8dab",
}
CASE = "removal"
REMOVAL = ("image", "kept", "image.draft", "image.progress", "file", "file.draft", "file.progress")
REQUIRED = [
    "W16-167",
    "W16-165",
    "W16-154",
    "FE11.uploads.root",
    "W16-016.scope",
    "INT-008.receipt",
    *("INT-008.received." + x for x in REMOVAL),
    "INT-008.staged",
    "W16-185",
    "W16-183",
    "W16-230",
    *("INT-008.staging." + x for x in REMOVAL),
    "W16-228",
    "W16-229",
    "W16-216.xhr",
    "W16-191",
    "FE6.3.cancel.noReplay",
    "W16-192",
    "FE6.3.project.only",
    "W16-091.confirmed",
    "W16-092.png",
    "FE3.account.scope",
    "FE11.uploads.native",
]


def install(src, scenarios, group):
    require(
        group in ("B", "D") and not (src / ".git").exists() and set(scenarios) == {"clients", CASE},
        "Use a private B or D pair",
    )
    folder = src / "scripts/frontend_acceptance"
    pin = read_pins(INPUT)[FE]
    copies = {}
    for name, digest in FILES.items():
        path = folder / name
        ref = ":scripts/frontend_acceptance/" + name
        require(
            not path.is_symlink() and path.read_bytes() == git(ROOT, "show", pin + ref),
            "Review changed 017 fixture",
        )
        raw = git(ROOT, "show", HANDOFF + ref)
        require(sha256(raw).hexdigest() == digest, "Review upload handoff")
        copies[name] = raw.decode()
    # Keep every FE assertion. Match the 201 and retry receipts by request object
    # and couple the HTTP outcome to the actual remote contents after cancellation.
    js = copies["project_upload_pair.mjs"]
    js = replace_once(
        js,
        "    if (onReceipt) await onReceipt(res)",
        "    if (res.request() !== uploads.at(-1)) throw Error('unmatched upload receipt')\n    if (onReceipt) await onReceipt(res)",
    )
    js = replace_once(
        js,
        "  const kept = again.res.status() === 409",
        """  recordFailureCounts({ uploads: uploads.length, retry: again.res.status(), cancelled: Number(cancelled === uploads[count]) })
  const kept = again.res.status() === 409""",
    )
    copies["project_upload_pair.mjs"] = "import { recordFailureCounts } from './registry_fixture.mjs'\n" + js
    py = replace_once(
        copies["fe11_uploads_pair.py"],
        "from attachment_pair import AttachmentTarget",
        "from attachment_pair import AttachmentTarget, CANCEL, RETRY",
    )
    py = replace_once(py, "    consumed = []", "    consumed = []\n    saved = []")
    py = replace_once(
        py,
        '            (message,) = self.calls("turn/start")',
        """            path = self.directory / "cancel.bin"
            assert not path.is_symlink()
            saved.append({CANCEL: 409, RETRY: 201}[path.read_bytes()])
            (message,) = self.calls("turn/start")""",
    )
    copies["fe11_uploads_pair.py"] = replace_once(
        py,
        "        report = json.loads(output.getvalue())",
        """        report = json.loads(output.getvalue())
        counts = report["failureCounts"]
        assert saved == [counts["retry"]]
        counts["confirmed"] = len(consumed)
        counts["saved"] = saved[0]""",
    )
    for name, source in copies.items():
        (folder / name).write_text(source)


def assess(row, report):
    if row["case"] == "clients":
        return True
    checks = row["checks"]
    counts = report.get("failureCounts", {})
    drift = "FE11.uploads.drift" if row["group"] == "D" else "FE6.3.directory.changed"
    device = ("touch", 390, 844) if row["view"] == "touch" else ("mouse", 1360, 840)
    page = report.get("checks", [])
    return (
        row["case"] == CASE
        and row["group"] in ("B", "D")
        and row["view"] in ("desktop", "touch")
        and len(checks) == 84
        and len(page) == 83
        and all(
            (item.get("input"), item.get("viewport", {}).get("width"), item.get("viewport", {}).get("height"))
            == device
            for item in page
        )
        and [v for v in checks if v in REQUIRED] == REQUIRED
        and checks.count(drift) == 1
        and not any(v.endswith(".blocked") for v in checks)
        and isinstance(counts, dict)
        and counts.get("retry") in (201, 409)
        and counts == dict(uploads=9, retry=counts["retry"], cancelled=1, confirmed=1, saved=counts["retry"])
        and all(type(v) is int for v in counts.values())
    )


def main():
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=list("BD"), nargs="+", default=list("BD"))
    parser.add_argument("--views", choices=("desktop", "touch"), nargs="+", default=["desktop", "touch"])
    parser.add_argument("--engines", choices=paired.ENGINES, nargs="+", default=["chromium"])
    parser.add_argument("--original", action="store_true", help="Run the exact 017 uploads fixture")
    args = parser.parse_args()
    require(read_pins(args.pins) == read_pins(INPUT), "Use the fixed 017 inputs")
    if args.original:
        args.cases = ["uploads"]
        return replay.run(args)
    args.cases = [CASE]
    return replay.run(args, prepare_extra=install, cases={CASE: paired.CASES["uploads"]}, assess=assess)


if __name__ == "__main__":
    raise SystemExit(main())
