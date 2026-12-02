import logging
import uvicorn

from .config import Config
from .web import create_app
from .ssh_transport import private_web_listener, SameUserHTTPProtocol


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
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
    if config.auth_mode == "ssh":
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
