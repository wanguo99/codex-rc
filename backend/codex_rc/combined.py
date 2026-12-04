"""Serve two independent applications through one HTTPS listener."""

from contextlib import AsyncExitStack, asynccontextmanager
from contextlib import closing
import sqlite3

from fastapi import FastAPI

from .auth import Identity
from .central.auth import CentralAuth
from .central.config import CentralConfig, private_file
from .central.web import COOKIE as CENTRAL_COOKIE, create_central_app
from .config import Config
from .config_file import configuration_environment
from .web import COOKIE as LOCAL_COOKIE, create_app


class SharedLogin:
    cookie = CENTRAL_COOKIE
    device_prefix = "central:"

    def __init__(self, auth: CentralAuth, user_id: str):
        self.auth = auth
        self.user_id = user_id

    def principal(self, token: str | None):
        user = self.auth.identity(token)
        if user and user.user_id == self.user_id and not self.auth.requires_password_change(user):
            return user
        return None

    def identity(self, token: str | None) -> Identity | None:
        user = self.principal(token)
        if user:
            return Identity(self.device_prefix + user.device_id, "owner", "central", username=user.username)
        return None

    def logout(self, token: str | None, identity: Identity):
        user = self.principal(token)
        if user and identity.device_id == self.device_prefix + user.device_id:
            self.auth.logout(user)

    def device_active(self, device: str) -> bool:
        return device.startswith(self.device_prefix) and self.auth.repo.active_device(
            self.user_id, device.removeprefix(self.device_prefix)
        )


def check_local_owner(config: CentralConfig, user_id: str | None):
    if user_id is None:
        return
    private_file(config.database)
    with closing(sqlite3.connect(config.database.as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone() is None:
            raise ValueError("The configured Local owner ID does not exist in Central.")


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


def create_combined_app(local_config, central_config, *, local_owner_id=None):
    check_local_owner(central_config, local_owner_id)
    central = create_central_app(
        central_config,
        require_bootstrap=True,
        local_owner_id=local_owner_id,
        local_cookie=LOCAL_COOKIE if local_owner_id else None,
    )
    shared_login = SharedLogin(central.state.auth, local_owner_id) if local_owner_id else None
    local = create_app(local_config, combined=True, shared_login=shared_login)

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
