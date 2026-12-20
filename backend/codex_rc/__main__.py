import argparse
import asyncio
import json
import logging
import ssl
import sys
from pathlib import Path

import uvicorn

from .instance import instance_locks
from .config_file import configuration_environment
from .platform import host

tcp_listeners = host.bind_listeners


def _staged_update(executable: Path) -> bool:
    """Match the publisher's prepared transaction for the running binary only."""
    journal = executable.with_name("publish-transaction.json")
    old = executable.with_name(executable.name + ".old")
    try:
        if old.is_symlink() or not old.samefile(executable):
            return False
        if journal.is_symlink() or not journal.is_file() or journal.stat().st_size > 4096:
            return False
        transaction = json.loads(journal.read_bytes())
        return isinstance(transaction, dict) and transaction.get("phase") == "prepared"
    except (OSError, ValueError):
        return False


class ServiceServer(uvicorn.Server):
    async def shutdown(self, sockets=None):
        # Uvicorn closes WebSockets before lifespan shutdown. Let the authenticated
        # streams send their own close frames first, without holding up a switch.
        try:
            if getattr(sys, "frozen", False) and _staged_update(Path(sys.executable)):
                async with asyncio.timeout(0.35):
                    await self.config.app.state.announce_update()
        except Exception:
            logging.warning("Update notification incomplete, proceeding with shutdown")
        # An idle TLS peer can stall before ASGI starts or after the final
        # response, beyond Uvicorn's graceful deadline. Give close_notify most
        # of that window and keep Uvicorn in charge of all in-flight requests.
        timeout = self.config.timeout_graceful_shutdown
        if not timeout:
            return await super().shutdown(sockets=sockets)
        drain = asyncio.get_running_loop().call_later(timeout * 0.8, self._close_idle_tls)
        try:
            await super().shutdown(sockets=sockets)
        finally:
            drain.cancel()

    def _close_idle_tls(self):
        if self.server_state.tasks:
            return
        for listener in self.servers:
            # Python 3.11/3.12 lack the public listener drain API.
            abort = getattr(listener, "abort_clients", None)
            if abort and not listener.is_serving():
                abort()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="codex-rc")
    parser.add_argument("--mode", choices=("central",), help="Central deployment.")
    parser.add_argument("-c", "--config", type=Path, help="Read startup settings from a TOML file.")
    parser.add_argument("--data-dir", type=Path, help="Use this private Central state directory.")
    parser.add_argument("--check", action="store_true", help="Validate settings and TLS without starting.")
    args = parser.parse_args(argv)
    try:
        with configuration_environment(args.config, args.mode, data_dir=args.data_dir):
            serve(check=args.check)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


def serve(*, check=False):
    from .central.config import CentralConfig
    from .central.web import create_central_app

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    config = CentralConfig.from_env()
    if check:
        check_tls(config, "central")
        return
    with instance_locks(config.database):
        serve_https(
            config, lambda: create_central_app(config, require_bootstrap=True, operational_metrics=True)
        )


def check_tls(config, mode):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(config.tls_cert, config.tls_key)
    print(f"Codex RC {mode} configuration is valid.")


def server_options(config):
    return dict(
        ssl_certfile=str(config.tls_cert),
        ssl_keyfile=str(config.tls_key),
        access_log=False,
        proxy_headers=False,
        ws_max_size=128 * 1024,
        limit_concurrency=128,
        backlog=128,
        timeout_graceful_shutdown=5,
        log_level="info",
    )


def serve_https(config, app_factory):
    hosts = (config.host, config.lan_host) if config.lan_host else (config.host,)
    # A legacy release may own the port without holding an instance lock.
    with tcp_listeners(hosts, config.port, server_options(config)["backlog"]) as listeners:
        serve_bound(config, app_factory, listeners)


def serve_bound(config, app_factory, listeners):
    app = app_factory()
    for listener in listeners:
        logging.info("Codex RC HTTPS listening on %s:%d", *listener.getsockname())
    ServiceServer(uvicorn.Config(app, **server_options(config))).run(sockets=listeners)


if __name__ == "__main__":
    main()
