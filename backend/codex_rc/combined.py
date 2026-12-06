"""Serve two independent applications through one HTTPS listener."""

from contextlib import AsyncExitStack, asynccontextmanager
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import os
import pwd
import sqlite3
import tomllib
from uuid import UUID

from fastapi import FastAPI

from .auth import Identity
from functools import partial

from .central.interaction_claims import SharedInteractionClaims
from .central.auth import CentralAuth
from .central.config import CentralConfig, private_file
from .central.web import COOKIE as CENTRAL_COOKIE, create_central_app
from .config import Config
from .config_file import configuration_environment
from .web import COOKIE as LOCAL_COOKIE, create_app


@dataclass(frozen=True)
class CombinedProfile:
    local: Path
    central: Path
    owner: UUID | None

    @classmethod
    def read(cls, path: Path):
        # This file selects the Web identity allowed to access the Linux account.
        private_file(path)
        with path.open("rb") as stream:
            data = tomllib.load(stream)
        if not {"local", "central"} <= data.keys() <= {"local", "central", "local_owner_user_id"}:
            raise ValueError(
                "Combined profile requires local and central TOML paths and an optional Local owner ID."
            )
        for name in ("local", "central"):
            if not isinstance(data[name], str) or not data[name].strip():
                raise ValueError("Invalid combined profile path.")
        owner = data.get("local_owner_user_id")
        if owner is not None and not isinstance(owner, str):
            raise ValueError("Invalid Local owner ID.")
        return cls(
            path.parent / data["local"],
            path.parent / data["central"],
            UUID(owner) if owner is not None else None,
        )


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


def check_local_reservation(local, central, user_id):
    from .central.ownership import active_inventory
    from .central.repository import CentralRepository

    if not central.database.exists():
        return
    with CentralRepository.inspect(central.database) as db:
        inventory = active_inventory(db)
    if inventory is None:
        return
    owner = inventory.local
    if (
        owner is None
        or owner.user != user_id
        or owner.linux_user != pwd.getpwuid(os.geteuid()).pw_name
        or Path(owner.local_socket).resolve() != local.socket.resolve()
    ):
        raise ValueError(
            "Strict combined deployment requires the matching Local socket, Linux user and Web owner reservation."
        )
    return owner


def load_profiles(local_path, central_path):
    with configuration_environment(local_path, "local", combined=True):
        local = Config.from_env()
    with configuration_environment(central_path, "central", combined=True):
        central = CentralConfig.from_env()
    if local.auth_mode == "ssh":
        raise ValueError("Combined HTTPS requires a Local Web account or token.")
    for name in ("host", "port", "lan_host", "origins", "tls_cert", "tls_key", "hsts_seconds"):
        if getattr(local, name) != getattr(central, name):
            raise ValueError(f"Combined profiles must use the same HTTPS setting: {name}.")
    return local, central


def create_combined_app(local_config, central_config, *, local_owner_id=None, operational_metrics=False):
    if central_config.self_ssh:
        raise ValueError("Self SSH requires standalone Central mode.")
    if central_config.local_target:
        raise ValueError("A Central Local target requires a Central-only service.")
    check_local_owner(central_config, local_owner_id)
    reservation = check_local_reservation(local_config, central_config, local_owner_id)
    central = create_central_app(
        central_config,
        require_bootstrap=True,
        local_owner_id=local_owner_id,
        local_cookie=LOCAL_COOKIE if local_owner_id else None,
        operational_metrics=operational_metrics,
    )
    shared_login = SharedLogin(central.state.auth, local_owner_id) if local_owner_id else None
    local = create_app(
        local_config, combined=True, shared_login=shared_login, operational_metrics=operational_metrics
    )
    if reservation:
        claims = SharedInteractionClaims(central.state.repository, central_config.session_key, reservation)
        local.state.manager.claim_interaction = partial(claims.claim, None)
        central.state.connections.interaction_claims = claims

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
