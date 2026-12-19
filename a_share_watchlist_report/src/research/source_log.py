from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceEntry:
    name: str
    source_type: str
    path: str
    as_of: str
    fields: list[str]
    row_count: int
    is_cached: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SourceLog:
    def __init__(self) -> None:
        self._sources: list[SourceEntry] = []
        self._errors: list[dict[str, str]] = []

    def add(self, entry: SourceEntry) -> None:
        self._sources.append(entry)

    def add_error(self, name: str, message: str) -> None:
        self._errors.append({"name": name, "message": message})

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": len(self._errors) == 0,
            "sources": [entry.to_dict() for entry in self._sources],
            "errors": list(self._errors),
        }
