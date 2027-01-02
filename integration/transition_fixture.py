"""Project the original in-flight tests into reviewed, single-use 007 fixture trees."""

from hashlib import sha256
from pathlib import Path
import textwrap

from batch import require, ROOT, FE, git

HERE = Path(__file__).parent
CASES = ("delivery_switch", "answer_uncertain", "upload_switch")
REGISTRY = "registry_fixture.mjs"
PORT = "transition_upload.mjs"
FILES = {
    "answer_uncertain_probe.py": "314ad309e4f9534cbe6b6aa722cba0f37440218260fc00eba5b3f15e73f85fc6",
    "answer_uncertain_pair.mjs": "afecdbd7d07896d9841049a0cca309f6b6eccfc55bf344b090b4d1b49a5a7df3",
    "upload_switch_probe.py": "15163586f34aedc8c5935d39d1d354abf7ac43bfde186cca33a36cf79e625164",
    "upload_switch_pair.mjs": "aed666a87fc5070e6586b4500d559e8a3536853ca4b6eda3e26537739ff586c6",
    "delivery_switch_probe.py": "767f02d29b2395f67344f39ec8938c6bab0b5d93f036874f024cf564141f878a",
    "delivery_switch_pair.mjs": "f7419ae6ceee82db4b96075056cff454ddc0eb1fe860824dfc1182af0d28782b",
    REGISTRY: "9ba8318d6dbbf039d83254fc238b4794260fa78e3476c468fdc7b5ec92f8bb0a",
}


def replace(value, old, new):
    require(value.count(old) == 1, "Fixture site changed")
    return value.replace(old, new)


def answer(src):
    src = replace(src, "inline=False, rust=False", "inline=False, rust=True, require_answers=True")
    src = replace(src, 'mode == "python"', 'mode == "rust"')
    src = replace(
        src,
        '([], ["--narrow"])',
        '(["--rust-binary", "candidate"], ["--narrow", "--rust-binary", "candidate"])',
    )
    return src


def upload(code, mode):
    """The storage fixture still owns file and call checks. The unmodified server owns its 201."""
    code = code[: code.index("class ReceiptGate:")] + code[code.index("def main():") :]
    code = replace(code, "            self.gate = ReceiptGate(ACTIVE)\n", "")
    start = code.index("            serve = runtime_pair_targets.serve")
    end = code.index("            pipe = self.root", start)
    code = code[:start] + code[end:]
    code = replace(code, '                    patch.object(runtime_pair_targets, "serve", controlled),\n', "")
    start = code.index("        async def stage(self, action):")
    end = code.index("        def verify(self, mode):", start)
    # Browser sends stored only after the original JSON and status both match.
    stage = """async def stage(self, action):
    assert STAGES[len(self.steps)] == action
    check_files(self.file_root)
    self.steps.append(action)

"""
    code = code[:start] + textwrap.indent(stage, "        ") + code[end:]
    code = replace(code, 'mode == "python"', f'mode == "{mode}"')
    start = code.index("            assert self.gate.posts")
    end = code.index("                originalBytes=", start)
    return code[:start] + "            evidence = dict(\n" + code[end:]


def projected(pins, suite, group):
    require(suite in CASES and group in ("A", "B", "C", "D"), "Invalid transition request")
    require(suite == "upload_switch" or group != "A", "Use the existing A probe")
    py = suite + "_probe.py"
    js = suite + "_pair.mjs"
    raw = {file: (HERE / file).read_bytes() for file in (py, js)}
    if suite == "upload_switch":
        raw[REGISTRY] = git(ROOT, "show", pins[FE] + ":scripts/frontend_acceptance/" + REGISTRY)
    require(all(sha256(v).hexdigest() == FILES[k] for k, v in raw.items()), "Unreviewed input")
    result = {k: v.decode() for k, v in raw.items()}
    mode = "rust" if group in "CD" else "python"
    if suite == "answer_uncertain" and mode == "rust":
        result[py] = answer(result[py])
        result[js] = replace(result[js], "mode === 'python'", "mode === 'rust'")
    if suite == "upload_switch":
        result[py] = upload(result[py], mode)
        result[PORT] = (HERE / PORT).read_text()
        result[REGISTRY] = "import { dispatch } from './transition_upload.mjs'\n" + replace(
            result[REGISTRY], "return route.continue()", "return dispatch(route)"
        )
        result[js] = "import { stored, release } from './transition_upload.mjs'\n" + replace(
            result[js], "assert.equal(mode, 'python')", f"assert.equal(mode, '{mode}')"
        )
        result[js] = replace(result[js], "await stage('stored')", "await stored()\n  await stage('stored')")
        result[js] = replace(
            result[js], "await stage('release')", "await stage('release')\n    await release()"
        )
    compile(result[py], py, "exec")
    return {k: v.encode() for k, v in result.items()}


def install(scripts, files):
    for k, data in files.items():
        path = scripts / k
        require(path.parent == scripts and not path.is_symlink(), "Wrong fixture path")
        if k == REGISTRY:
            require(sha256(path.read_bytes()).hexdigest() == FILES[k], "Wrong request gate")
        else:
            require(not path.exists(), "Test already installed")
        path.write_bytes(data)
