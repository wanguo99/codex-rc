"""015. Independently observe the picker and confirmation H086 classifications on B and D."""

from hashlib import sha256
from pathlib import Path
import sys

from batch import require
from scripts.build.common import digest
import upload_destination_reads as observe
import upload_focus as base
import upload_focus_delay as delay

LANE = "reads"
CASES = {"B": ("first", "standalone"), "D": ("stable", "offer", "single")}
VARIANTS = {"offer": "first", "single": "standalone"}
SOURCES = {
    "upload_destination_reads.py": "7b4a2adf22635c386aa61a40b5c4adefd13ef26c5b544be2bcf266a3d0caf239",
    "upload_destination_reads.mjs": "28f5b3eb96a0508fccd31cc4dd51044899e37225bd8af7a9f9ab3fd1ff477cde",
}


def scripts(kind):
    if kind in observe.CASES:
        return observe.projected(kind)
    require(kind in VARIANTS, "Unreviewed observation")
    helper = VARIANTS[kind]
    ordinary = observe.projected(helper)[f"upload_destination_reads_{helper}_pair.mjs"].decode()
    part = ordinary[ordinary.index("function observe(late)") : ordinary.index("async function run(page,")]
    source = delay.projected()
    variant = source[delay.PAIR].decode()
    start = variant.index("function observe(late)")
    end = variant.index("async function run(page,")
    raw = (base.HERE / "upload_destination_pair.mjs").read_text()
    require(
        variant[start:end]
        == raw[raw.index("function observe(late)") : raw.index("async function run(page,")],
        "Different observed code",
    )
    script = f"upload_destination_reads_{kind}_pair"
    variant = variant[:start] + part + variant[end:]
    py = base.lab.extra.replace(source[delay.DRIVER].decode(), delay.PAIR, script + ".mjs")
    compile(py, script + ".py", "exec")
    return {script + ".py": py.encode(), script + ".mjs": variant.encode()}


def projected():
    require(all(digest(base.HERE / k) == v for k, v in SOURCES.items()), "Wrong first response observer")
    return {k: body for kinds in CASES.values() for kind in kinds for k, body in scripts(kind).items()}


def fingerprints():
    return dict(
        **delay.fingerprints(),
        readDriver=digest(Path(__file__)),
        observer=SOURCES,
        readInputs={k: sha256(v).hexdigest() for k, v in projected().items()},
    )


def binding(matrix):
    targets, meta = base.binding(matrix)
    return targets, meta | fingerprints()


def profiles(lane):
    require(lane == LANE, "Wrong H086 suite")
    return [f"{g}-chromium-desktop-{kind}" for g, choices in CASES.items() for kind in choices]


def arguments(lane, label):
    require(label in profiles(lane), "Wrong H086 condition")
    group, engine, _, kind = label.split("-")
    script = f"upload_destination_reads_{kind}_pair.py"
    return engine, [
        sys.executable,
        "-B",
        "-W",
        "error",
        str(base.lab.SCRIPTS / script),
        group,
        observe.CASES.get(kind, "hold"),
    ]


def verify(src, meta, group):
    base.verify(src, meta, group)
    for name, body in projected().items():
        path = src / base.lab.SCRIPTS / name
        require(path.resolve() == path, "Linked observation")
        if not path.exists():
            with path.open("xb") as out:
                out.write(body)
        require(digest(path) == meta["readInputs"][name], "Changed read classification")


if __name__ == "__main__":
    raise SystemExit(base.cli((LANE,), globals()))
