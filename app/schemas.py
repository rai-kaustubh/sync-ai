from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr, model_validator

BUSINESS_FIELDS = ("operation", "supplier", "visibility", "excerpt")


def _check_text(value: str, name: str) -> str:
    if "\x00" in value:  # Postgres text cannot hold NUL
        raise ValueError(f"{name} contains NUL")
    return value


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    event_id: StrictStr
    document_id: StrictStr
    revision: StrictInt
    operation: Literal["upsert", "withdraw"]
    supplier: StrictStr | None = None
    visibility: Literal["operations", "finance"] | None = None
    excerpt: StrictStr | None = None

    @model_validator(mode="after")
    def _rules(self):
        for name in ("event_id", "document_id"):
            v = _check_text(getattr(self, name), name)
            if not v.strip():
                raise ValueError(f"{name} must be non-empty")
        if self.revision < 1 or self.revision > 2**62:
            raise ValueError("revision must be a positive integer")
        present = {f for f in ("supplier", "visibility", "excerpt") if f in self.model_fields_set}
        if self.operation == "withdraw":
            if present:
                raise ValueError("withdraw must not carry supplier, visibility or excerpt")
        else:
            missing = {"supplier", "visibility", "excerpt"} - present
            if missing:
                raise ValueError(f"upsert requires {sorted(missing)}")
            if self.supplier is None or self.visibility is None or self.excerpt is None:
                raise ValueError("supplier, visibility and excerpt must not be null")
            if not _check_text(self.supplier, "supplier").strip():
                raise ValueError("supplier must be non-empty")
            if not _check_text(self.excerpt, "excerpt").strip():
                raise ValueError("excerpt must be non-empty")
        return self


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    supplier: StrictStr
    question: StrictStr
