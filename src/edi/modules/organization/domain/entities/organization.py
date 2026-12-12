
import uuid

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class Organization:
    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        self._validate_name()
        self._validate_slug()

    def _validate_name(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Organization name cannot be empty.")

    def _validate_slug(self) -> None:
        if not self.slug or not self.slug.strip():
            raise ValueError("Organization slug cannot be empty.")

        if " " in self.slug:
            raise ValueError("Organization slug cannot contain spaces.")

    def rename(self, new_name: str) -> None:
        if not new_name or not new_name.strip():
            raise ValueError("Organization name cannot be empty.")

        self.name = new_name.strip()
        self.updated_at = datetime.now(timezone.utc)


