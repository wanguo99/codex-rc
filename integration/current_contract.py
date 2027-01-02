"""Compare an old Rust rejection probe with the original successful HTTP and UI assertions."""

from hashlib import sha256


CURRENT = {
    "archives-pins": "list_preferences_pair",
    "archives-copy": "menu_copy_pair",
    "order-settings": "fe11_preferences_pair",
    "appearance-settings": "fe11_preferences_pair",
    "return-now": "plan_return_pair",
    "return-retry": "plan_return_pair",
    "release-now": "plan_return_pair",
    "release-retry": "plan_return_pair",
}

RETURN_INPUTS = {
    "plan_return_pair.py": "b4fbf2761a065f7cb07ac9cff472e5208b82f3047bb39de4a54ee81839a1cd1b",
    "plan_return_pair.mjs": "6fcfd257ee4d1d0d4c3e4061b7d4d88804a9c0f521e0f536bd49bc76612c5912",
    "task_fixture_pair.mjs": "96b0f896a6a6bf0ba8621cebeaa72c8bd7342709ecc075c160a5de73b4d10df7",
    "task_fixture_pair.py": "dbd369d388f1c9a28b86a1e5217e4eda2a421205cf57fca7d3ea8b258a2fceda",
}


def select_return(folder, group, inspect_goal):
    """Check the real Rust route with the same manual release and resume expectations."""
    files = {key: (folder / key).read_bytes() for key in RETURN_INPUTS}
    if any(sha256(data).hexdigest() != RETURN_INPUTS[key] for key, data in files.items()):
        raise ValueError("Review changed plan-release probe")
    changes = {
        "plan_return_pair.py": [
            ("class Return(Config):", "class Return(Config):\n    require_config = True"),
            ('if backend == "python":', 'assert backend == "rust"\n        if self.require_config:'),
        ],
        "plan_return_pair.mjs": [
            (
                "if (!python) {",
                """if (python) throw Error('Expected Rust')
  if (initial.headers()['x-rc-stub'] === 'true') {""",
            ),
        ],
        "task_fixture_pair.mjs": [
            (
                "function taskWrite(url, method) {",
                """function taskWrite(url, method) {
  if (mode === 'rust' && process.argv[1] === import.meta.dirname + '/plan_return_pair.mjs')
    return method === 'POST' && [scope.path + '/plan-release', scope.path + '/resume'].includes(url)""",
            ),
        ],
    }
    if group in ("A", "B"):
        changes = {"plan_return_pair.py": []}
    if inspect_goal:
        # Both implementations call goal/get in the preview and before unsubscribe.
        # The tool-setting fixture's no-goal assertion remains in all other scenarios.
        if group in ("C", "D"):
            changes["task_fixture_pair.py"] = [
                (
                    'if require_config:\n                assert not self.calls("thread/goal/get")',
                    'if require_config:\n                assert self.calls("thread/goal/get") == [THREAD, THREAD]',
                )
            ]
        changes["plan_return_pair.py"].append(
            (
                "def verify(self, backend):",
                """def verify(self, backend):
        methods = ("thread/resume", "thread/goal/get", "thread/unsubscribe")
        trace = [f.get("method") for f in self.frames if f.get("method") in methods]
        assert trace == [methods[0], methods[1], methods[1], methods[2], methods[0]], trace
        assert self.calls("thread/goal/get") == [THREAD, THREAD]""",
            )
        )
    for name, edits in changes.items():
        data = files[name].decode()
        for old, new in edits:
            if data.count(old) != 1:
                raise ValueError("Unexpected plan-release marker")
            data = data.replace(old, new)
        (folder / name).write_text(data)


HASHES = {
    "list_preferences_pair": "042d5696525a27de278a3792023895864729dedd777709d95110b8fd9efb1a2f",
    "menu_copy_pair": "108b53944754ad203ccda7024311b8e4922b61fbbd806312b4173dbb2bb8ba97",
    "fe11_preferences_pair": "de61a7608328483d0060923a3e8ec927b2c643b4068a03be1c5f8b11b256edb0",
}


def select_current(src, scenarios, group):
    """Only select the existing success expectations inside an isolated scenario pack."""
    names = [name.removeprefix("current-") for name in scenarios if name.startswith("current-")]
    if not names:
        return
    if len(names) + 1 != len(scenarios) or "clients" not in scenarios:
        raise ValueError("Separate original and current expectations")
    if group not in ("A", "B", "C", "D"):
        raise ValueError("Unknown backend")
    release = any(name.startswith("release-") for name in names)
    if release and not all(name.startswith("release-") for name in names):
        raise ValueError("Separate the plan-release trace from other fixtures")
    for script in sorted({CURRENT[name] for name in names}):
        if script == "plan_return_pair":
            select_return(src / "scripts/frontend_acceptance", group, release)
            continue
        if group in ("A", "B"):
            continue
        dest = src / "scripts/frontend_acceptance" / (script + ".mjs")
        data = dest.read_bytes()
        marker = b"const rust = mode === 'rust'"
        if sha256(data).hexdigest() != HASHES[script] or data.count(marker) != 1:
            raise ValueError("Review changed legacy expectation")
        # Preserve the supplied service identity and every assertion, timer, and native verifier.
        dest.write_bytes(
            data.replace(marker, b"if (mode !== 'rust') throw Error('Wrong backend'); const rust = false")
        )
