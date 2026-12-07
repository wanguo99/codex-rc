import argparse
import logging
import socket
import ssl
from pathlib import Path
from contextlib import ExitStack, contextmanager

import uvicorn

from .instance import instance_locks
from .config_file import configuration_environment


@contextmanager
def tcp_listeners(hosts: tuple[str, ...], port: int, backlog: int):
    """Bind every requested address before starting a single app lifespan."""
    with ExitStack() as stack:
        listeners = []
        for host in hosts:
            listener = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((host, port))
                listener.listen(backlog)
            except OSError as exc:
                raise OSError(f"Cannot listen on {host}:{port}: {exc.strerror}") from exc
            listener.setblocking(False)
            listeners.append(listener)
        yield listeners


def main(argv=None):
    parser = argparse.ArgumentParser(prog="codex-rc")
    parser.add_argument("--mode", choices=("central",), help="Central deployment.")
    parser.add_argument("-c", "--config", type=Path, help="Read startup settings from a TOML file.")
    parser.add_argument("--check", action="store_true", help="Validate settings and TLS without starting.")
    args = parser.parse_args(argv)
    try:
        with configuration_environment(args.config, args.mode):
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
    databases = [config.database]
    if config.local_target and config.local_target.legacy_db:
        databases.append(config.local_target.legacy_db)
    with instance_locks(*databases):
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
    options = server_options(config)
    hosts = (config.host, config.lan_host) if config.lan_host else (config.host,)
    # A legacy release may own the port without holding an instance lock.
    with tcp_listeners(hosts, config.port, options["backlog"]) as listeners:
        app = app_factory()
        for listener in listeners:
            logging.info("Codex RC HTTPS listening on %s:%d", *listener.getsockname())
        uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=listeners)


if __name__ == "__main__":
    main()
