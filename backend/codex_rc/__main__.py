import argparse
import logging
import socket
import ssl
from pathlib import Path
from contextlib import ExitStack, contextmanager

import uvicorn

from .config import Config
from .config_file import configuration_environment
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
    parser.add_argument("-c", "--config", type=Path, help="Read startup settings from a TOML file.")
    parser.add_argument("--check", action="store_true", help="Validate settings and TLS without starting.")
    args = parser.parse_args(argv)
    try:
        with configuration_environment(args.config, args.mode) as mode:
            serve(mode, check=args.check)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


def serve(mode, *, check=False):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if mode == "central":
        from .central.config import CentralConfig
        from .central.web import create_central_app

        config = CentralConfig.from_env()
    else:
        config = Config.from_env()
    if check:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(config.tls_cert, config.tls_key)
        print(f"Codex RC {mode} configuration is valid.")
        return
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
