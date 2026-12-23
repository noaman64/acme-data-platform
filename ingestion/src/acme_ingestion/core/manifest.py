"""The manifest: a list of a batch's files, written last to show it is complete."""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from acme_ingestion.core.windows import Batch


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
    # Older manifests don't have these.
    label: str = ""
    rows_rejected: int = 0
    extract_seconds: float | None = None
    columns: list[str] = []

    @property
    def rows(self) -> int:
        return sum(file.rows for file in self.files)


def make_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}"


def make_batch_id(source: str, entity: str, window: Batch) -> str:
    """Always the same for the same source, entity and window.

    Loading uses it to replace a batch instead of adding it twice.
    """
    text = "|".join([source, entity, window.label])
    return hashlib.sha256(text.encode()).hexdigest()[:32]
