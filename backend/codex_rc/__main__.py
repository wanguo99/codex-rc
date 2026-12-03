import argparse
import logging
import socket
from contextlib import ExitStack, contextmanager

import uvicorn

from .config import Config
from .mode import resolve_mode
from .web import create_app
from .ssh_transport import private_web_listener, SameUserHTTPProtocol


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
    parser.add_argument(
        "--mode", choices=("local", "central"), help="Select local or central deployment explicitly."
    )
    args = parser.parse_args(argv)
    try:
        mode = resolve_mode(args.mode)
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if mode == "central":
        from .central.config import CentralConfig
        from .central.web import create_central_app

        config = CentralConfig.from_env()
    else:
        config = Config.from_env()
    options = dict(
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
    if mode == "central":
        app = create_central_app(config, require_bootstrap=True)
        if config.lan_host:
            with tcp_listeners((config.host, config.lan_host), config.port, options["backlog"]) as listeners:
                for listener in listeners:
                    logging.info("Codex RC Central HTTPS listening on %s:%d", *listener.getsockname())
                uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=listeners)
        else:
            uvicorn.run(app, host=config.host, port=config.port, **options)
    elif config.auth_mode == "ssh":
        if config.ssh_web_socket is None:
            raise ValueError("SSH-only mode requires a private Unix Web socket.")
        with private_web_listener(config.ssh_web_socket) as listener:
            app = create_app(config, ssh_listener=listener)
            uvicorn.Server(uvicorn.Config(app, http=SameUserHTTPProtocol, **options)).run(
                sockets=[listener.sock]
            )
    elif config.lan_host:
        # Keep FRP's loopback endpoint and expose only the explicitly chosen
        # LAN address, with the same authentication, TLS and application state.
        with tcp_listeners((config.host, config.lan_host), config.port, options["backlog"]) as listeners:
            for listener in listeners:
                logging.info("Codex RC HTTPS listening on %s:%d", *listener.getsockname())
            uvicorn.Server(uvicorn.Config(create_app(config), **options)).run(sockets=listeners)
    else:
        uvicorn.run(create_app(config), host=config.host, port=config.port, **options)


if __name__ == "__main__":
    main()
