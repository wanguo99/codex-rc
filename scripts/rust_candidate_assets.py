"""Locked frontend sources and public payloads for the offline Rust candidate audit."""

import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

NOTICE = re.compile(r"(?:licen[cs]e|copying|notice|copyright)(?:[._-].*)?", re.I)
FINGERPRINT = re.compile(
    r"assets/[\w-]+(?:\.[\w-]+)*-[\w-]{8,}\.(?:js|css|ttf|woff2?|png|svg|webp|ico)", re.ASCII
)
NPM_PATH = re.compile(
    r"(?:node_modules/(?:@[\w.-]+/)?[\w.-]+/)*(node_modules/((?:@[\w.-]+/)?[\w.-]+))", re.ASCII
)
NPM_CACHE = Path("/opt/rc-npm/_cacache/content-v2/sha512")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(path.absolute() == path.resolve() and path.is_file(), f"Expected regular file {path.name}")
    return path.read_bytes()


class Notices:
    """Keep original UTF-8 bytes reconstructible, including line endings."""

    def __init__(self):
        self.components = {}
        self.texts = {}
        self.substitutions = {}

    def add(self, label, files):
        require(label not in self.components, f"Duplicate component {label}")
        require(files, f"Missing license text for {label}")
        refs = {}
        for name, data in sorted(files.items()):
            require(data.strip(), f"Empty notice for {label}/{name}")
            key = digest(data)
            self.texts[key] = data.decode("utf-8")
            refs[key] = name
        self.components[label] = refs

    def report(self):
        missing = sorted(
            label
            for label, refs in self.components.items()
            if not refs or not self.texts.keys() >= refs.keys()
        )
        require(not missing, f"Unresolved component notices {missing}")
        return {
            "requiresManualReview": True,
            "missingTexts": missing,
            "standardLicenseSources": self.substitutions,
            "components": self.components,
            "textsBySha256": self.texts,
        }


def npm_package(root, path, entry, cache=NPM_CACHE):
    """Verify the installed source against the exact sha512 tarball, without extracting it."""
    match = NPM_PATH.fullmatch(path)
    require(match and not {".", ".."}.intersection(path.split("/")), "Unexpected npm package path")
    name = match[2]
    folder = root / path
    manifest = json.loads(read(folder / "package.json"))
    version = entry["version"]
    require(manifest["name"] == name and manifest["version"] == version, f"Installed version mismatch {path}")
    license_id = entry.get("license")
    require(
        isinstance(license_id, str) and license_id.strip() and manifest.get("license") == license_id,
        f"Invalid license declaration {path}",
    )
    source = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    require(entry.get("resolved") == source, f"Unexpected npm source {path}")
    algorithm, _, value = entry["integrity"].partition("-")
    key = base64.b64decode(value, validate=True).hex()
    require(algorithm == "sha512" and len(key) == 128, f"Invalid npm integrity {path}")
    archive = cache / key[:2] / key[2:4] / key[4:]
    require(hashlib.sha512(read(archive)).hexdigest() == key, f"Wrong npm archive {path}")
    names, texts = set(), {}
    with tarfile.open(archive, "r:gz") as stream:
        for member in stream:
            if member.isdir():
                continue
            prefix, _, file = member.name.partition("/")
            require(
                member.isfile()
                and prefix in {"package", name.split("/")[-1]}
                and file not in names
                and not {"", "..", "."}.intersection(file.split("/")),
                f"Unexpected npm archive entry {path}",
            )
            names.add(file)
            body = stream.extractfile(member).read()
            require(read(folder / file) == body, f"Changed installed file {path}/{file}")
            if NOTICE.fullmatch(Path(file).name):
                texts[file] = body
    require("package.json" in names and any("/" not in key for key in texts), f"Missing npm notice {path}")
    return names, texts


def npm_inventory(root, tag, notices):
    manifest = json.loads(read(root / "package.json"))
    lock = read(root / "package-lock.json")
    packages = json.loads(lock)["packages"]
    for field in ("name", "version", "dependencies", "devDependencies", "license"):
        require(packages[""][field] == manifest[field], f"Frontend lock mismatch {field}")
    components, installed = {}, {}
    for path, entry in packages.items():
        # Vite and the Vue plugin supply generated helpers in addition to application imports.
        if not path or (
            entry.get("dev") and path not in {"node_modules/vite", "node_modules/@vitejs/plugin-vue"}
        ):
            continue
        require(
            NPM_PATH.fullmatch(path) and not {".", ".."}.intersection(path.split("/")),
            "Unexpected npm package path",
        )
        if entry.get("optional") and not (root / path).exists():
            continue
        files, texts = npm_package(root, path, entry)
        label = f"{tag}/{path}@{entry['version']}"
        notices.add(label, texts)
        installed.update({f"{path}/{file}": label for file in files})
        components[label] = {
            "source": entry["resolved"],
            "integrity": entry["integrity"],
            "license": entry["license"],
            "version": entry["version"],
            "renderedIn": [],
        }
    for package, version in manifest["dependencies"].items():
        path = "node_modules/" + package
        require(
            installed.get(path + "/package.json") == f"{tag}/{path}@{version}",
            f"Missing dependency {package}",
        )
    return {
        "version": manifest["version"],
        "lockSha256": digest(lock),
        "packages": components,
    }, installed


def verify_public(root, files, installed):
    for name, sources in {
        "pele": ["pele"],
        "xterm": ["@xterm/xterm", "@xterm/addon-fit"],
    }.items():
        file = f"assets/{name}-license.txt"
        original = b"\n".join(read(root / "node_modules" / source / "LICENSE") for source in sources)
        require(
            files.get(file) == digest(original) and read(root / "public" / file) == original,
            f"Missing or modified {name} notice",
        )
    # Vite emits small WOFF2 faces as data URLs. Audit those alongside the separate files.
    prefix = "node_modules/katex/dist/fonts/"
    fonts = {
        digest(read(root / path)): path
        for path in installed
        if path.startswith(prefix) and path.endswith(".woff2")
    }
    found = {}
    for name, sha in files.items():
        if name.endswith((".ttf", ".otf", ".woff", ".woff2")):
            require(
                sha in fonts and name.startswith("assets/" + Path(fonts[sha]).stem + "-"),
                f"Foreign font {name}",
            )
            found[name] = fonts[sha]
        if name.endswith(".css"):
            css = read(root / "dist" / name)
            for data in re.findall(rb"data:font/woff2;base64,([a-zA-Z0-9+/=]+)", css):
                key = digest(base64.b64decode(data, validate=True))
                require(key in fonts, f"Unknown inline font {name}")
                found[f"{name}#{key}"] = fonts[key]
    require(fonts and set(found.values()) == set(fonts.values()), "Incomplete KaTeX font set")
    return found


def frontend(root, tag, notices, *, verified_history=False):
    info, installed = npm_inventory(root, tag, notices)
    report = json.loads(
        subprocess.check_output(
            [
                "node",
                Path(__file__).with_suffix(".mjs"),
                root,
                "--modules",
                *(["--verified-history"] if verified_history else []),
            ],
            timeout=240,
        )
    )
    files = report["files"]
    manifest = None
    own = dict(files)
    if "portable-release.json" in files:
        manifest = json.loads(read(root / "dist/portable-release.json"))
        for item in manifest["retained"]:
            for suffix in ("", ".gz", ".br"):
                own.pop("assets/" + item["name"] + suffix, None)
    for chunk, modules in report["modules"].items():
        for module in modules:
            require(module in installed, f"Unverified module in {chunk}")
            chunks = info["packages"][installed[module]]["renderedIn"]
            if chunk not in chunks:
                chunks.append(chunk)
    info.update(
        fonts=verify_public(root, own, installed),
        modules=report["modules"],
        budget=report["budget"],
        encoded=report["encoded"],
        indexSha256=files["index.html"],
    )
    return info, files, manifest


def provenance(files, manifest, commit, previous, previous_commit):
    """Require the original previous distribution for every retained immutable asset."""
    if previous is None:
        require(manifest is None and previous_commit is None, "Missing previous frontend for retention")
        return {}
    require(
        previous_commit and re.fullmatch("[0-9a-f]{40}", previous_commit) and previous_commit != commit,
        "Expected distinct previous commit",
    )
    old = {name for name in previous if FINGERPRINT.fullmatch(name)}
    require(old and all(files.get(name) == previous[name] for name in old), "Prior asset missing or changed")
    if manifest is None:
        # Two independent builds can have the same workbench when only the backend changed.
        require(old == {name for name in files if FINGERPRINT.fullmatch(name)}, "Missing retention manifest")
        return {name: "shared" for name in sorted(old)}
    require(
        manifest["commit"] == commit
        and manifest["previousCommit"] == previous_commit
        and manifest["previousIndexSha256"] == previous["index.html"],
        "Previous release identity mismatch",
    )
    result = {}
    for group in ("retained", "shared"):
        for item in manifest[group]:
            name = "assets/" + item["name"]
            require(
                name not in result and name in old and item["sha256"] == previous[name],
                f"Unknown or duplicate retained source {name}",
            )
            result[name] = group
            if group == "retained":
                for suffix in (".br", ".gz"):
                    if name + suffix in files:
                        require(
                            files[name + suffix] == previous.get(name + suffix), "Foreign retained encoding"
                        )
    require(set(result) == old, "Incomplete prior asset inventory")
    return result
