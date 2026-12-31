"""Price quotations (báo giá): unit price x quantity = total, VAT, and the finished sheet as Excel or PDF."""
import json
import re
import threading
from datetime import date
from typing import Literal
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import models, quote_files
from .db import get_db
from .i18n import tr
from .money import in_words, line_total, totals
from .schemas import MAX_VND, Day, LongText, ProjectOut, TidyText, UTCDateTime
from .textutil import xml_safe

router = APIRouter(prefix="/api/quotes")
_making_a_project = threading.Lock()  # two quick clicks must not make two projects

DEFAULT_NOTES = (
    "This quotation includes 02 rounds of retouching & editing.\n"
    "Price quotation excludes transportation; accommodation & meals for crew.\n"
    "Advance payment 50% of contract value must be completed at least 15 days before shooting date.\n"
    "Photoshoot dates will not be reserved until advance payment is received."
)


class Item(BaseModel):
    description: TidyText = Field(default="", max_length=300)
    unit: TidyText = Field(default="", max_length=40)
    # limits keep qty x price exact in the browser too, which shows the same totals while typing
    qty: float = Field(default=0, ge=0, le=10_000, multiple_of=0.01)
    unit_price: int = Field(default=0, ge=0, le=1_000_000_000)  # whole đồng


class QuoteIn(BaseModel):
    customer_name: TidyText = Field(default="", max_length=200)
    contact: TidyText = Field(default="", max_length=200)
    customer_id: TidyText = Field(default="", max_length=80)
    quote_number: TidyText = Field(default="", max_length=60)
    quote_date: Day
    valid_date: Day | None = None
    project_name: TidyText = Field(default="", max_length=200)
    service_type: TidyText = Field(default="", max_length=80)  # for the project made from it; not printed
    shooting_time: TidyText = Field(default="", max_length=200)
    items: list[Item] = Field(default=[], max_length=100)
    vat_rate: float = Field(default=8, ge=0, le=100, multiple_of=0.01)
    words_language: Literal["vi", "en"] = "vi"
    prepared_by: TidyText = Field(default="WIWI PHUONG", max_length=120)
    notes: LongText = Field(default=DEFAULT_NOTES, max_length=4000)


class QuoteSummary(BaseModel):
    id: int
    quote_number: str
    customer_name: str
    project_name: str
    quote_date: date
    grand: int
    updated_at: UTCDateTime


class QuoteOut(QuoteIn):
    id: int
    quote_date: date  # no range check on the way out: a quotation saved by an earlier version must still open
    valid_date: date | None
    amount: int
    vat: int
    grand: int
    words: str
    project_id: int | None = None  # the project created from this quotation, if there is one
    project_contract_value: int = 0


def _project_of(db: Session, quote_id: int) -> models.Project | None:
    return db.scalar(select(models.Project).where(models.Project.quote_id == quote_id))


def _with_project(db: Session, data: dict) -> dict:
    p = _project_of(db, data["id"])
    if p:
        data["project_id"], data["project_contract_value"] = p.id, p.contract_value
    return data


def _out(q: models.Quote) -> dict:
    data = {c.name: getattr(q, c.name) for c in q.__table__.columns}
    data["items"] = json.loads(q.items)
    data.update(totals(data["items"], q.vat_rate))
    data["words"] = in_words(data["grand"], q.words_language)
    return data


def _get(db: Session, quote_id: int) -> models.Quote:
    q = db.get(models.Quote, quote_id)
    if q is None:
        raise HTTPException(404, tr("Quotation not found"))
    return q


def _apply(q: models.Quote, body: QuoteIn) -> None:
    if body.valid_date and body.valid_date < body.quote_date:
        raise HTTPException(400, tr("The valid date can't be before the quote date."))
    data = body.model_dump()
    # rows left completely empty are dropped (a unit alone is just the form's suggestion)
    items = [i for i in data.pop("items") if i["description"] or i["qty"] or i["unit_price"]]
    for key, value in data.items():
        setattr(q, key, value)
    q.items = json.dumps(items, ensure_ascii=False)


@router.get("", response_model=list[QuoteSummary])
def list_quotes(db: Session = Depends(get_db)):
    return [_out(q) for q in db.scalars(select(models.Quote).order_by(models.Quote.quote_date.desc(), models.Quote.id.desc()))]


@router.get("/defaults")
def defaults(db: Session = Depends(get_db)):
    """What a new quotation starts with. The number continues from the highest one used so far."""
    best = None
    for number in db.scalars(select(models.Quote.quote_number)):
        m = re.fullmatch(r"(.*?)(\d{1,12})", number)
        if m and (best is None or int(m[2]) > int(best[2])):
            best = m
    number = f"{best[1]}{int(best[2]) + 1:0{len(best[2])}d}" if best else "00001"
    return {"quote_number": number, "notes": DEFAULT_NOTES, "prepared_by": "WIWI PHUONG"}


@router.post("", response_model=QuoteOut, status_code=201)
def create_quote(body: QuoteIn, db: Session = Depends(get_db)):
    q = models.Quote()
    _apply(q, body)
    db.add(q)
    db.commit()
    return _with_project(db, _out(q))


@router.get("/{quote_id}", response_model=QuoteOut)
def get_quote(quote_id: int, db: Session = Depends(get_db)):
    return _with_project(db, _out(_get(db, quote_id)))


@router.put("/{quote_id}", response_model=QuoteOut)
def update_quote(quote_id: int, body: QuoteIn, db: Session = Depends(get_db)):
    q = _get(db, quote_id)
    _apply(q, body)
    db.commit()
    return _with_project(db, _out(q))


def _description(data: dict) -> str:
    """What the project should remember from the quotation."""
    lines = [tr("From quotation {number}", number=data["quote_number"]).strip()]
    for label, key in ((tr("Customer name"), "customer_name"), (tr("Contact"), "contact"), (tr("Estimated shooting time"), "shooting_time")):
        if data[key]:
            lines.append(f"{label}: {data[key]}")
    for item in data["items"]:
        qty = f"{item['qty']:g} {item['unit']}".strip()
        total = line_total(item["qty"], item["unit_price"])
        lines.append(f"- {item['description'] or tr('Item')}: {qty} x {item['unit_price']:,} = {total:,} VND")
    lines.append(tr("Total with {rate}% VAT: {amount} VND", rate=f"{data['vat_rate']:g}", amount=f"{data['grand']:,}"))
    return "\n".join(lines)


@router.post("/{quote_id}/project", response_model=ProjectOut)
def create_project_from_quote(quote_id: int, db: Session = Depends(get_db)):
    """Start a project from a quotation. Asking again gives back the same project instead of a copy."""
    data = _out(_get(db, quote_id))
    with _making_a_project:
        p = _project_of(db, quote_id)
        if p is None:
            name = data["project_name"] or data["customer_name"] or tr("Quotation {number}", number=data["quote_number"]).strip()
            p = models.Project(
                name=name[:200],
                description=_description(data),
                started_at=date.today(),
                service_type=data["service_type"],
                contract_value=min(data["grand"], MAX_VND),  # what the customer pays, VAT included
                quote_id=quote_id,
            )
            db.add(p)
            db.commit()
    return ProjectOut.model_validate(p)


@router.delete("/{quote_id}", status_code=204)
def delete_quote(quote_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, quote_id))
    # SQLite can give a new quotation the same id again, so projects must forget this one
    db.execute(update(models.Project).where(models.Project.quote_id == quote_id).values(quote_id=None, updated_at=models.Project.updated_at))
    db.commit()
    return Response(status_code=204)


@router.get("/{quote_id}/export")
def export_quote(quote_id: int, format: Literal["xlsx", "pdf"] = "xlsx", db: Session = Depends(get_db)):
    data = _out(_get(db, quote_id))
    data = {k: xml_safe(v) if isinstance(v, str) else v for k, v in data.items()}
    for item in data["items"]:
        item["total"] = line_total(item["qty"], item["unit_price"])
        item["description"], item["unit"] = xml_safe(item["description"]), xml_safe(item["unit"])
    data["notes"] = [line.strip() for line in data["notes"].splitlines() if line.strip()]
    content = quote_files.build_xlsx(data) if format == "xlsx" else quote_files.build_pdf(data)
    label = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", data["quote_number"] or str(quote_id)).strip(" .-") or str(quote_id)
    name = f"{label}_Quotation.{format}"
    return Response(
        content,
        media_type=quote_files.MIME[format],
        headers={"Content-Disposition": f"attachment; filename=\"Quotation.{format}\"; filename*=UTF-8''{urlquote(name)}"},
    )
