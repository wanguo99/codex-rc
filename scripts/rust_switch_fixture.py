#!/usr/bin/env -S -i LD_LIBRARY_PATH=/opt/python/lib HOME=/r/home TMPDIR=/r/tmp TMP=/r/tmp TEMP=/r/tmp XDG_CACHE_HOME=/r/cache /opt/python/bin/python3 -IB
"""A private service supervisor and its fixed, container-only systemctl client.

The executable copy at /usr/bin/systemctl cannot spawn processes or accept
paths. It only forwards a small set of unit operations to the test's socket.
"""

from contextlib import closing, contextmanager
import hashlib
from http.client import HTTPException, HTTPSConnection
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import pty
import re
import secrets
import select
import shutil
import socket
import socketserver
import ssl
import stat
import subprocess
import sys
import threading
import time

RUN = Path("/r")
ROOT = RUN / "install"
EXE = ROOT / "codex-rc"
CONFIG = ROOT / "config/central.toml"
CERT = ROOT / "config/loopback.crt"
KEY = ROOT / "config/loopback.key"
STATE = ROOT / "state/central"
INBOX = RUN / "inbox"
BINDINGS = ROOT / "config/binary-publishers"
UNITS = RUN / "units"
USER_UNITS = RUN / "home/.config/systemd/user"
INPUTS = Path("/inputs")
CONTROL = RUN / "systemctl.sock"
SYSTEMCTL = Path("/usr/bin/systemctl")
JOURNALCTL = Path("/usr/bin/journalctl")
RECORDS = RUN / "fixture-records.jsonl"
SERVICE = "codex-rc-rust.service"
FRPC = "codex-rc-frpc.service"
UPDATER = "codex-rc-rust-update.service"
FRPC_PID = 424242
WAKE = ("--user", "--no-block", "start", UPDATER)
RELOAD = ("--user", "daemon-reload")
ENABLE = ("--user", "enable", "--now", "codex-rc-rust-update.timer")
START = ("--user", "start", SERVICE)
STOP = ("--user", "stop", SERVICE)
SHOW = {
    ("--user", "show", unit, "-p", field, "--value"): (unit, field)
    for unit in (SERVICE, FRPC)
    for field in ("MainPID", "ActiveState")
}
PROBE = ("--user", "--no-pager", "show", SERVICE, "--property=ActiveState,MainPID")
ALLOWED = {START, STOP, WAKE, RELOAD, ENABLE, PROBE, *SHOW}
ENV = {
    "PATH": "/opt/python/bin:/usr/bin:/bin",
    "HOME": "/r/home",
    "XDG_CACHE_HOME": "/r/cache",
    "XDG_CONFIG_HOME": "/r/home/.config",
    "XDG_RUNTIME_DIR": "/r/run",
    **dict.fromkeys(("TMPDIR", "TEMP", "TMP", "SQLITE_TMPDIR"), "/r/tmp"),
}


class Failure(Exception):
    """Fixed diagnostic without cookies, credentials, child output or input paths."""


def check(condition, label):
    if not condition:
        raise Failure(label)


def isolated():
    check(
        os.geteuid() != 0
        and re.fullmatch(r"rc-switch-[0-9a-f]{16}", socket.gethostname())
        and {name for _, name in socket.if_nameindex()} == {"lo"}
        and os.statvfs("/").f_flag & os.ST_RDONLY
        and os.statvfs(SYSTEMCTL).f_flag & os.ST_RDONLY
        and SYSTEMCTL.is_file()
        and not SYSTEMCTL.is_symlink()
        and SYSTEMCTL.read_bytes() == Path("/work/rust_switch_fixture.py").read_bytes()
        and RUN.resolve(strict=True) == RUN
        and RUN.stat().st_uid == os.geteuid()
        and stat.S_IMODE(RUN.stat().st_mode) == 0o700,
        "isolated switch container required",
    )


def journal(args):
    """Return only the recorded service lifecycle from this disposable namespace."""
    isolated()
    check(Path(__file__) == JOURNALCTL and len(args) == 10, "unexpected journal query")
    check(
        args[:3] == ("--quiet", "--no-pager", "--boot")
        and re.fullmatch(r"--since=@[0-9]+", args[3])
        and re.fullmatch(r"--until=@[0-9]+", args[4])
        and args[5:]
        == (
            "--lines=501",
            "--output=json",
            "--output-fields=MESSAGE,PRIORITY,_PID,_UID,_SYSTEMD_USER_UNIT",
            f"_UID={os.geteuid()}",
            f"_SYSTEMD_USER_UNIT={SERVICE}",
        ),
        "unsupported journal query",
    )
    private(RECORDS, 0o600)
    sys.stdout.buffer.write(RECORDS.read_bytes())
    return 0


def record_lifecycle(pid, fd, *, stopping=False):
    """Consume only the expected readiness and shutdown messages, never credentials."""
    expected = (
        [rb"Application shutdown complete\."]
        if stopping
        else [
            rb"HTTPS certificate SHA-256: [a-f0-9]{64}",
            rb"Codex RC is available at https://127\.0\.0\.1:[0-9]+/login",
        ]
    )
    raw = b""
    deadline = time.monotonic() + 3
    while expected and time.monotonic() < deadline and len(raw) < 16384:
        if b"\n" not in raw:
            if not select.select([fd], [], [], 0.2)[0]:
                continue
            buf = os.read(fd, 4096)
            check(buf, "no lifecycle record")
            raw += buf
            continue
        line, raw = raw.split(b"\n", 1)
        line = line.rstrip(b"\r")
        if not re.fullmatch(expected[0], line):
            continue
        expected.pop(0)
        stamp = str(time.time_ns() // 1000)
        with RECORDS.open("a") as stream:
            print(
                json.dumps(
                    dict(
                        MESSAGE=line.decode("ascii"),
                        PRIORITY="6",
                        _PID=str(pid),
                        _UID=str(os.geteuid()),
                        _SYSTEMD_USER_UNIT=SERVICE,
                        __CURSOR=str(pid) + "-" + stamp,
                        __REALTIME_TIMESTAMP=stamp,
                    )
                ),
                file=stream,
            )
    check(not expected, "missing live lifecycle confirmation")


def shim(args):
    isolated()
    check(Path(__file__) == SYSTEMCTL and args in ALLOWED, "unsupported unit operation")
    endpoint = CONTROL.lstat()
    check(stat.S_ISSOCK(endpoint.st_mode) and endpoint.st_uid == os.geteuid(), "missing controller")
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(50)
        client.connect(str(CONTROL))
        client.sendall(json.dumps(args).encode() + b"\n")
        with client.makefile("rb") as reader:
            result = json.loads(reader.readline(256))
    if result["value"] is not None:
        print(result["value"])
    return result["status"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def private(path, mode):
    info = path.lstat()
    kind = stat.S_ISDIR if mode == 0o700 and path != EXE else stat.S_ISREG
    check(
        kind(info.st_mode) and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == mode,
        "unexpected private installation permissions",
    )


def private_json(path):
    private(path, 0o600)
    data = json.loads(path.read_bytes())
    check(isinstance(data, dict), "invalid private receipt")
    return data


def copy_input(source, target, mode=0o600):
    check(
        source.is_relative_to(INPUTS)
        and source.resolve(strict=True) == source
        and stat.S_ISREG(source.lstat().st_mode)
        and os.statvfs(source).f_flag & os.ST_RDONLY,
        "expected read-only fixture file",
    )
    with source.open("rb") as incoming, target.open("xb") as output:
        shutil.copyfileobj(incoming, output)
    target.chmod(mode)
    private(target, mode)


def command(args, *, timeout=30, payload=b""):
    isolated()
    check(args[0] in (EXE, SYSTEMCTL, "/usr/bin/openssl"), "unexpected fixture program")
    return subprocess.run(
        args,
        cwd=ROOT,
        env=ENV,
        input=payload,
        capture_output=True,
        umask=0o077,
        timeout=timeout,
    )


def openssl(*args):
    check(command(["/usr/bin/openssl", *args]).returncode == 0, "private OpenSSL operation failed")


def install():
    isolated()
    os.umask(0o077)
    for path in (
        ROOT,
        ROOT / "config",
        BINDINGS,
        ROOT / "state",
        STATE,
        INBOX,
        UNITS,
        USER_UNITS.parent.parent,
        USER_UNITS.parent,
        USER_UNITS,
    ):
        path.mkdir(mode=0o700)
        private(path, 0o700)
    copy_input(INPUTS / "previous", EXE, 0o700)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    check(port >= 1024 and port not in (7002, 8001), "unexpected ephemeral port")
    openssl(
        "req",
        "-x509",
        "-nodes",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:prime256v1",
        "-days",
        "2",
        "-subj",
        "/CN=localhost",
        # OpenSSL's stock self-signed profile is a CA. rustls rejects a CA as
        # the HTTPS end entity, even when that exact certificate is trusted.
        "-addext",
        "basicConstraints=critical,CA:FALSE",
        "-addext",
        "keyUsage=critical,digitalSignature",
        "-addext",
        "extendedKeyUsage=serverAuth",
        "-addext",
        "subjectAltName=IP:127.0.0.1,DNS:localhost",
        "-out",
        CERT,
        "-keyout",
        KEY,
    )
    for path in (CERT, KEY):
        path.chmod(0o600)
        private(path, 0o600)
    with CONFIG.open("x") as stream:
        stream.write(
            f'config_dir="{STATE}"\nport={port}\n'
            f'tls_cert="{CERT}"\ntls_key="{KEY}"\n'
            f'origins=["https://127.0.0.1:{port}","https://localhost:{port}"]\n'
            "public_registration=false\nssh_direct_only=true\n"
        )
    private(CONFIG, 0o600)
    return port


class Web:
    """Direct, cookie-scoped loopback HTTPS. Never follows redirects or uses proxies."""

    def __init__(self, port):
        self.port = port
        self.tls = ssl.create_default_context(cafile=str(CERT))
        self.cookies = {}
        self.device = None

    def request(self, method, route, body=None, *, expected=200, headers=None, timeout=10):
        fields = {"Origin": f"https://127.0.0.1:{self.port}", **(headers or {})}
        if self.device:
            fields["X-RC-Device"] = self.device
        if self.cookies:
            fields["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            fields["Content-Type"] = "application/json"
        with closing(HTTPSConnection("127.0.0.1", self.port, context=self.tls, timeout=timeout)) as conn:
            conn.request(method, "/api/v2/" + route, body=payload, headers=fields)
            reply = conn.getresponse()
            check(reply.status == expected, f"{method} {route} HTTP {reply.status}")
            check(reply.getheader("x-rc-stub") is None, "placeholder response")
            for line in reply.headers.get_all("Set-Cookie", []):
                for name, morsel in SimpleCookie(line).items():
                    if morsel.value and morsel["max-age"] != "0":
                        self.cookies[name] = morsel.coded_value
                    else:
                        self.cookies.pop(name, None)
            data = json.loads(reply.read(1 << 20))
            check(isinstance(data, dict), "expected JSON object")
            return data

    def get(self, route, **kwargs):
        return self.request("GET", route, **kwargs)

    def post(self, route, body, **kwargs):
        return self.request("POST", route, body, **kwargs)

    def login(self, password, *, initial=False):
        version = self.get("auth/session")["loginVersion"]
        self.post("auth/login", {"username": "admin", "password": password}, headers={"X-RC-Login": version})
        view = self.get("auth/session")
        check(view["authenticated"] and view["mustChangePassword"] is initial, "unexpected login status")
        self.device = view["deviceId"]
        if initial:
            new = secrets.token_urlsafe(32)
            self.post("auth/password", {"currentPassword": password, "newPassword": new})
            password = new
            old, self.device = self.device, None
            view = self.get("auth/session")
            self.device = view["deviceId"]
            check(old != self.device and not view["mustChangePassword"], "initial credential rotation")
        check(
            view["user"]["platformRole"] == "admin" and len(self.get("admin/users")["items"]) == 1,
            "expected one isolated administrator",
        )
        return password

    def logout(self):
        check(self.post("auth/logout", {})["authenticated"] is False, "logout failed")
        self.cookies.clear()
        self.device = None


class Controller:
    """Own every process the mock can signal. Never resolve a PID supplied by a caller."""

    def __init__(self, port):
        self.port = port
        self.allowed_binaries = {digest(EXE)}
        self.child = None
        self.master = None
        self.initial = None
        self.starts = []
        self.stops = 0
        self.wakes = 0
        self.reloads = 0
        self.enables = 0
        self.rejected = []
        self.refuse_once = None
        self.on_service_show = None
        self.publication = None
        self.failure = None
        self.record = False
        self.shows = {SERVICE: 0, FRPC: 0}

    def pid(self):
        return self.child.pid if self.child is not None and self.child.poll() is None else 0

    def ready(self):
        client = Web(self.port)
        deadline = time.monotonic() + 20
        while self.pid() and time.monotonic() < deadline:
            try:
                if client.get("health/ready", timeout=1) == {"status": "ready"}:
                    return
            except (OSError, HTTPException):
                pass
            time.sleep(0.05)
        raise Failure("isolated Rust process not ready")

    def bootstrap(self):
        # The terminal is anonymous and retained only until the first stop.
        deadline = time.monotonic() + 35
        data = b""
        while self.pid() and time.monotonic() < deadline and len(data) < 65536:
            if not select.select([self.master], [], [], 0.2)[0]:
                continue
            try:
                data += os.read(self.master, 4096)
            except OSError:
                break
            if b"Codex RC is available" in data:
                values = re.findall(rb"Initial admin password \(shown once\): ([^\r\n]+)", data)
                check(len(values) == 1, "missing initial account")
                self.initial = values[0].decode()
                return
        raise Failure("private first start failed")

    def start(self):
        isolated()
        if self.pid():
            return 0
        private(EXE, 0o700)
        binary = digest(EXE)
        check(binary in self.allowed_binaries, "refusing to start an unexpected installed binary")
        if self.publication:
            self.publication.before_start(binary)
        if self.refuse_once == binary:
            self.refuse_once = None
            self.rejected.append(binary)
            return 1
        first = not self.starts
        if first:
            self.master, slave = pty.openpty()
        else:
            slave = subprocess.DEVNULL
        try:
            self.child = subprocess.Popen(
                [EXE, "-c", CONFIG],
                cwd=ROOT,
                env=ENV,
                stdin=slave,
                stdout=subprocess.PIPE if self.record and not first else slave,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                umask=0o077,
            )
        finally:
            if first:
                os.close(slave)
        if first:
            self.bootstrap()
        self.ready()
        self.assert_live(binary)
        if self.record and not first:
            record_lifecycle(self.pid(), self.child.stdout.fileno())
        self.starts.append(binary)
        return 0

    def assert_live(self, binary):
        pid = self.pid()
        check(pid, "missing installed process")
        # Only this supervisor's own, still-live child in the new PID namespace.
        proc = Path("/proc") / str(pid)
        check(
            (proc / "cwd").samefile(ROOT) and (proc / "exe").samefile(EXE) and digest(EXE) == binary,
            "installed executable or working directory mismatch",
        )

    def stop(self):
        try:
            if self.pid():
                self.stops += 1
                self.child.terminate()
                try:
                    status = self.child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait()
                    raise Failure("isolated child required forced shutdown") from None
                check(status == 0, "isolated child did not stop normally")
                if self.record and self.master is not None:
                    record_lifecycle(self.child.pid, self.master, stopping=True)
                if self.child.stdout is not None:
                    self.child.stdout.close()
        finally:
            if self.master is not None:
                os.close(self.master)
                self.master = None

    def dispatch(self, args):
        check(args in ALLOWED, "unsupported mock request")
        if args == PROBE:
            return (
                0,
                f"ActiveState=active\nMainPID={self.pid()}"
                if self.pid()
                else "ActiveState=inactive\nMainPID=0",
            )
        if args in SHOW:
            unit, field = SHOW[args]
            self.shows[unit] += 1
            if self.publication:
                self.publication.show(unit, field)
            if unit == SERVICE and self.on_service_show is not None:
                self.on_service_show()
            pid = FRPC_PID if unit == FRPC else self.pid()
            return 0, str(pid) if field == "MainPID" else ("active" if pid else "inactive")
        if args == START:
            return self.start(), None
        if args == STOP:
            running = self.pid()
            if running and self.publication:
                self.publication.before_stop()
            self.stop()
            if running and self.publication:
                self.publication.stopped()
        elif args == WAKE:
            # Never spawn a worker from a wake-up.
            self.wakes += 1
        elif args == RELOAD:
            self.reloads += 1
        elif args == ENABLE:
            self.enables += 1
        return 0, None

    def control(self, args):
        check(args in ALLOWED, "unrecognized test command")
        result = command([SYSTEMCTL, *args], timeout=55)
        self.healthy()
        check(result.returncode == 0 and not result.stderr, "mock unit command failed")
        return result.stdout.decode("ascii").strip()

    def healthy(self):
        if self.failure:
            raise self.failure

    def show(self, unit, expected):
        values = [
            self.control(("--user", "show", unit, "-p", key, "--value")) for key in ("MainPID", "ActiveState")
        ]
        check(values == [str(expected), "active" if expected else "inactive"], "unexpected unit status")

    def live(self, binary):
        self.assert_live(binary)
        self.show(SERVICE, self.pid())
        self.show(FRPC, FRPC_PID)
        self.ready()
        Web(self.port).get("targets", expected=401)

    def wake_count(self, expected):
        deadline = time.monotonic() + 5
        while self.wakes < expected and time.monotonic() < deadline:
            time.sleep(0.02)
        self.healthy()
        check(self.wakes == expected, "unexpected number of updater wake-ups")


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        controller = self.server.controller
        self.request.settimeout(5)
        try:
            args = tuple(json.loads(self.rfile.readline(512)))
            status, value = controller.dispatch(args)
        except Exception as exc:
            controller.failure = exc if isinstance(exc, Failure) else Failure("controller failed")
            status, value = 1, None
        try:
            self.wfile.write(json.dumps({"status": status, "value": value}).encode() + b"\n")
        except OSError:
            controller.failure = Failure("mock client disconnected")


@contextmanager
def supervisor(port):
    isolated()
    controller = Controller(port)
    with socketserver.UnixStreamServer(str(CONTROL), Handler) as server:
        server.controller = controller
        CONTROL.chmod(0o600)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield controller
            controller.healthy()
        finally:
            server.shutdown()
            thread.join()
            controller.stop()
            CONTROL.unlink()


if __name__ == "__main__":
    try:
        if Path(__file__) == JOURNALCTL:
            sys.exit(journal(tuple(sys.argv[1:])))
        sys.exit(shim(tuple(sys.argv[1:])))
    except Exception:
        sys.exit(2)
