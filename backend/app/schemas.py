from datetime import date, datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .i18n import Language, tr, tr_saved
from .textutil import nfc

Status = Literal["started", "first_payment_done", "second_payment_done", "service_done", "ended"]
DocStatus = Literal["queued", "processing", "done", "failed"]


def _as_utc(v: datetime) -> datetime:
    # SQLite returns naive datetimes; mark them UTC so the browser converts correctly.
    return v.replace(tzinfo=timezone.utc) if v.tzinfo is None else v


UTCDateTime = Annotated[datetime, AfterValidator(_as_utc)]


def _tidy(v: str | None) -> str | None:
    """Trim and collapse runs of spaces, so "Wedding " and "Wedding" count as the same service type."""
    return " ".join(nfc(v).split()) if v is not None else None


def _required(v: str | None) -> str | None:
    if v == "":
        raise ValueError(tr("Give it a name."))
    return v


def _business_day(v: date | None) -> date | None:
    """A year typed short ("26" becomes the year 0026) is a valid date, so it has to be caught here."""
    if v is not None and not 2000 <= v.year <= 2100:
        raise ValueError(tr("Check the date {day}: the year must be between 2000 and 2100.", day=f"{v:%d/%m}/{v.year}"))
    return v


TidyText = Annotated[str, AfterValidator(_tidy)]
NameText = Annotated[str, AfterValidator(_tidy), AfterValidator(_required)]
LineText = Annotated[str, AfterValidator(lambda v: nfc(v).strip()), AfterValidator(_required)]
LongText = Annotated[str, AfterValidator(nfc)]  # several lines: kept as typed
Day = Annotated[date, AfterValidator(_business_day)]

MAX_VND = 999_999_999_999  # whole đồng, 12 digits: far above any contract, and the most the money boxes take


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slot: int
    title: str
    doc_type: str
    file_name: str
    status: DocStatus
    error: Annotated[str, AfterValidator(tr_saved)]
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
    key: LineText = Field(min_length=1, max_length=120)
    value: LongText = ""
    document_id: int | None = None


class ParamPatch(BaseModel):
    key: LineText | None = Field(default=None, min_length=1, max_length=120)
    value: LongText | None = None


class ProjectIn(BaseModel):
    name: NameText = Field(min_length=1, max_length=200)
    description: LongText = ""
    status: Status = "started"
    started_at: Day | None = None  # defaults to today
    ended_at: Day | None = None  # only kept when the status is "ended"
    service_type: TidyText = Field(default="", max_length=80)
    invoice_number: TidyText = Field(default="", max_length=60)
    first_payment_at: Day | None = None
    second_payment_at: Day | None = None
    contract_value: int = Field(default=0, ge=0, le=MAX_VND)
    first_payment_amount: int = Field(default=0, ge=0, le=MAX_VND)
    second_payment_amount: int = Field(default=0, ge=0, le=MAX_VND)


class ProjectPatch(BaseModel):
    name: NameText | None = Field(default=None, min_length=1, max_length=200)
    description: LongText | None = None
    status: Status | None = None
    started_at: Day | None = None
    ended_at: Day | None = None
    service_type: TidyText | None = Field(default=None, max_length=80)
    invoice_number: TidyText | None = Field(default=None, max_length=60)
    first_payment_at: Day | None = None  # null clears it
    second_payment_at: Day | None = None
    contract_value: int | None = Field(default=None, ge=0, le=MAX_VND)  # 0 clears it
    first_payment_amount: int | None = Field(default=None, ge=0, le=MAX_VND)
    second_payment_amount: int | None = Field(default=None, ge=0, le=MAX_VND)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    status: Status
    started_at: date
    ended_at: date | None
    service_type: str
    invoice_number: str
    first_payment_at: date | None
    second_payment_at: date | None
    contract_value: int
    first_payment_amount: int
    second_payment_amount: int
    quote_id: int | None
    created_at: UTCDateTime
    updated_at: UTCDateTime
    documents: list[DocumentOut] = []


class LanguageChoice(BaseModel):
    language: Language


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
    detail: str = ""  # the detail of a project that this field is filled from (autofill.py), as the app calls it


class FilledField(BaseModel):
    field_id: int
    value: str
    detail: str  # as above; "" when the value came from a parameter with the same name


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
    name: NameText | None = Field(default=None, min_length=1, max_length=200)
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
