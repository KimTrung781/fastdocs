from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="started")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    # added in step 5 (migrate_project_data fills them in for older projects)
    started_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_at: Mapped[date | None] = mapped_column(Date, nullable=True)  # only set while status is "ended"
    # added with the WiWiPhotography rename (server_default keeps older databases valid)
    service_type: Mapped[str] = mapped_column(String(80), default="", server_default="")  # loại dịch vụ
    invoice_number: Mapped[str] = mapped_column(String(60), default="", server_default="")  # hoá đơn số
    first_payment_at: Mapped[date | None] = mapped_column(Date, nullable=True)  # day of the 1st payment
    second_payment_at: Mapped[date | None] = mapped_column(Date, nullable=True)  # day of the 2nd payment
    # money, in whole đồng; 0 means "not entered"
    contract_value: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    first_payment_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    second_payment_amount: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    quote_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # the quotation it was created from

    documents: Mapped[list["Document"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Document.slot"
    )
    params: Mapped[list["Param"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Document(Base):
    """One of the (up to) 10 documents of a project."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    slot: Mapped[int]  # 1..10
    title: Mapped[str] = mapped_column(String(200), default="")
    doc_type: Mapped[str] = mapped_column(String(80), default="")  # free text for now; kinds decided later
    file_path: Mapped[str] = mapped_column(String(500), default="")  # relative to FILES_DIR
    ocr_text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # added in step 2 (server_default keeps rows from older databases valid)
    file_name: Mapped[str] = mapped_column(String(300), default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="done")
    error: Mapped[str] = mapped_column(Text, default="", server_default="")
    engine: Mapped[str] = mapped_column(String(30), default="", server_default="")
    page_count: Mapped[int] = mapped_column(default=0, server_default="0")

    project: Mapped[Project] = relationship(back_populates="documents")


class Param(Base):
    """An editable value extracted from a document (or added by hand)."""

    __tablename__ = "params"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    key: Mapped[str] = mapped_column(String(120))
    value: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_box: Mapped[str] = mapped_column(Text, default="")  # reserved: JSON box for highlighting
    # added in step 3
    page: Mapped[int] = mapped_column(default=1, server_default="1")
    origin: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")  # "scan" | "manual"
    edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # what the scan originally produced, so a re-scan can recognise a field the user already fixed
    scan_key: Mapped[str] = mapped_column(String(120), default="", server_default="")
    scan_value: Mapped[str] = mapped_column(Text, default="", server_default="")

    project: Mapped[Project] = relationship(back_populates="params")


class Template(Base):
    """A Word document with named fields; filling the fields produces a new .docx."""

    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    source_name: Mapped[str] = mapped_column(String(300), default="")
    source_kind: Mapped[str] = mapped_column(String(20), default="docx")  # "docx" | "pdf" | "image"
    file_path: Mapped[str] = mapped_column(String(500), default="")  # the stored .docx, relative to FILES_DIR
    # which version's way of counting paragraphs and letters the fields use (see template_upgrade.py)
    counted_as: Mapped[int] = mapped_column(Integer, default=2, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    fields: Mapped[list["TemplateField"]] = relationship(
        back_populates="template", cascade="all, delete-orphan", order_by="TemplateField.position"
    )


class TemplateField(Base):
    __tablename__ = "template_fields"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("templates.id"))
    name: Mapped[str] = mapped_column(String(120))
    sample_value: Mapped[str] = mapped_column(Text, default="")
    # JSON list of {"p": paragraph index, "s": start, "e": end}: every place this field's value goes
    spots: Mapped[str] = mapped_column(Text, default="[]")
    position: Mapped[int] = mapped_column(default=0)

    template: Mapped[Template] = relationship(back_populates="fields")


class Quote(Base):
    """A price quotation (báo giá). Totals are always worked out from the lines, never stored."""

    __tablename__ = "quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(200), default="")
    contact: Mapped[str] = mapped_column(String(200), default="")
    customer_id: Mapped[str] = mapped_column(String(80), default="")
    quote_number: Mapped[str] = mapped_column(String(60), default="")
    quote_date: Mapped[date] = mapped_column(Date)
    valid_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    project_name: Mapped[str] = mapped_column(String(200), default="")
    # not printed on the sheet: carried over to the project made from this quotation
    service_type: Mapped[str] = mapped_column(String(80), default="", server_default="")
    shooting_time: Mapped[str] = mapped_column(String(200), default="")
    items: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of {description, unit, qty, unit_price}
    vat_rate: Mapped[float] = mapped_column(Float, default=8)
    words_language: Mapped[str] = mapped_column(String(5), default="vi")
    prepared_by: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
