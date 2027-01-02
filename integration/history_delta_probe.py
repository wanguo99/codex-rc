"""Offline only. Exercise FE13's archived fixture builders and evidence parsers on synthetic inputs."""

from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

TOOLS = "scripts/frontend_acceptance"
PREVIEW = (
    'if (typeof source.readInteractionPreview === "function") '
    "props.adapter.readInteractionPreview ??= source.readInteractionPreview.bind(source); "
)
TESTS = {
    "test_fe13_accessibility": (
        "AccessibilityEvidence.test_control_lists_and_surveys_are_fixed_to_each_runner",
    ),
    "test_fe13_workspace_adapter": (
        "WorkspaceAdapter.test_optional_preview_is_bound_only_when_available_and_never_overwrites_a_fixture",
        "WorkspaceAdapter.test_rebuild_only_known_generators_without_loading_candidate_code",
    ),
}


def unit_checks():
    result = {}
    for module, expected in TESTS.items():
        suite = unittest.defaultTestLoader.loadTestsFromName(module)
        log = io.StringIO()
        runner = unittest.TextTestRunner(stream=log, verbosity=2)
        observed = runner.run(suite)
        if not observed.wasSuccessful():
            raise ValueError(log.getvalue())
        assert not (observed.skipped or observed.expectedFailures or observed.unexpectedSuccesses)
        assert observed.testsRun == len(expected) == log.getvalue().count(" ... ok\n")
        assert all(f"({module}.{entry}) ... ok\n" in log.getvalue() for entry in expected)
        result[module] = list(expected)
    return result


def accessibility(web, group, current):
    """Synthesize ordered output from the actual two JS drivers. Never execute them."""
    from fe13_coverage_runs import npm_prefix, outcomes

    runner = web / "tests/workspace-accessibility.mjs"
    controls = web / "tests/workspace/accessible-controls.mjs"
    surveys = re.findall(r"await survey\(page, '([\w-]+)'\)", runner.read_text())
    body = controls.read_text().split("export async function checkAccessibleControls() {")[1]
    markers = re.findall(r"^    \[(\w+)[,\]]", body, re.M)
    assert (len(surveys), len(markers)) == {"A": (10, 8), "B": (13, 9)}[group]
    assert ("panelSummaryFocus" in markers) == (group == "B")
    with TemporaryDirectory() as directory:
        run = Path(directory)
        (run / "run").mkdir()
        (run / "run/frontend").symlink_to(web)
        meta = dict(suite="accessibility", files=[], exitCode=0, engine="chromium")
        sample = [
            json.dumps(dict(name=name, passes=1, incomplete=[dict(id="manual", nodes=1)], violations=[]))
            for name in surveys
        ]

        def check(rows):
            lines = npm_prefix(run, meta) + rows + ["Verified " + name for name in markers]
            (run / "output.log").write_text("\n".join(lines) + "\n")
            try:
                return outcomes(run, meta, [], **({"group": group} if current else {}))
            except ValueError as exc:
                assert str(exc) == (
                    "Incomplete accessibility controls" if current else "Incomplete accessibility"
                )
                return {"state": "rejected"}

        complete, empty = check(sample), check([])
        if current:
            assert complete == dict(state="complete", markers=len(markers), surveys=len(surveys))
            assert empty == {"state": "rejected"}
        else:
            assert (
                complete
                == empty
                == (dict(state="complete", markers=9) if group == "B" else {"state": "rejected"})
            )
    return dict(
        driver=sha256(runner.read_bytes()).hexdigest(),
        controls=sha256(controls.read_bytes()).hexdigest(),
        surveyNames=surveys,
        markerNames=markers,
        acceptsSyntheticWithIncomplete=complete["state"] == "complete",
        acceptsSyntheticNoSurvey=empty["state"] == "complete",
    )


def mounted(web, engine, current):
    """Rebuild the source-only portion of prepare(). No dist, npm, browser or case execution."""
    from case_assertions import add_cases
    from condition_assertions import apply_conditions
    from fe11_browser import archived_cases
    import fixtures
    from run_browser import digest

    with TemporaryDirectory() as scratch:
        work = Path(scratch)
        os.environ["PLAYWRIGHT_BROWSER"] = engine
        source = work / "run/frontend"
        source.mkdir(parents=True)
        (source / "src").symlink_to(web / "src")
        shutil.copytree(web / "tests", source / "tests")
        tests, tools = work / "tests", work / "tools"
        base = web.parent / "docs/web-feature-inventory"
        shutil.copytree(base / "tests", tests)
        tools.mkdir()
        shutil.copyfile(base / "tools/observe.mjs", tools / "observe.mjs")
        assert len(list(tests.rglob("*.test.mjs"))) == 215
        ports = fixtures.fixture_ports(web) if current else {"fe13": True}
        changes = fixtures.adapt(tests, **ports)
        config = dict(
            changes=changes,
            probes=apply_conditions(tests),
            cases=add_cases(tests, archived=archived_cases(web)),
        )
        harness = tests / "harness.mjs"
        code = harness.read_text()
        assert code.count("props.adapter.readInteractionPreview") == code.count(PREVIEW) <= 1
        raw = sha256(harness.read_bytes()).hexdigest()
        # Exclude the harness for an independent comparison of all other test files.
        harness.unlink()
        return dict(
            generatedTests=digest(tests),
            generatedTools=digest(tools),
            webTests=digest(source / "tests"),
            harness=raw,
            withoutPreview=sha256(code.replace(PREVIEW, "").encode()).hexdigest(),
            sites=sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(),
            preview=bool(code.count(PREVIEW)),
        )


def main():
    assert __debug__ and os.geteuid() and Path.cwd().parent == Path("/sources")
    sys.path.insert(0, str(Path.cwd() / TOOLS))
    current = Path.cwd().name == "followup"
    result = {}
    if current:
        result["unitChecks"] = unit_checks()
        result["python"] = sys.version.split()[0]
        result["node"] = subprocess.check_output(["node", "--version"], text=True).strip()
    projections = {}
    for label in sys.argv[1:]:
        root = Path("/sources") / label
        groups = {}
        for group, name in (("A", "frontend"), ("B", "rust-frontend")):
            web = root / name
            groups[group] = dict(
                syntheticParser=accessibility(web, group, current),
                engines={e: mounted(web, e, current) for e in ("chromium", "firefox", "webkit")},
            )
        projections[label] = groups
    print(json.dumps(dict(result, projections=projections)))


if __name__ == "__main__":
    main()
