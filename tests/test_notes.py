"""These run on the real notes, because the notes themselves are what needs checking."""

from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from pydantic import ValidationError

from gallium_watch.ingest import notes

PATH = Path(__file__).parent.parent / "config" / "notes" / "gallium.yaml"


def test_a_repeat_ingest_replaces_the_notes(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    for _ in range(2):
        result = notes.ingest(con, note_list=notes.load(PATH), data_dir=tmp_path)
    stored = con.execute(
        "SELECT count(*), count(DISTINCT source_id) FROM background_note "
        "JOIN source_document USING (source_id) WHERE url LIKE 'https://%'"
    ).fetchone()
    assert stored == (result.notes, result.sources)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"source": "nowhere"}, "cited but not listed"),
        ({"quote": ""}, "at least 1 character"),
        ({"when": "last year"}, "match pattern"),
        ({"id": "ban_2024"}, "repeated note ids"),
    ],
)
def test_bad_notes_are_rejected(change: dict[str, Any], message: str) -> None:
    raw = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    raw["notes"][0] |= change
    with pytest.raises(ValidationError, match=message):
        notes.NoteList.model_validate(raw)
