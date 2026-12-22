"""Checks records as they arrive, so bad data is caught before it is loaded."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError


class TooManyRejectedError(Exception):
    """More records were rejected than the source allows."""


@dataclass
class CheckedRecords:
    # Good records are kept as they arrived, not as the model read them.
    good: list[Mapping[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)

    def require(self, max_rejected_share: float) -> None:
        total = len(self.good) + len(self.rejected)
        if total and len(self.rejected) / total > max_rejected_share:
            raise TooManyRejectedError(f"{len(self.rejected)} of {total} records were rejected")


def check_records(records: Iterable[Any], model: type[BaseModel]) -> CheckedRecords:
    checked = CheckedRecords()
    for record in records:
        try:
            model.model_validate(record)
        except ValidationError as error:
            reasons = [
                f"{'.'.join(str(part) for part in e['loc']) or 'record'}: {e['msg']}"
                for e in error.errors()
            ]
            checked.rejected.append({"record": record, "reasons": reasons})
        else:
            checked.good.append(record)
    return checked
