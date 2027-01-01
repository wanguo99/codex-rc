"""F24-099 and F24-161 browser baseline. BINARY --dist frontend/dist [--previous-dist OLD --require-retained].

Run the stock portable upgrade and reconnect Chromium across a private Rust
restart in separate offline workers. An unstaged executable proves only shared
lazy assets. A staged one requires its exact previous distribution. Use
--require-retained to require an embedded previous-only SettingsDialog JS.
When the old tab predates a marked intermediate release, pass that measured
program and SHA-256 too. Validate both consecutive transitions before Chromium.
"""

import argparse
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import tempfile

from rust_candidate_assets import provenance
from rust_linux_candidate import (
    FINGERPRINT,
    ROOT,
    Rejected,
    check_package,
    clean_index,
    digest,
    document,
    offline,
    package_info,
    require,
    retained,
    sha,
    web_digest,
    workbench,
)
from rust_retain_assets import INDEX, MANIFEST, PREPARE, clean_files, hashes, node, retain, write_files
from test_rust_retain_assets import EARLIER, PREVIOUS, compressed, fixture, snapshot


def entry(files):
    (name,) = re.findall(rb'<script[^>]*type="module"[^>]*src="/(assets/index-[\w-]+\.js)"', files[INDEX])
    return name.decode()


def settings(files):
    paths = []
    for ext in ("js", "css"):
        (path,) = (name for name in files if re.fullmatch(r"assets/SettingsDialog-[\w-]+\." + ext, name))
        paths.append(path)
    return paths


def previous_name(name):
    return re.sub(r"[\w-]{8}(?=\.(?:css|js)$)", sha(b"previous/" + name.encode())[:8], name)


def synthetic(clean, *, distinct):
    # A changed lazy import also changes its importers. Follow Vite's reverse
    # references (including cycles) so no immutable name ever changes bytes.
    changed = {entry(clean)}
    if distinct:
        changed.update(settings(clean))
    candidates = {n for n in clean if FINGERPRINT.fullmatch(n) and n.endswith((".js", ".css"))}
    while True:
        renamed = {Path(n).name.encode(): Path(previous_name(n)).name.encode() for n in changed}
        pattern = re.compile(b"|".join(map(re.escape, sorted(renamed, key=len, reverse=True))))
        others = {n for n in candidates - changed if pattern.search(clean[n])}
        if not others:
            break
        changed.update(others)

    old = dict(clean)
    for name in changed | {INDEX}:
        data = pattern.sub(lambda m: renamed[m[0]], clean[name])
        if name == INDEX:
            old[name] = data
            continue
        target = previous_name(name)
        require(target not in old, "Synthetic filename collision")
        for suffix in ("", ".br", ".gz"):
            old.pop(name + suffix, None)
        if data == clean[name]:
            data += b"\n/* synthetic predecessor */\n"
        old.update(compressed(target, data) if len(data) >= 1024 else {target: data})
    require(entry(old) != entry(clean), "Expected a previous entry")
    require(all((name not in clean) == distinct for name in settings(old)), "Unexpected lazy asset overlap")
    # Stamp a copy with the original packager. No third-generation bytes are
    # inherited. Check both the packaged HTML and its exact pre-stamp baseline.
    with tempfile.TemporaryDirectory(dir=offline()) as task:
        root = Path(task)
        prior, dist = root / "earlier", root / "web/dist"
        write_files(prior, old)
        write_files(dist, old)
        node(root, [PREPARE, prior, dist, EARLIER, PREVIOUS])
        stamped = workbench(dist)
    _, report = retained(stamped, PREVIOUS)
    require(not report["retained"] and not report["assetHistory"], "Unexpected prior history")
    require(sha(old[INDEX]) == report["previousIndexSha256"], "Unexpected pre-stamp index")
    require(clean_index(stamped[INDEX], PREVIOUS) == old[INDEX], "Previous build marker drift")
    require(clean_files(stamped, PREVIOUS, {"files": hashes(old)}) == old, "Previous payload drift")
    return stamped


def verify_history(files, commit, old):
    origins, report = retained(files, commit)
    previous = report["previousCommit"]
    prior, _ = retained(old, previous)
    require("retained" not in prior.values(), "Expected a single predecessor")
    bound = provenance(hashes(files), report, commit, hashes(old), previous)
    require(bound == origins, "Previous source mismatch")
    return origins, report


def stage_synthetic(root, clean, commit):
    old = synthetic(clean, distinct=True)
    fixture(root, old, clean)
    current = root / "src/frontend/dist"
    first = retain(root, PREVIOUS, commit)
    require(first["changed"] and first["skippedEncodings"] == 0, "Incomplete synthetic staging")
    before = snapshot(current)
    for verify in (False, True):
        result = retain(root, PREVIOUS, commit, verify=verify)
        require(not result["changed"] and snapshot(current) == before, "Staging retry mutated candidate")
    staged = workbench(current)
    origins, report = verify_history(staged, commit, old)
    require(
        report["previousCommit"] == PREVIOUS and report["previousIndexSha256"] == sha(old[INDEX]),
        "Stale previous index",
    )
    require(all(origins[n] == "retained" for n in settings(old)), "Missing old lazy assets")
    require(len(report["assetHistory"]) == 1 and first["shared"] > 0, "Incomplete asset history")
    print("PASS synthetic marked predecessor, repeated staging and verify", json.dumps(first), flush=True)
    return old


def portable(root, clean, commit, files, old):
    prior = root / "previous/frontend/dist"
    current = root / "src/frontend/dist"
    if MANIFEST in files:
        label = "embedded candidate and supplied previous assets"
        write_files(prior, old)
        write_files(current, files)
    else:
        label = "synthetic marked predecessor and staged copy"
        old = stage_synthetic(root, clean, commit)
    before = snapshot(current)
    write_files(root / "previous/docs", {"api-v2.json": (ROOT / "docs/api-v2.json").read_bytes()})
    subprocess.run(
        ["node", ROOT / "frontend/tests/portable-upgrade.mjs", prior, current],
        cwd=root,
        stdin=subprocess.DEVNULL,
        check=True,
        timeout=90,
    )
    require(workbench(prior) == old and snapshot(current) == before, "Portable browser changed its inputs")
    print("PASS stock portable (fixture API)", label, flush=True)


def export(root, binary):
    info = document(package_info(binary))
    commit = info["commit"]
    exported = root / "exported"
    subprocess.run(
        [binary, "--export-public-assets", exported],
        cwd=root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=30,
    )
    files = workbench(exported)
    check_package(info, commit, hashes(files))
    return commit, files


def inherited_origins(root, args, clean, commit, files, old):
    from rust_retained_history import verify_staged

    # The prior tab's original assets must match the intermediate program,
    # then the exact stock transition from that stamped program to this one.
    binary = args.intermediate_binary
    require(digest(binary) == args.intermediate_sha256, "Unexpected intermediate program")
    stage = root / "intermediate"
    stage.mkdir(mode=0o700)
    previous, intermediate = export(stage, binary)
    require(digest(binary) == args.intermediate_sha256, "Intermediate program changed")
    prior, _ = verify_history(intermediate, previous, old)
    plan = verify_staged(intermediate, clean, files, previous, commit)
    for name in settings(old):
        require(
            prior.get(name) == plan.origins.get(name) == "retained" and files[name] == old[name],
            "Expected two consecutive generations of retained settings",
        )
    return plan.origins


def candidate(root, args, clean):
    commit, files = export(root, args.binary)
    derived = clean_files(files, commit, {"files": hashes(clean)}, inherited=bool(args.intermediate_binary))
    require(derived == clean, "Stock dist differs")
    if MANIFEST not in files:
        require(not args.previous_dist and not args.require_retained, "No embedded portable-release.json")
        old = synthetic(clean, distinct=False) if args.case == "rust" else None
        mode = "shared lazy assets only, no embedded history"
    else:
        require(args.previous_dist, "Need --previous-dist for the embedded release")
        old = workbench(args.previous_dist.resolve(strict=True))
        if args.intermediate_binary:
            origins = inherited_origins(root, args, clean, commit, files, old)
        else:
            origins, _ = verify_history(files, commit, old)
        mode = origins[settings(old)[0]] + " lazy JS, embedded history"
        if args.require_retained:
            require(origins[settings(old)[0]] == "retained", "Settings JS is shared, not retained")
    print(args.case, "candidate", commit, web_digest(hashes(files)), mode, flush=True)
    return commit, files, old


def tls_pin(pem):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    key = x509.load_pem_x509_certificate(pem).public_key()
    spki = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(spki).digest()).decode()


def public_http(url, cert, files, lazy, current_lazy):
    import httpx

    tls = ssl.create_default_context(cafile=str(cert))
    with httpx.Client(base_url=url, verify=tls, trust_env=False, timeout=10) as client:
        for path, name in (("/", INDEX), ("/login", INDEX), ("/sw.js", "sw.js")):
            r = client.get(path)
            require(r.status_code == 200 and r.content == files[name], "Unexpected public shell")
            require(r.headers["cache-control"] == "no-store", "Cached mutable shell")
        for name in sorted(set(lazy + current_lazy)):
            for coding, suffix in (("identity", ""), ("br", ".br"), ("gzip", ".gz")):
                expected = files.get(name + suffix, files[name])
                encoding = coding if suffix and name + suffix in files else None
                with client.stream("GET", "/" + name, headers={"Accept-Encoding": coding}) as r:
                    require(r.status_code == 200 and b"".join(r.iter_raw()) == expected, "Wrong lazy bytes")
                    require(r.headers.get("content-encoding") == encoding, "Wrong lazy encoding")
                    require(r.headers["vary"] == "Accept-Encoding", "Missing encoding hint")
                    require(
                        r.headers["cache-control"] == "public, max-age=31536000, immutable",
                        "Mutable lazy response",
                    )
                    mime = "text/css" if name.endswith(".css") else "text/javascript"
                    require(r.headers["content-type"].split(";")[0] == mime, "Wrong lazy MIME")
        for path in (MANIFEST, lazy[0] + ".gz", lazy[1] + ".br"):
            r = client.get("/" + path)
            require(r.status_code == 404 and r.headers["cache-control"] == "no-store", "Exposed metadata")
        if MANIFEST not in files:
            for name in lazy:
                previous = previous_name(name)
                require(
                    previous not in files and client.get("/" + previous).status_code == 404,
                    "Unexpected prior asset",
                )
            print(
                "LIMIT unstaged Rust returns HTTP 404 for both synthetic previous-only settings URLs",
                flush=True,
            )


def shell(files):
    return {
        "entry": "/" + entry(files),
        "sha256": sha(files[INDEX]),
        "marker": document(files[MANIFEST])["commit"] if MANIFEST in files else None,
    }


async def browser(options, restart, observer):
    from test_rust_workspace_frames import count

    proc = await asyncio.create_subprocess_exec(
        "node",
        Path(__file__).with_name("rust_retained_browser.mjs"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(110):
            proc.stdin.write(json.dumps(options).encode() + b"\n")
            await proc.stdin.drain()
            streams = {}
            for step, expected in (("switch", 1), ("recovered", 1), ("two", 2), ("single", 1), ("reload", 1)):
                require(
                    await proc.stdout.readline() == (step + "\n").encode(), f"Missing browser step {step}"
                )
                await count(observer, expected)
                streams[step] = expected
                if step == "switch":
                    restart()
                proc.stdin.write(b"ready\n")
                await proc.stdin.drain()
            line = await proc.stdout.readline()
            require(await proc.wait() == 0 and line, "Browser failed after switching")
            await count(observer, 0)
            streams["closed"] = 0
            return document(line) | {"eventStreams": streams}
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 3)
            except TimeoutError:
                proc.kill()
                await proc.wait()


async def exercise(root, binary, files, old, current_lazy):
    from rust_cli import free_port
    from rust_contract import finish
    from rust_diff import start_rust
    from rust_fixture import login, success
    from test_rust_accounts import rotate

    port = free_port()
    require(port >= 1024 and port not in {7002, 8001}, "Expected a private ephemeral port")
    url = f"https://127.0.0.1:{port}"
    (root / "known_hosts").touch(mode=0o600)
    password = secrets.token_urlsafe(24)
    lazy = settings(old)
    # Before restart only the prior shell and public files that differ from
    # the embedded version need an overlay. All API/WS requests hit Rust.
    prior = root / "before"
    overlay = {
        n: data
        for n, data in old.items()
        if data != files.get(n) and (n in (INDEX, "sw.js", "assets/boot.js") or FINGERPRINT.fullmatch(n))
    }
    write_files(prior, overlay)
    with ExitStack() as service:
        initial, cert, db = service.enter_context(start_rust(root, port, binary))
        pem, inode = cert.read_bytes(), db.stat().st_ino
        async with login(url, cert.parent, initial) as admin:
            await rotate(admin, initial, password)
            baseline = success(await admin.get("appearance"))

        def restart():
            service.close()
            boot, new_cert, new_db = service.enter_context(start_rust(root, port, binary))
            require(boot is None and new_cert.read_bytes() == pem, "New bootstrap or TLS identity")
            require(new_db.samefile(db) and new_db.stat().st_ino == inode, "Database was replaced")

        options = {
            "url": url,
            "pin": tls_pin(pem),
            "password": password,
            "previous": shell(old),
            "current": shell(files),
            "directory": str(prior),
            "overlay": list(overlay),
            "lazy": {"/" + n: sha(old[n]) for n in lazy},
            "currentLazy": {"/" + n: sha(files[n]) for n in current_lazy},
            "revision": baseline["revision"],
        }
        async with login(url, cert.parent, password) as observer:
            result = await browser(options, restart, observer)
            final = success(await observer.get("appearance"))
            require(final["revision"] == result["revision"] == baseline["revision"] + 2, "Unexpected writes")
            require(final["settings"]["theme"] == result["theme"], "Lost appearance write")
        # Let the cold browser import happen before the independent raw-byte probes.
        public_http(url, cert, files, lazy, current_lazy)
        finish()
    print("PASS Rust HTTPS/WSS restart, cold lazy assets, repeated reads and writes", json.dumps(result))


def run(args):
    from rust_diff import private_environment

    args.binary = args.binary.resolve(strict=True)
    dist = args.dist.resolve(strict=True)
    clean = workbench(dist)
    binary_sha = digest(args.binary)
    node_dir = Path(shutil.which("node")).parent
    with tempfile.TemporaryDirectory(dir=offline()) as work, private_environment(Path(work)):
        root = offline()
        os.environ.update(
            TMP=str(root), TEMP=str(root), SQLITE_TMPDIR=str(root), PATH=f"{node_dir}:{os.defpath}"
        )
        commit, files, old = candidate(root, args, clean)
        if args.case == "portable":
            portable(root, clean, commit, files, old)
        else:
            asyncio.run(exercise(root, args.binary, files, old, settings(clean)))
    require(digest(args.binary) == binary_sha and workbench(dist) == clean, "Mounted inputs changed")
    if args.previous_dist:
        require(workbench(args.previous_dist.resolve()) == old, "Previous dist changed")


def launch(args, case):
    from rust_soak_container import isolated, mount, node_modules, worker

    with isolated(args) as (root, cmd, inputs, image):
        disabled = root / "disabled"
        disabled.touch(mode=0o400)
        for name in ("frontend/package.json", "frontend/scripts", "frontend/tests", "docs/api-v2.json"):
            inputs.extend(mount(ROOT / name, "/src/" + name))
        flags = ["--case", case]
        if args.previous_dist:
            inputs.extend(mount(args.previous_dist, "/previous"))
            flags.extend(["--previous-dist", "/previous"])
        if args.require_retained:
            flags.append("--require-retained")
        if args.intermediate_binary:
            inputs.extend(mount(args.intermediate_binary, "/intermediate"))
            flags.extend(
                ["--intermediate-binary", "/intermediate", "--intermediate-sha256", args.intermediate_sha256]
            )
        result = worker(
            cmd,
            [
                "--network",
                "none",
                *inputs,
                *mount(disabled, "/usr/bin/systemctl"),
                *mount(ROOT / ".local/verify/browser", "/browser"),
                *mount(node_modules(), "/src/frontend/node_modules"),
                "-e",
                "PLAYWRIGHT_BROWSERS_PATH=/browser",
                image,
                "python",
                "-B",
                "scripts/test_rust_retained_browser.py",
                "/candidate",
                "--dist",
                "frontend/dist",
                *flags,
            ],
            timeout=220,
        )
        print(result.stdout.decode(), end="", flush=True)
        return result.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--previous-dist", type=Path)
    parser.add_argument("--intermediate-binary", type=Path)
    parser.add_argument("--intermediate-sha256")
    parser.add_argument("--require-retained", action="store_true")
    parser.add_argument("--case", choices=("portable", "rust"), help="Run only this case")
    args = parser.parse_args()
    if args.intermediate_binary is not None or args.intermediate_sha256 is not None:
        if not (
            args.previous_dist
            and args.require_retained
            and args.intermediate_binary
            and re.fullmatch("[0-9a-f]{64}", args.intermediate_sha256 or "")
        ):
            parser.error("Need the original older dist, --require-retained, intermediate program and digest")
    if not Path("/.dockerenv").exists():
        cases = [args.case] if args.case else ["rust", "portable"]
        with ThreadPoolExecutor(max_workers=len(cases)) as pool:
            return max(pool.map(lambda case: launch(args, case), cases))
    if not args.case:
        parser.error("Each network-none worker must select one case")
    try:
        run(args)
    except Rejected as error:
        print("FAIL", error, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
