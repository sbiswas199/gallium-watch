"""Download files from ScienceBase, the USGS data repository."""

import hashlib
import time
from dataclasses import dataclass
from typing import Any

import httpx

ITEM_URL = "https://www.sciencebase.gov/catalog/item/{item_id}"


_RETRY_WAITS = (2.0, 5.0, 15.0)
"""Seconds between tries when the server or the connection fails."""


@dataclass(frozen=True)
class RemoteFile:
    name: str
    url: str
    md5: str | None


def list_files(client: httpx.Client, item_id: str) -> list[RemoteFile]:
    response = _get(client, ITEM_URL.format(item_id=item_id), {"format": "json"})
    return [_remote_file(entry) for entry in response.json().get("files", [])]


def _remote_file(entry: dict[str, Any]) -> RemoteFile:
    checksum = entry.get("checksum") or {}
    md5 = checksum.get("value") if checksum.get("type") == "MD5" else None
    return RemoteFile(name=entry["name"], url=entry["url"], md5=md5)


def download(client: httpx.Client, file: RemoteFile) -> bytes:
    """Fetch a file and check it against the MD5 that ScienceBase publishes."""
    response = _get(client, file.url)
    content = response.content
    if file.md5 and hashlib.md5(content, usedforsecurity=False).hexdigest() != file.md5:
        raise ValueError(f"{file.name}: download does not match the published checksum")
    return content


def _get(client: httpx.Client, url: str, params: dict[str, str] | None = None) -> httpx.Response:
    for wait in _RETRY_WAITS:
        try:
            response = client.get(url, params=params)
        except httpx.TransportError:
            pass
        else:
            if response.status_code < 500:
                return response.raise_for_status()
        time.sleep(wait)
    return client.get(url, params=params).raise_for_status()
