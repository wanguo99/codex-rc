"""Resolve the immutable deployment profile before initializing services."""

from __future__ import annotations

import os
from typing import Literal

DeploymentMode = Literal["local", "central"]


def resolve_mode(explicit: str | None, configured: str | None = None) -> DeploymentMode:
    if configured is None:
        configured = os.environ.get("CODEX_RC_MODE")
    if explicit not in {None, "local", "central"} or configured not in {None, "local", "central"}:
        raise ValueError("Deployment mode must be local or central.")
    if explicit is not None and configured is not None and explicit != configured:
        raise ValueError("Conflicting deployment mode configuration.")
    if explicit is None and configured == "central":
        raise ValueError("Central deployment requires explicit --mode central.")
    return "central" if explicit == "central" else "local"
