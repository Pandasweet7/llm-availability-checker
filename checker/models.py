from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class CheckStatus(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    api_key_env: str
    provider_type: str = "openai"  # "openai" or "anthropic"


@dataclass(frozen=True)
class ModelInfo:
    model_id: str
    provider_name: str
    owned_by: str = ""


@dataclass
class TestResult:
    model_id: str
    provider_name: str
    status: CheckStatus
    latency_ms: int = 0
    error_message: str = ""
    status_code: int = 0
