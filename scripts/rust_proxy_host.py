"""Private Docker fixture. Recognizes fixed command shapes but never executes commands."""

import asyncio
import base64
import json
from contextlib import AsyncExitStack
from pathlib import Path

import asyncssh
from websockets.asyncio.server import unix_serve
from rust_fixture import Fixture, proxy_channel

ROOT = Path("/work")


class Endpoint:
    def __init__(self, platform):
        self.platform = platform
        self.key = asyncssh.generate_private_key("ssh-ed25519")
        self.password = (ROOT / "secret").read_text()
        self.users = {}
        self.running = set()

    def record(self, login, action):
        with (ROOT / "actions").open("a") as out:
            print(self.platform, login, action, file=out)

    async def serve(self, stack):
        endpoint = self
        for name in ("alpha", "bravo", "charlie"):
            parent = ROOT / (self.platform + "-" + name)
            parent.mkdir()
            fixture = Fixture(parent)
            host_path = "/Users/" + name
            fixture.home = ("/C:" if self.platform == "windows" else "") + host_path
            (fixture.file_root / fixture.home.lstrip("/") / "work").mkdir(parents=True)
            fixture.cwd = ("C:" + host_path).replace("/", "\\") if self.platform == "windows" else host_path
            self.users[name] = fixture
            await stack.enter_async_context(unix_serve(fixture.handle, path=str(fixture.path)))

        class Host(asyncssh.SSHServer):
            def begin_auth(self, username):
                return True

            def password_auth_supported(self):
                return True

            def validate_password(self, username, password):
                endpoint.record(username, "auth")
                return username in endpoint.users and password == endpoint.password

        class Files(asyncssh.SFTPServer):
            def __init__(self, channel):
                self.user = endpoint.users[channel.get_extra_info("username")]
                super().__init__(channel, chroot=self.user.file_root)

            def realpath(self, path):
                if path == b".":
                    return self.user.home.encode()
                return super().realpath(path)

        server = await asyncssh.create_server(
            Host,
            "0.0.0.0",
            22 if self.platform == "macos" else 0,
            server_host_keys=[self.key],
            config=None,
            encoding=None,
            process_factory=self.channel,
            sftp_factory=Files,
        )
        await stack.enter_async_context(server)
        return dict(port=server.get_port(), pin=self.key.export_public_key().decode().strip())

    def identify(self, cmd):
        if self.platform == "windows":
            if cmd == "cmd.exe /d /c codex app-server proxy":
                return "proxy"
            if cmd == "cmd.exe /d /c codex app-server daemon start":
                return "start"
            prefix = "cmd.exe /d /c powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand "
            if cmd.startswith(prefix):
                probe = base64.b64decode(cmd.removeprefix(prefix), validate=True).decode("utf-16-le")
                if probe == (ROOT / "windows.ps1").read_text():
                    return "probe"
        elif cmd.startswith("sh -c "):
            if cmd.endswith("exec codex app-server proxy'") and "/opt/homebrew/bin" in cmd:
                return "proxy"
            if "stat -f %Lp" in cmd and "app-server-control.sock" in cmd:
                if cmd.endswith("exec codex app-server daemon start'"):
                    return "start"
                if "missing" in cmd:
                    return "probe"
        return "unexpected"

    async def channel(self, process):
        login = process.get_extra_info("username")
        action = self.identify(process.command or "") if process.term_type is None else "unexpected"
        self.record(login, action)
        if action == "probe" and login not in self.running:
            if login == "charlie":
                process.stdout.write(b"uncertain\n")
            else:
                process.stdout.write(b"missing\r\n" if self.platform == "windows" else b"missing\n")
            process.exit(0)
            return
        if action == "start" and login not in self.running and login != "charlie":
            self.running.add(login)
            process.exit(0)
            return
        if action != "proxy" or login not in self.running:
            process.exit(1)
            return
        await proxy_channel(process, self.users[login].path)


async def main():
    async with AsyncExitStack() as stack:
        ports = {}
        for name in ("windows", "macos"):
            ports[name] = await Endpoint(name).serve(stack)
        (ROOT / "ports.json").write_text(json.dumps(ports))
        while not (ROOT / "done").exists():
            await asyncio.sleep(0.1)


if __name__ == "__main__":
    asyncio.run(main())
