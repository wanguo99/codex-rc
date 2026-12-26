"""Narrow App Server config adapter for the user's update_plan preference."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from .domain import Conflict, UncertainOperation
from .rpc import RpcError

CONFIG_READ_PARAMS = {"includeLayers": True, "excludeOrigins": True}
_KEY = "tools.update_plan.enabled"
_VERSION = re.compile(r"sha256:[0-9a-f]{64}")
# codex-rs/app-server-protocol/src/protocol/v2/config.rs, ConfigLayerSource.
_HIGHER = {"project", "sessionFlags", "legacyManagedConfigTomlFromFile", "legacyManagedConfigTomlFromMdm"}
_LOWER = {"packagedDefaults", "mdm", "system", "enterpriseManaged"}
_SOURCES = _HIGHER | _LOWER | {"user"}


@dataclass(frozen=True, slots=True)
class PlanToolState:
    """Only the user value and visible configuration layers, never a live turn's tools."""

    enabled: bool | None = None
    version: str | None = field(default=None, repr=False)
    effective: bool | None = None
    reason: Literal["unsupported", "unverified", "profile", "overridden"] | None = None

    @property
    def writable(self) -> bool:
        return self.reason is None and self.version is not None


def _user_file(rpc) -> str | None:
    version = getattr(rpc, "server_version", None)
    home = getattr(rpc, "codex_home", None)
    if (
        not isinstance(version, tuple)
        or len(version) != 3
        or not all(type(part) is int and part >= 0 for part in version)
        or version < (0, 180, 0)
        or not isinstance(home, str)
        or not home.isprintable()
    ):
        return None
    if home.startswith("/") and not home.startswith("//"):
        path = PurePosixPath(home)
    elif re.match(r"^[A-Za-z]:\\", home):
        path = PureWindowsPath(home)
    else:
        return None
    if len(path.parts) < 2 or str(path) != home or ".." in path.parts:
        return None
    return str(path / "config.toml")


def _setting(config) -> bool | None:
    # config/read.config.tools projects only web_search in 0.180.0. Inspect the
    # fixed leaf in each raw layer and discard the rest, including other tools.
    for segment in _KEY.split("."):
        if not isinstance(config, dict):
            raise ValueError
        if segment not in config:
            return None
        config = config[segment]
    if type(config) is not bool:
        raise ValueError
    return config


def _project(result, path: str) -> PlanToolState:
    layers = result.get("layers") if isinstance(result, dict) else None
    if not isinstance(layers, list):
        return PlanToolState(reason="unsupported")
    user = version = effective = None
    overridden = False
    # 0.180.0 returns enabled and disabled layers in descending precedence.
    # The active profile, if present, is a different target for native writes.
    for layer in layers:
        name = layer.get("name") if isinstance(layer, dict) else None
        kind = name.get("type") if isinstance(name, dict) else None
        if not isinstance(kind, str) or kind not in _SOURCES:
            raise ValueError
        if kind == "user" and name.get("profile") is not None:
            return PlanToolState(reason="profile")
        if layer.get("disabledReason") is not None:
            if kind == "user" or not isinstance(layer["disabledReason"], str) or not layer["disabledReason"]:
                raise ValueError
            continue
        value = _setting(layer.get("config"))
        if kind == "user":
            if version is not None or name.get("file") != path:
                raise ValueError
            version = layer.get("version")
            if not isinstance(version, str) or not _VERSION.fullmatch(version):
                raise ValueError
            user = value
        elif kind in _HIGHER:
            if version is not None:
                raise ValueError
            overridden |= value is not None
        elif version is None:
            raise ValueError
        if value is not None and effective is None:
            effective = value
    if version is None:
        raise ValueError
    return PlanToolState(
        user, version, effective if effective is not None else False, "overridden" if overridden else None
    )


async def read_plan_tool(rpc, *, before_send: Callable[[], None] | None = None) -> PlanToolState:
    path = _user_file(rpc)
    if path is None:
        return PlanToolState(reason="unsupported")
    try:
        result = await rpc.call("config/read", CONFIG_READ_PARAMS.copy(), before_send=before_send)
    except RpcError as error:
        return PlanToolState(reason="unsupported" if error.code in (-32601, -32602) else "unverified")
    if _user_file(rpc) != path:
        raise Conflict("运行环境已变化，请刷新核对。")
    try:
        return _project(result, path)
    except ValueError:
        return PlanToolState(reason="unverified")


async def write_plan_tool(
    rpc,
    enabled: bool,
    matches: Callable[[PlanToolState], bool],
    *,
    before_send: Callable[[], None],
    before_read: Callable[[], None] | None = None,
) -> PlanToolState:
    """Compare a fresh user-layer snapshot, write a single flag, then verify it."""
    if type(enabled) is not bool:
        raise Conflict("工作步骤设置无效。")
    path = _user_file(rpc)
    current = await read_plan_tool(rpc, before_send=before_read)
    if not current.writable or not matches(current):
        raise Conflict("工作步骤配置已变化或不可写，请刷新核对。")
    if current.enabled is enabled:
        return current
    sent = False

    def claim():
        nonlocal sent
        if path is None or _user_file(rpc) != path:
            raise Conflict("运行环境已变化，请刷新核对。")
        before_send()
        sent = True

    try:
        result = await rpc.call(
            "config/value/write",
            {
                "keyPath": _KEY,
                "value": enabled,
                "mergeStrategy": "replace",
                "expectedVersion": current.version,
            },
            before_send=claim,
        )
    except RpcError as error:
        if error.code in (-32601, -32602) or (
            error.code == -32600 and error.reason == "config_version_conflict"
        ):
            raise RpcError(error.code, "RPC error", reason=error.reason) from None
        raise UncertainOperation("工作步骤配置结果待核对。") from None
    except Exception:
        if not sent:
            raise
        raise UncertainOperation("工作步骤配置结果待核对。") from None

    if (
        not isinstance(result, dict)
        or result.get("status") not in ("ok", "okOverridden")
        or result.get("filePath") != path
        or not isinstance(result.get("version"), str)
        or not _VERSION.fullmatch(result["version"])
        or result["version"] == current.version
    ):
        raise UncertainOperation("工作步骤配置结果待核对。")
    try:
        after = await read_plan_tool(rpc, before_send=before_read)
    except (ConnectionError, TimeoutError):
        raise UncertainOperation("工作步骤配置结果待核对。") from None
    if after.enabled is not enabled or after.version != result.get("version") or _user_file(rpc) != path:
        raise UncertainOperation("工作步骤配置结果待核对。")
    if result["status"] == "okOverridden" and after.reason != "overridden":
        return replace(after, effective=None, reason="overridden")
    return after
