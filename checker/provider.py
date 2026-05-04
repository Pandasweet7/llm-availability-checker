from __future__ import annotations

import time
from typing import Any, Dict, Optional

import re

import httpx

from .models import CheckStatus, ModelInfo, ProviderConfig, TestResult


def _sanitize_error(msg: str, api_key: str) -> str:
    """Redact any accidental API key leakage from error messages."""
    if api_key and api_key in msg:
        msg = msg.replace(api_key, "[REDACTED]")
    # Also catch common patterns like sk-xxx or key=xxx
    msg = re.sub(r"(sk-[a-zA-Z0-9_-]{20,})", "[REDACTED]", msg)
    return msg[:500]


async def fetch_models(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
) -> list[ModelInfo]:
    """Fetch model list from provider's /models endpoint."""
    if provider.provider_type == "anthropic":
        return await _fetch_models_anthropic(client, provider, api_key)
    return await _fetch_models_openai(client, provider, api_key)


async def _fetch_models_openai(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
) -> list[ModelInfo]:
    url = f"{provider.base_url}/models"
    headers = {"Authorization": f"Bearer {api_key}"}
    resp = await client.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    models = []
    for item in data.get("data", []):
        model_id = item.get("id", "")
        if model_id:
            models.append(
                ModelInfo(
                    model_id=model_id,
                    provider_name=provider.name,
                    owned_by=item.get("owned_by", ""),
                )
            )
    return models


async def _fetch_models_anthropic(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
) -> list[ModelInfo]:
    url = f"{provider.base_url}/models"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    resp = await client.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    models = []
    for item in data.get("data", []):
        model_id = item.get("id", "")
        if model_id:
            models.append(
                ModelInfo(
                    model_id=model_id,
                    provider_name=provider.name,
                    owned_by=item.get("owned_by", "anthropic"),
                )
            )
    return models


async def test_model(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
    model_id: str,
) -> TestResult:
    """Send a minimal chat request to test if a model is available."""
    start = time.monotonic()

    try:
        if provider.provider_type == "anthropic":
            result = await _test_model_anthropic(client, provider, api_key, model_id)
        else:
            result = await _test_model_openai(client, provider, api_key, model_id)
    except httpx.TimeoutException:
        elapsed = int((time.monotonic() - start) * 1000)
        return TestResult(
            model_id=model_id,
            provider_name=provider.name,
            status=CheckStatus.ERROR,
            latency_ms=elapsed,
            error_message="Request timed out",
        )
    except httpx.HTTPStatusError as e:
        elapsed = int((time.monotonic() - start) * 1000)
        return TestResult(
            model_id=model_id,
            provider_name=provider.name,
            status=CheckStatus.UNAVAILABLE,
            latency_ms=elapsed,
            error_message=_sanitize_error(str(e), api_key),
            status_code=e.response.status_code,
        )
    except Exception as e:
        elapsed = int((time.monotonic() - start) * 1000)
        return TestResult(
            model_id=model_id,
            provider_name=provider.name,
            status=CheckStatus.ERROR,
            latency_ms=elapsed,
            error_message=_sanitize_error(str(e), api_key),
        )

    elapsed = int((time.monotonic() - start) * 1000)
    result.latency_ms = elapsed
    return result


async def _test_model_openai(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
    model_id: str,
) -> TestResult:
    url = f"{provider.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Hi"}],
        "max_tokens": 1,
    }

    resp = await client.post(url, headers=headers, json=payload, timeout=30)

    if resp.status_code == 200:
        return TestResult(
            model_id=model_id,
            provider_name=provider.name,
            status=CheckStatus.AVAILABLE,
            status_code=200,
        )

    # 404 or 400 with model-not-found → unavailable
    body = _sanitize_error(resp.text, api_key)
    return TestResult(
        model_id=model_id,
        provider_name=provider.name,
        status=CheckStatus.UNAVAILABLE,
        error_message=body,
        status_code=resp.status_code,
    )


async def _test_model_anthropic(
    client: httpx.AsyncClient,
    provider: ProviderConfig,
    api_key: str,
    model_id: str,
) -> TestResult:
    url = f"{provider.base_url}/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Hi"}],
        "max_tokens": 1,
    }

    resp = await client.post(url, headers=headers, json=payload, timeout=30)

    if resp.status_code == 200:
        return TestResult(
            model_id=model_id,
            provider_name=provider.name,
            status=CheckStatus.AVAILABLE,
            status_code=200,
        )

    body = _sanitize_error(resp.text, api_key)
    return TestResult(
        model_id=model_id,
        provider_name=provider.name,
        status=CheckStatus.UNAVAILABLE,
        error_message=body,
        status_code=resp.status_code,
    )
