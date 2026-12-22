"""Copies finished batches from S3 into the warehouse."""

from typing import Protocol

from acme_ingestion.core.manifest import Manifest


class Loader(Protocol):
    """What every warehouse's loader must do. Snowflake will be a second version."""

    def ensure_raw_table(self, source: str, entity: str) -> None:
        """Create the table if it does not exist yet."""

    def load_batch(self, manifest: Manifest) -> int:
        """Load a batch, replacing any earlier copy of it. Returns the number of rows."""

    def check_batch(self, manifest: Manifest) -> None:
        """Fail unless the table holds exactly the batch's rows."""

    def record_run(self, manifest: Manifest, status: str, rows: int) -> None:
        """Note the result of a load in ops.ingestion_runs."""
