"""Only reviewed complete matrices can add cohorts to the 007 joint suite."""

from batch import ROOT, read_pins, require

# Add the number, immutable batch id and verified full matrix digest together.
# A partial Web or backend increment cannot supply a missing group.
CANDIDATES: dict[str, tuple[str, str]] = {
    "010": (
        "98c1af6c168e4b39a98d1f5aa26a67f4",
        "40a0e693580caab9910849825763773f13ed8796a64a36ba8ce72dc17e76d535",
    )
}


def candidate_number(pins):
    matches = [n for n in CANDIDATES if read_pins(ROOT / f"integration/batches/{n}.json") == pins]
    require(len(matches) == 1, "Unreviewed archive sources")
    return matches[0]


def joint_sources(number, matrix):
    """Validate both the public receipt and the private working inputs before any browser starts."""
    from observations import inputs_for
    from evidence import context, checked_group

    require(number in CANDIDATES, "Unreviewed candidate")
    path = ROOT / f"integration/batches/{number}.json"
    pins = read_pins(path)
    report, reference = inputs_for(ROOT / "docs/acceptance" / number, pins)
    source = context(matrix, pins)
    batch = CANDIDATES[number][0]
    require(
        reference
        and report["batch"] == source[0]["batch"] == batch
        and set(report["groups"]) == set("ABCD")
        and report["branches"] == source[0]["branches"]
        and report["sources"] == source[1]
        and {k: report[k] for k in ("batch", "snapshot", "versions")} == source[2],
        "Different candidate source",
    )
    for g, proof in report["groups"].items():
        require(checked_group(matrix, source, g)[1] == proof, "Different candidate group")
    return path, batch, source
