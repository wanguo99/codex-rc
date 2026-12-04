"""Serve two independent applications through one HTTPS listener."""

from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from .central.config import CentralConfig
from .central.web import create_central_app
from .config import Config
from .config_file import configuration_environment
from .web import create_app


def load_profiles(local_path, central_path):
    with configuration_environment(local_path, "local"):
        local = Config.from_env()
    with configuration_environment(central_path, "central"):
        central = CentralConfig.from_env()
    if local.auth_mode == "ssh":
        raise ValueError("Combined HTTPS requires a Local Web account or token.")
    for name in ("host", "port", "lan_host", "origins", "tls_cert", "tls_key", "hsts_seconds"):
        if getattr(local, name) != getattr(central, name):
            raise ValueError(f"Combined profiles must use the same HTTPS setting: {name}.")
    return local, central


def create_combined_app(local_config, central_config):
    central = create_central_app(central_config, require_bootstrap=True)
    local = create_app(local_config, combined=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(local.router.lifespan_context(local))
            await stack.enter_async_context(central.router.lifespan_context(central))
            yield

    lifecycle = FastAPI(lifespan=lifespan)

    async def dispatch(scope, receive, send):
        if scope["type"] == "lifespan":
            app = lifecycle
        elif scope["path"] == "/api/v2" or scope["path"].startswith("/api/v2/"):
            app = central
        else:
            app = local
        await app(scope, receive, send)

    return dispatch
