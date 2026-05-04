from __future__ import annotations

import os
from pathlib import Path
from typing import List

import yaml
from dotenv import load_dotenv

from .models import ProviderConfig

# Auto-load .env from project root
_PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

DEFAULT_CONFIG_PATH = _PROJECT_ROOT / "config.yaml"


def load_config(path: Path | str | None = None) -> List[ProviderConfig]:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    providers: List[ProviderConfig] = []
    for entry in data.get("providers", []):
        name = entry.get("name", "").strip()
        base_url = entry.get("base_url", "").strip().rstrip("/")
        api_key_env = entry.get("api_key_env", "").strip()
        provider_type = entry.get("type", "openai").strip().lower()

        if not name or not base_url or not api_key_env:
            continue

        providers.append(
            ProviderConfig(
                name=name,
                base_url=base_url,
                api_key_env=api_key_env,
                provider_type=provider_type,
            )
        )

    return providers


def get_api_key(provider: ProviderConfig) -> str:
    key = os.environ.get(provider.api_key_env, "")
    if not key:
        raise ValueError(
            f"Environment variable {provider.api_key_env} is not set "
            f"(needed for {provider.name})"
        )
    return key
