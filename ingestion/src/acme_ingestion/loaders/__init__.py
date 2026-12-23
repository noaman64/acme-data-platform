"""Copies finished batches from S3 into the warehouse."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from acme_ingestion.core.manifest import Manifest


class Loader(Protocol):
    """What every warehouse's loader must do."""

    # Columns that a source has never sent before, by table.
    new_columns: dict[str, list[str]]

    def ensure_raw_table(self, source: str, entity: str) -> None:
        """Create the table if it does not exist yet."""

    def load_batch(self, manifest: Manifest) -> int:
        """Load a batch, replacing any earlier copy of it. Returns the number of rows."""

    def load_batches(self, manifests: Sequence[Manifest]) -> int:
        """Load many small JSON batches of one entity at once, all or nothing."""

    def newest_loaded(self, source: str, entity: str) -> datetime | None:
        """When the newest batch that we have loaded was collected."""

    def loaded_runs(self, source: str, entity: str) -> set[str]:
        """The run IDs of every batch loaded so far."""

    def keep_only(self, manifest: Manifest) -> None:
        """Remove older batches, for lists where only the newest one matters."""

    def count_missing(self, source: str, entity: str, keys: str, key: str) -> int:
        """How many IDs we hold that the source no longer lists."""

    def check_batch(self, manifest: Manifest) -> None:
        """Fail unless the table holds exactly the batch's rows."""
