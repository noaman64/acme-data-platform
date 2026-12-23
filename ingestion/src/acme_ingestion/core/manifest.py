"""The manifest: a list of a batch's files, written last to show it is complete."""

import hashlib
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from acme_ingestion.core.windows import LogSlice, Window


class FileEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    rows: int
    bytes: int
    sha256: str


class Manifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: int = 1
    source: str
    entity: str
    window_start: datetime
    window_end: datetime
    batch_id: str
    run_id: str
    extracted_at: datetime
    code_version: str
    files: list[FileEntry]

    @property
    def rows(self) -> int:
        return sum(file.rows for file in self.files)


def make_batch_id(source: str, entity: str, window: Window | LogSlice) -> str:
    """Always the same for the same source, entity and window.

    Loading uses it to replace a batch instead of adding it twice.
    """
    text = "|".join([source, entity, window.label])
    return hashlib.sha256(text.encode()).hexdigest()[:32]
