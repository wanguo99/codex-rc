"""Resolve the sole supported deployment without implicit legacy state access."""

from __future__ import annotations

import os
from typing import Literal

DeploymentMode = Literal["central"]


def resolve_mode(explicit: str | None, configured: str | None = None) -> DeploymentMode:
    if configured is None:
        configured = os.environ.get("CODEX_RC_MODE")
    if explicit not in {None, "central"} or configured not in {None, "central"}:
        raise ValueError("Only Central deployment is supported.")
    return "central"
