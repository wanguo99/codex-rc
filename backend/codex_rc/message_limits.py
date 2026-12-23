"""Deployment-specific composer limits, bounded by the wire and memory budgets."""

import os

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


FAILURE_MESSAGE_LIMIT = 4096


class MessageLimits(BaseModel):
    model_config = ConfigDict(frozen=True, alias_generator=to_camel, populate_by_name=True)
    message_chars: int = Field(default=64000, ge=1, le=64000)
    image_count: int = Field(default=10, ge=1, le=10)
    image_source_bytes: int = Field(default=20_000_000, ge=1, le=20_000_000)
    file_count: int = Field(default=10, ge=1, le=10)
    text_file_bytes: int = Field(default=1024**2, ge=1, le=1024**2)
    project_file_bytes: int = Field(default=1024**3, ge=1, le=1024**3)

    @classmethod
    def from_env(cls):
        return cls(**{key: os.environ[var] for key, var in ENV_KEYS.items() if var in os.environ})


ENV_KEYS = {key: "CODEX_RC_MAX_" + key.upper() for key in MessageLimits.model_fields}
MAXIMUM = MessageLimits()
