"""Load the hand-picked background facts, such as export controls, from config/notes/."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Self

import duckdb
import yaml
from pydantic import Field, model_validator

from gallium_watch import db
from gallium_watch.ingest import excerpts
from gallium_watch.ingest.excerpts import Confidence, Source, Strict

Topic = Literal["export_control", "market", "use", "modeled_impact"]


class Note(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    topic: Topic
    when: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}(-\d{2})?$")
    summary: str
    source: str
    quote: str = Field(min_length=1)
    confidence: Confidence


class NoteList(Strict):
    mineral: str
    reviewed_on: date
    sources: dict[str, Source]
    notes: list[Note] = Field(min_length=1)

    @model_validator(mode="after")
    def _references_exist(self) -> Self:
        ids = [note.id for note in self.notes]
        if repeated := {i for i in ids if ids.count(i) > 1}:
            raise ValueError(f"repeated note ids: {sorted(repeated)}")
        if unmatched := {note.source for note in self.notes} ^ self.sources.keys():
            raise ValueError(
                f"sources cited but not listed, or listed but not cited: {sorted(unmatched)}"
            )
        return self


@dataclass(frozen=True)
class IngestResult:
    notes: int
    sources: int


def load(path: Path) -> NoteList:
    return NoteList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def ingest(con: duckdb.DuckDBPyConnection, *, note_list: NoteList, data_dir: Path) -> IngestResult:
    """Replace the mineral's notes with the list."""
    documents = {
        key: excerpts.store(
            source,
            kind="note",
            key=key,
            quotes={note.quote for note in note_list.notes if note.source == key},
            reviewed_on=note_list.reviewed_on,
            data_dir=data_dir,
        )
        for key, source in note_list.sources.items()
    }
    with db.transaction(con):
        for document in documents.values():
            db.record_source(con, document)
        con.execute("DELETE FROM background_note WHERE mineral_id = ?", [note_list.mineral])
        con.executemany(
            "INSERT INTO background_note VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    *(note.id, note_list.mineral, note.topic, note.when, note.summary),
                    *(documents[note.source].source_id, note.quote),
                    *(note_list.sources[note.source].text_checked, note.confidence),
                )
                for note in note_list.notes
            ],
        )
    return IngestResult(len(note_list.notes), len(documents))
