"""Shared provider interfaces, HTTP helpers, and normalization utilities."""

from __future__ import annotations

import asyncio
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.models import RawPlace, SourceStatus

_QID_RE = re.compile(r"(Q\d+)\b")


@dataclass
class ProviderResult:
    """Container returned by each provider fetch call."""

    places: list[RawPlace] = field(default_factory=list)
    status: SourceStatus | None = None


def extract_qid(value: str | None) -> str | None:
    """Extract a canonical Wikidata QID (e.g. 'Q190362') from a URI or raw string."""
    if not value:
        return None
    match = _QID_RE.search(value)
    return match.group(1) if match else None


def safe_float(value: Any) -> float | None:
    """Parse a float value safely, returning None on invalid input."""
    if value is None or value == "":
        return None
    try:
        cleaned = str(value).strip().split()[0].replace("m", "")
        return float(cleaned)
    except (ValueError, IndexError):
        return None


async def get_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    timeout: float = 12.0,
    retries: int = 1,
) -> dict[str, Any]:
    """Perform an HTTP request returning JSON with polite 429/503 retry handling."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            if method.upper() == "POST":
                resp = await client.post(
                    url, params=params, data=data, headers=headers, timeout=timeout
                )
            else:
                resp = await client.get(
                    url, params=params, headers=headers, timeout=timeout
                )
            if resp.status_code in (429, 503) and attempt < retries:
                retry_after = safe_float(resp.headers.get("Retry-After")) or 1.5
                await asyncio.sleep(min(retry_after, 3.0))
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(0.5)
    assert last_exc is not None
    raise last_exc


class BaseProvider(ABC):
    """Abstract base class for pluggable attraction discovery providers."""

    name: str
    label: str

    @abstractmethod
    async def fetch(
        self,
        client: httpx.AsyncClient,
        lat: float,
        lon: float,
        radius_km: float,
        **options: Any,
    ) -> ProviderResult:
        """Fetch raw candidate places around (lat, lon) within radius_km."""
