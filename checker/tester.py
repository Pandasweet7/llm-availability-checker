from __future__ import annotations

import asyncio
from typing import Callable, Dict, List

import httpx

from .config import get_api_key
from .models import CheckStatus, ModelInfo, ProviderConfig, TestResult
from .provider import test_model

TestCallback = Callable[[TestResult], None]  # called after each model test


def _build_provider_map(
    providers: List[ProviderConfig],
) -> Dict[str, ProviderConfig]:
    return {p.name: p for p in providers}


async def test_all_models(
    models: List[ModelInfo],
    providers: List[ProviderConfig],
    callback: TestCallback | None = None,
    concurrency: int = 10,
) -> List[TestResult]:
    """Test availability of all discovered models concurrently."""
    sem = asyncio.Semaphore(concurrency)
    provider_map = _build_provider_map(providers)

    # Pre-fetch API keys
    api_keys: Dict[str, str] = {}
    for p in providers:
        try:
            api_keys[p.name] = get_api_key(p)
        except ValueError:
            pass  # will be handled as error during test

    results: List[TestResult] = []

    async def _test_one(
        client: httpx.AsyncClient, model: ModelInfo
    ) -> TestResult:
        async with sem:
            provider = provider_map.get(model.provider_name)
            if not provider:
                return TestResult(
                    model_id=model.model_id,
                    provider_name=model.provider_name,
                    status=CheckStatus.ERROR,
                    error_message="Provider not found in config",
                )

            api_key = api_keys.get(provider.name, "")
            if not api_key:
                return TestResult(
                    model_id=model.model_id,
                    provider_name=model.provider_name,
                    status=CheckStatus.ERROR,
                    error_message=f"API key not set ({provider.api_key_env})",
                )

            result = await test_model(client, provider, api_key, model.model_id)
            if callback:
                maybe_coro = callback(result)
                if asyncio.iscoroutine(maybe_coro):
                    await maybe_coro
            return result

    async with httpx.AsyncClient(follow_redirects=False) as client:
        tasks = [_test_one(client, m) for m in models]
        results = list(await asyncio.gather(*tasks))

    return results
