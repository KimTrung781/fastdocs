from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Status = Literal["started", "first_payment_done", "second_payment_done", "service_done", "ended"]
DocStatus = Literal["queued", "processing", "done", "failed"]


def _as_utc(v: datetime) -> datetime:
    # SQLite returns naive datetimes; mark them UTC so the browser converts correctly.
    return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v


UTCDateTime = Annotated[datetime, AfterValidator(_as_utc)]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slot: int
    title: str
    doc_type: str
    file_name: str
    status: DocStatus
    error: str
    engine: str
    page_count: int
    created_at: UTCDateTime


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    doc_type: str | None = Field(default=None, max_length=80)


class ParamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    document_id: int | None
    key: str
    value: str
    confidence: float | None
    page: int
    origin: str
    edited: bool


class ParamIn(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    value: str = ""
    document_id: int | None = None


class ParamPatch(BaseModel):
    key: str | None = Field(default=None, min_length=1, max_length=120)
    value: str | None = None


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    status: Status = "started"
    started_at: date | None = None  # defaults to today
    ended_at: date | None = None  # only kept when the status is "ended"


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    status: Status | None = None
    started_at: date | None = None
    ended_at: date | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    status: Status
    started_at: date
    ended_at: date | None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    documents: list[DocumentOut] = []


# ---- templates ----

class Spot(BaseModel):
    p: int  # paragraph index in the template document
    s: int  # start offset in that paragraph's text
    e: int  # end offset (exclusive)


class TemplateFieldOut(BaseModel):
    id: int
    name: str
    sample_value: str
    spots: list[Spot]
    position: int


class TemplateOut(BaseModel):
    id: int
    name: str
    description: str
    source_name: str
    source_kind: str
    field_count: int
    created_at: UTCDateTime
    updated_at: UTCDateTime


class TemplateDetail(TemplateOut):
    fields: list[TemplateFieldOut]


class TemplatePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class FieldIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    p: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    scope: Literal["all", "one"] = "all"  # "all": also every other place the same text appears


class FieldPatch(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class GenerateIn(BaseModel):
    values: dict[str, str] = {}  # field id -> value; a field left out is blanked
    filename: str = ""


class PreviewParagraph(BaseModel):
    index: int
    text: str
    in_table: bool
