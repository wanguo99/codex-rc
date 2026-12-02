import logging
import uvicorn

from .config import Config
from .web import create_app


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    config = Config.from_env()
    uvicorn.run(
        create_app(config),
        host=config.host,
        port=config.port,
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


if __name__ == "__main__":
    main()
