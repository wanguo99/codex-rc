"""F24-079. Install a fixed Linux launcher for an existing trusted Rust publisher.

    rehearse EMPTY_PRIVATE_PREFIX [--reject-policy candidate|installed]
    install OWNER DELEGATE[,DELEGATE...] ROOT --publisher-sha256 SHA256
    verify  OWNER DELEGATE[,DELEGATE...] ROOT --publisher-sha256 SHA256

Rehearsal is unprivileged, below TMPDIR. Its generated command is inert. The two
administrator modes require an independently reviewed digest of ROOT/bin/rust-publish.
They never run that program. Invoke this trusted installer with isolated Python.

The public command takes no arguments or exactly --check. The private program
receives exactly two positional arguments, the registered original login name and
publish or check. It runs as OWNER, cwd ROOT, with a fresh environment. Use cwd
for the deployment root (a script's argv[0] may be /dev/fd/N). Select sources
and signing keys from fixed private per-caller configuration there. Refuse absent
bindings. The installer neither selects a source nor grants trust in an artifact.
"""

import argparse
from contextlib import ExitStack, contextmanager, nullcontext
import fcntl
import hashlib
import inspect
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys

COMMAND = "/usr/local/sbin/codex-rc-rust-release"
POLICY = "/etc/sudoers.d/codex-rc-rust-release"
NAME = re.compile("[a-z_][a-z0-9_-]{0,63}")
FIXTURE_ROOT = "/srv/codex-rc"
FIXTURE_PROGRAM = b"""#!/bin/sh
# Run only through the fixed owner entry in the verified installation directory.
set -eu
umask 077
[ "$#" -eq 2 ] || exit 2
case "$2" in
  check) exec ./codex-rc publish-local --publisher "$1" --check-only ;;
  publish) exec ./codex-rc publish-local --publisher "$1" ;;
  *) exit 2 ;;
esac
"""


# The following small functions also form the standalone command. They must
# depend only on the standard library, never on a checkout or the caller's cwd.
def require(condition, message):
    if not condition:
        raise ValueError(message)


def identity(name):
    import pwd

    record = pwd.getpwnam(name)
    require(record.pw_name == name and pwd.getpwuid(record.pw_uid).pw_name == name, "Account alias")
    return record.pw_uid, record.pw_gid


def metadata(info, principal, modes, *, directory=False):
    require((info.st_uid, info.st_gid) == principal, "Unexpected file ownership")
    require(stat.S_IMODE(info.st_mode) in modes, "Unexpected permissions")
    if directory:
        require(stat.S_ISDIR(info.st_mode), "Expected real directory")
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected single-link regular file")


@contextmanager
def publisher(root, principal, digest, *, prefix=Path("/")):
    """Pin both cwd and executable until dispatch. Never follow a deployment link."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    with ExitStack() as stack:
        parts = root.relative_to(prefix).parts
        require(parts and ".." not in parts, "Noncanonical deployment root")
        parent = os.open(prefix, flags)
        stack.callback(os.close, parent)
        for part in parts[:-1]:
            parent = os.open(part, flags, dir_fd=parent)
            stack.callback(os.close, parent)
            info = os.fstat(parent)
            require(
                info.st_uid in {0, principal[0]} and not info.st_mode & 0o7022, "Unsafe deployment ancestor"
            )
        base = os.open(parts[-1], flags, dir_fd=parent)
        stack.callback(os.close, base)
        metadata(os.fstat(base), principal, {0o700}, directory=True)
        directory = os.open("bin", flags, dir_fd=base)
        stack.callback(os.close, directory)
        metadata(os.fstat(directory), principal, {0o700}, directory=True)
        path = root / "bin/rust-publish"
        before = os.stat("rust-publish", dir_fd=directory, follow_symlinks=False)
        metadata(before, principal, {0o700})
        require(before.st_size > 0, "Missing publisher content")
        fd = os.open("rust-publish", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        stack.callback(os.close, fd)
        require(os.path.samestat(before, os.fstat(fd)), "Publisher changed")
        actual = hashlib.sha256()
        while block := os.read(fd, 1024 * 1024):
            actual.update(block)
        after = os.fstat(fd)
        metadata(after, principal, {0o700})
        metadata(os.fstat(base), principal, {0o700}, directory=True)
        metadata(os.fstat(directory), principal, {0o700}, directory=True)
        require(
            actual.hexdigest() == digest
            and before.st_ctime_ns == after.st_ctime_ns
            and os.path.samestat(after, path.lstat())
            and os.path.samestat(os.fstat(directory), path.parent.lstat())
            and os.path.samestat(os.fstat(base), root.lstat()),
            "Publisher or deployment changed",
        )
        os.lseek(fd, 0, os.SEEK_SET)
        yield base, fd


def dispatch(owner, accounts, command, uid, euid, args, env, lookup):
    """Return only a fixed delegation or the two arguments for the private program."""
    require(args in ([], ["--check"]), "Only --check or no arguments accepted")
    require(uid == euid and uid > 0, "Invalid release identity")
    actor = next((name for name, (number, _) in accounts.items() if number == uid), None)
    require(actor is not None and lookup(actor) == accounts[actor], "Unregistered or changed account")
    delegated = any(key in env for key in ("SUDO_USER", "SUDO_UID", "SUDO_GID", "SUDO_COMMAND"))
    if actor != owner:
        require(not delegated and lookup(owner) == accounts[owner], "Invalid delegation")
        return "delegate", ["/usr/bin/sudo", "-n", "-H", "-u", owner, "--", command, *args]
    if delegated:
        actor = env.get("SUDO_USER")
        require(actor in accounts and actor != owner, "Unexpected delegated account")
        number, group = accounts[actor]
        require(
            env.get("SUDO_UID") == str(number)
            and env.get("SUDO_GID") == str(group)
            and env.get("SUDO_COMMAND") == " ".join([command, *args])
            and lookup(actor) == (number, group),
            "Invalid delegated identity or action",
        )
    return "owner", [actor, "check" if args else "publish"]


def launch(owner, accounts, command, root, digest, active):
    require(active, "Rehearsal command disabled")
    kind, args = dispatch(
        owner, accounts, command, os.getuid(), os.geteuid(), sys.argv[1:], os.environ, identity
    )
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
    os.umask(0o077)
    if kind == "delegate":
        os.execve(args[0], args, env)
        return
    with publisher(Path(root), accounts[owner], digest) as (base, fd):
        os.fchdir(base)
        # Linux scripts need the verified descriptor to survive the interpreter exec.
        os.set_inheritable(fd, True)
        os.execve(fd, [root + "/bin/rust-publish", *args], env)


def authorized(owner, delegates, lookup):
    names = [owner, *sorted(delegates.split(","))]
    require(
        all(name != "root" and NAME.fullmatch(name) for name in names),
        "Expected explicit Linux account names",
    )
    require(len(set(names)) == len(names), "Duplicate release account")
    result = {}
    for name in names:
        uid, gid = lookup(name)
        require(
            all(type(n) is int and 0 < n < 2**32 - 1 for n in (uid, gid)), "Privileged or invalid account"
        )
        require(uid not in {other[0] for other in result.values()}, "Shared account uid")
        result[name] = (uid, gid)
    return result


def materials(owner, accounts, root, digest, *, active):
    require(
        re.fullmatch(r"/[a-zA-Z0-9_./-]+", root)
        and str(Path(root)) == root
        and not root.startswith("//")
        and ".." not in Path(root).parts,
        "Expected an absolute canonical deployment root",
    )
    require(re.fullmatch("[0-9a-f]{64}", digest), "Expected trusted publisher SHA-256")
    delegates = ",".join(sorted(name for name in accounts if name != owner))
    accounts = authorized(owner, delegates, accounts.__getitem__)
    policy = f'{delegates} ALL=({owner}) NOPASSWD: NOSETENV: {COMMAND} "", {COMMAND} --check\n'
    # Embed only the reviewed runtime, plus immutable constants. No import of
    # the installer, private configuration, shell evaluation or argument passthrough.
    code = (
        "#!/usr/bin/python3 -ISB\n"
        "from contextlib import ExitStack, contextmanager\n"
        "from pathlib import Path\n"
        "import hashlib, os, stat, sys\n\n"
    )
    for function in (require, identity, metadata, publisher, dispatch, launch):
        code += inspect.getsource(function) + "\n"
    code += f"CONFIG = {(owner, accounts, COMMAND, root, digest, active)!r}\n"
    code += (
        "if __name__ == '__main__':\n"
        "    try:\n"
        "        launch(*CONFIG)\n"
        "    except (KeyError, OSError, ValueError):\n"
        "        sys.exit('Fixed Rust release command refused')\n"
    )
    compile(code, COMMAND, "exec")
    return code.encode("ascii"), policy.encode("ascii")


def check_policy(path):
    """Administrator mode only. Check the candidate, then the complete active policy."""
    args = ["-cf", str(path)] if path is not None else ["-c"]
    result = subprocess.run(
        ["/usr/sbin/visudo", *args],
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        cwd="/",
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    require(result.returncode == 0, "Authorization policy rejected")


def parent_fd(stack, prefix, path, principal):
    """Open every component relative to the already verified directory."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(prefix, flags)
    stack.callback(os.close, current)
    if prefix != Path("/"):
        metadata(os.fstat(current), principal, {0o700}, directory=True)
    for part in path.parent.relative_to(prefix).parts:
        current = os.open(part, flags, dir_fd=current)
        stack.callback(os.close, current)
        modes = {0o700, 0o750, 0o755} if part == "sudoers.d" else {0o755}
        metadata(os.fstat(current), principal, modes, directory=True)
    return current


class Target:
    """One exact root-managed file. Existing material is never repaired in place."""

    def __init__(self, stack, prefix, path, data, mode, principal):
        self.prefix = prefix
        self.path, self.data, self.mode, self.principal = path, data, mode, principal
        self.directory = parent_fd(stack, prefix, path, principal)
        self.fd = None

    def verify(self, *, optional=False, candidate=None):
        directory = self.directory
        path = candidate or self.path
        with ExitStack() as check:
            current = parent_fd(check, self.prefix, path, self.principal)
            require(os.path.samestat(os.fstat(directory), os.fstat(current)), "Parent changed")
        try:
            before = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            if optional:
                return False
            raise
        metadata(before, self.principal, {self.mode})
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(fd)
            metadata(opened, self.principal, {self.mode})
            require(
                os.path.samestat(before, opened)
                and (self.fd is None or os.path.samestat(opened, os.fstat(self.fd)))
                and opened.st_size == len(self.data)
                and stream.read(len(self.data) + 1) == self.data
                and opened.st_ctime_ns == os.fstat(fd).st_ctime_ns
                and os.path.samestat(opened, path.lstat()),
                "Refusing different release material",
            )
        return True

    @contextmanager
    def stage(self, stack):
        name = "." + self.path.name + "." + secrets.token_hex(12)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.directory)
        stack.callback(os.close, fd)
        self.fd = fd
        try:
            with os.fdopen(fd, "wb", closefd=False) as output:
                output.write(self.data)
                output.flush()
                os.fchmod(fd, self.mode)
                os.fsync(fd)
            metadata(os.fstat(fd), self.principal, {self.mode})
            yield self.path.with_name(name)
        finally:
            self.remove_own(name)

    def link(self, source):
        # linkat never overwrites a concurrent winner. Keep the staging fd open
        # until the transaction ends so an inode cannot be recycled on rollback.
        self.verify(candidate=source)
        os.link(
            source.name,
            self.path.name,
            src_dir_fd=self.directory,
            dst_dir_fd=self.directory,
            follow_symlinks=False,
        )

    def remove_own(self, name):
        try:
            info = os.stat(name, dir_fd=self.directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        require(os.path.samestat(info, os.fstat(self.fd)), "Concurrent replacement retained")
        os.unlink(name, dir_fd=self.directory)
        os.fsync(self.directory)


def provision(prefix, root, owner, accounts, digest, *, verify=False, rehearsal=False, validate=check_policy):
    """Validate before publication. Roll back new links in reverse order on any failure."""
    command, policy = materials(owner, accounts, root, digest, active=not rehearsal)
    admin = (os.geteuid(), os.getegid())
    principal = admin if rehearsal else accounts[owner]
    deployment = prefix / root[1:]
    require(prefix.is_absolute() and prefix.resolve(strict=True) == prefix, "Unsafe prefix")
    if rehearsal:
        private_prefix(prefix)
        require(validate is not check_policy, "Expected offline policy validation")
    else:
        require(prefix == Path("/") and admin == (0, 0) and os.getuid() == 0, "Administrator required")
        require(validate is check_policy, "Expected system policy validation")
    with ExitStack() as stack:
        public = Target(stack, prefix, prefix / COMMAND[1:], command, 0o755, admin)
        rule = Target(stack, prefix, prefix / POLICY[1:], policy, 0o440, admin)
        fcntl.flock(rule.directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with publisher(deployment, principal, digest, prefix=prefix):
            pass
        have_command = public.verify(optional=not verify)
        have_policy = rule.verify(optional=not verify)
        with ExitStack() as rollback:
            # Dotted staging names are ignored by sudoers includedir.
            with nullcontext(rule.path) if have_policy else rule.stage(stack) as staged:
                validate(staged)
                if not have_command:
                    with public.stage(stack) as script:
                        public.link(script)
                        rollback.callback(public.remove_own, public.path.name)
                    public.verify()
                if not have_policy:
                    rule.link(staged)
                    rollback.callback(rule.remove_own, rule.path.name)
            public.verify()
            rule.verify()
            validate(None)
            public.verify()
            rule.verify()
            with publisher(deployment, principal, digest, prefix=prefix):
                pass
            if not rehearsal:
                require(all(identity(name) == pair for name, pair in accounts.items()), "Account changed")
            rollback.pop_all()
        return int(not have_command) + int(not have_policy)


def private_prefix(prefix):
    parent = Path(os.environ["TMPDIR"]).resolve(strict=True)
    require(
        os.getuid() == os.geteuid() != 0
        and prefix.is_absolute()
        and prefix != parent
        and prefix.is_relative_to(parent)
        and not prefix.is_relative_to("/tmp")
        and prefix.resolve(strict=True) == prefix,
        "Use a dedicated private rehearsal directory beneath TMPDIR outside /tmp",
    )
    metadata(prefix.lstat(), (os.geteuid(), os.getegid()), {0o700}, directory=True)


def rehearsal(prefix, *, reject=None, verify=False):
    """Use synthetic names and numeric identities without querying the system account database."""
    private_prefix(prefix)
    deployment = prefix / FIXTURE_ROOT[1:]
    if not verify and not any(prefix.iterdir()):
        for relative in ("usr", "usr/local", "usr/local/sbin", "etc", "etc/sudoers.d", "srv"):
            path = prefix / relative
            path.mkdir(mode=0o700)
            path.chmod(0o755)
        deployment.mkdir(mode=0o700)
        (deployment / "bin").mkdir(mode=0o700)
        program = deployment / "bin/rust-publish"
        with program.open("xb") as stream:
            stream.write(FIXTURE_PROGRAM)
            os.fchmod(stream.fileno(), 0o700)
    ids = {"rc_service": (31001, 32001), "build_a": (31002, 32002), "build_b": (31003, 32003)}
    accounts = authorized("rc_service", "build_b,build_a", ids.__getitem__)

    def validate(candidate):
        # A deliberately narrow fixture oracle, not a replacement for visudo.
        path = candidate if candidate is not None else prefix / POLICY[1:]
        expected = (
            b'build_a,build_b ALL=(rc_service) NOPASSWD: NOSETENV: /usr/local/sbin/codex-rc-rust-release "", '
            b"/usr/local/sbin/codex-rc-rust-release --check\n"
        )
        metadata(path.lstat(), (os.geteuid(), os.getegid()), {0o440})
        require(path.read_bytes() == expected, "Unexpected offline policy")
        phase = "candidate" if candidate is not None else "installed"
        require(reject != phase, f"Simulated {phase} policy refusal")

    return provision(
        prefix,
        FIXTURE_ROOT,
        "rc_service",
        accounts,
        hashlib.sha256(FIXTURE_PROGRAM).hexdigest(),
        verify=verify,
        rehearsal=True,
        validate=validate,
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(dest="mode", required=True)
    offline = modes.add_parser("rehearse", allow_abbrev=False)
    offline.add_argument("prefix", type=Path)
    offline.add_argument("--verify", action="store_true")
    offline.add_argument("--reject-policy", choices=("candidate", "installed"))
    for name in ("install", "verify"):
        mode = modes.add_parser(name, allow_abbrev=False)
        mode.add_argument("owner")
        mode.add_argument("delegates")
        mode.add_argument("root")
        mode.add_argument("--publisher-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.mode == "rehearse":
            created = rehearsal(args.prefix, reject=args.reject_policy, verify=args.verify)
            print(f"PASS offline rehearsal, {created} new files, synthetic policy checks only")
        else:
            require(os.getuid() == os.geteuid() == os.getegid() == 0, "Administrator required")
            require(sys.flags.isolated and sys.platform == "linux", "Use isolated Python on Linux")
            accounts = authorized(args.owner, args.delegates, identity)
            created = provision(
                Path("/"),
                args.root,
                args.owner,
                accounts,
                args.publisher_sha256,
                verify=args.mode == "verify",
            )
            print(f"PASS fixed Rust release authorization, {created} new files, no publication performed")
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        sys.exit(f"Release entry refused: {reason}")


if __name__ == "__main__":
    main()
