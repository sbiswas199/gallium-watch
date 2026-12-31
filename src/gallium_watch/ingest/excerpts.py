"""What the hand-written lists share: cited pages, confidence levels, and how quotes are stored."""

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, HttpUrl

from gallium_watch import db


def _check_level(value: float) -> float:
    if value not in (0.5, 0.7, 0.9):
        raise ValueError("confidence must be 0.5, 0.7 or 0.9")
    return value


Confidence = Annotated[float, AfterValidator(_check_level)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(Strict):
    publisher: str
    title: str
    url: HttpUrl
    published: date | None = None
    text_checked: bool = False


def store(
    source: Source,
    *,
    kind: str,
    key: str,
    quotes: Iterable[str],
    reviewed_on: date,
    data_dir: Path,
) -> db.SourceDocument:
    """Save the quotes taken from a page as one source. The page itself is not stored."""
    raw_dir = Path("raw", "companies" if kind == "company" else f"{kind}s")
    (data_dir / raw_dir).mkdir(parents=True, exist_ok=True)
    record = source.model_dump(mode="json") | {"quotes": sorted(quotes)}
    content = (json.dumps(record, indent=1, sort_keys=True) + "\n").encode()
    sha256 = hashlib.sha256(content).hexdigest()
    raw_path = raw_dir / f"{key}-{sha256[:12]}.json"
    (data_dir / raw_path).write_bytes(content)
    return db.SourceDocument(
        source_id=f"{kind}-{key}-{sha256[:12]}",
        source_type=f"{kind}_excerpt",
        publisher=source.publisher,
        title=source.title,
        url=str(source.url),
        published_on=source.published,
        retrieved_at=datetime.combine(reviewed_on, time(), UTC),
        sha256=sha256,
        raw_path=raw_path.as_posix(),
    )
