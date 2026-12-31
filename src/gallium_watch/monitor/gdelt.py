"""Search GDELT, a free index of world news. It gives headlines and links, not article text."""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
MAX_RECORDS = 250  # The most the API allows.
_WAITS = (10, 30, 60, 120, 180)
"""Seconds to wait after each refusal. GDELT allows one request every 5 seconds per address, and
GitHub's machines share addresses with other users."""


@dataclass(frozen=True)
class Article:
    url: str
    title: str
    domain: str
    seen_at: datetime


def fetch(
    client: httpx.Client,
    query: str,
    *,
    since: datetime,
    until: datetime,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Article]:
    """Every article that matches, oldest first. GDELT searches the last 3 months."""
    articles: dict[str, Article] = {}
    while True:
        page = _page(client, query, since, until, sleep)
        new = [article for article in page if article.url not in articles]
        articles |= {article.url: article for article in new}
        if len(page) < MAX_RECORDS or not new:
            return list(articles.values())
        since = page[-1].seen_at
        sleep(_WAITS[0])


def _page(
    client: httpx.Client,
    query: str,
    since: datetime,
    until: datetime,
    sleep: Callable[[float], None],
) -> list[Article]:
    params: dict[str, str | int] = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "sort": "dateasc",
        "maxrecords": MAX_RECORDS,
        "startdatetime": f"{since:%Y%m%d%H%M%S}",
        "enddatetime": f"{until:%Y%m%d%H%M%S}",
    }
    for wait in (*_WAITS, None):
        try:
            response = client.get(API_URL, params=params)
        except httpx.TransportError as error:
            reason = f"GDELT did not answer: {error}"
        else:
            if response.status_code == 200:
                return _parse(response)
            reason = f"GDELT returned HTTP {response.status_code}: {response.text[:200].strip()}"
            if response.status_code != 429 and response.status_code < 500:
                break
        if wait is not None:
            sleep(wait)
    raise RuntimeError(reason)


def _parse(response: httpx.Response) -> list[Article]:
    try:
        body: dict[str, Any] = response.json()
    except ValueError:  # GDELT reports a bad query as plain text with status 200.
        raise RuntimeError(f"GDELT rejected the search: {response.text[:200].strip()}") from None
    return [
        Article(
            url=record["url"],
            title=tidy(record["title"]),
            domain=record["domain"],
            seen_at=datetime.strptime(record["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
        )
        for record in body.get("articles", [])
    ]


def tidy(title: str) -> str:
    """Undo the spaces that GDELT puts around punctuation: '13 . 3 Meters , Montana'."""
    text = " ".join(title.split())
    text = re.sub(r"(?<=\d) ([.,]) (?=\d)", r"\1", text)
    text = re.sub(r" ([.,:;?!%)])", r"\1", text)
    return re.sub(r"([($]) ", r"\1", text)
