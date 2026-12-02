import argparse
import logging
import uvicorn

from .config import Config
from .mode import resolve_mode
from .web import create_app
from .ssh_transport import private_web_listener, SameUserHTTPProtocol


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
        uvicorn.run(
            create_central_app(config, require_bootstrap=True), host=config.host, port=config.port, **options
        )
    elif config.auth_mode == "ssh":
        if config.ssh_web_socket is None:
            raise ValueError("SSH-only mode requires a private Unix Web socket.")
        with private_web_listener(config.ssh_web_socket) as listener:
            app = create_app(config, ssh_listener=listener)
            uvicorn.Server(uvicorn.Config(app, http=SameUserHTTPProtocol, **options)).run(
                sockets=[listener.sock]
            )
    else:
        uvicorn.run(create_app(config), host=config.host, port=config.port, **options)


if __name__ == "__main__":
    main()
