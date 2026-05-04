from __future__ import annotations

import asyncio
from typing import Callable, List, Optional

import httpx

from .config import get_api_key
from .models import ModelInfo, ProviderConfig
from .provider import _sanitize_error, fetch_models

ScanCallback = Callable[[str, int | None, str | None], None]  # (provider, count, error)


async def scan_all_providers(
    providers: List[ProviderConfig],
    callback: ScanCallback | None = None,
    concurrency: int = 5,
) -> List[ModelInfo]:
    """Scan all providers to discover models. Returns flat list of ModelInfo."""
    sem = asyncio.Semaphore(concurrency)
    all_models: List[ModelInfo] = []

    async def _scan_one(
        client: httpx.AsyncClient, provider: ProviderConfig
    ) -> List[ModelInfo]:
        async with sem:
            try:
                api_key = get_api_key(provider)
            except ValueError as e:
                if callback:
                    callback(provider.name, None, str(e))
                return []

            try:
                models = await fetch_models(client, provider, api_key)
                if callback:
                    callback(provider.name, len(models), None)
                return models
            except Exception as e:
                if callback:
                    callback(provider.name, None, _sanitize_error(str(e), api_key))
                return []

    async with httpx.AsyncClient(follow_redirects=False) as client:
        tasks = [_scan_one(client, p) for p in providers]
        results = await asyncio.gather(*tasks)
        for model_list in results:
            all_models.extend(model_list)

    return all_models
