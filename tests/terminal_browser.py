"""Browser to temporary Codex RC to a pinned loopback SSH echo server. Never run input."""

import asyncio
from contextlib import AsyncExitStack
import os
from pathlib import Path
import re
import socket
import subprocess
from uuid import uuid4
import test_transport as fixture


class TerminalBrowser(fixture.TransportTests):
    history_text = "SSH fixture history"

    async def run_proxy(self, process):
        if process.command and "command -v tmux" in process.command:
            process.stdout.write(b"unsupported\n")
            process.exit(0)
            return
        if process.term_type == "xterm-256color":
            marker = re.search(r"rc[0-9a-f]{32}", process.command)
            self.assertIsNotNone(marker)
            process.stdout.write(marker[0].encode() + b":missing:L2ZpeHR1cmU=\r\n")
            process.stdout.write(b"usage: " + b"arg-" * 25 + b"\r\nerror: missing option\r\n")
        await super().run_proxy(process)


async def verify(engine, serve, cert, key, web=Path("frontend")):
    lab = TerminalBrowser()
    async with AsyncExitStack() as stack:
        await lab.asyncSetUp()
        stack.push_async_callback(lab.asyncTearDown)
        lab.addAsyncCleanup = stack.push_async_callback
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            client, connections, owner, _, target = await lab.ssh_environment(
                terminal=True, browser_origin=f"https://127.0.0.1:{port}", web=web
            )
            fixture.initialize_vault_key(connections.registry, Path(lab.tmp.name))
            response = await client.post(
                f"/api/v2/targets/{target}/connect",
                json=dict(
                    method="password", operationId=str(uuid4()), password=fixture.PASSWORD, remember=True
                ),
            )
            lab.assertEqual(response.status_code, 202)
            await lab.until(lambda: connections.active[target].online)
            lab.tasks.append(connections.active[target].task)
            async with serve(client._transport.app, sock, cert, key):
                await asyncio.to_thread(
                    subprocess.run,
                    ["node", web / "tests/terminal-https.mjs", str(port)],
                    env=os.environ | {"PLAYWRIGHT_BROWSER": engine},
                    check=True,
                    timeout=60,
                )
            lab.assertEqual(len(lab.authentications), 2)
            lab.assertIn("thread/items/list", lab.requests)
            lab.assertNotIn("turn/start", lab.requests)
