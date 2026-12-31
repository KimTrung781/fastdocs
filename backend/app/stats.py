"""Statistics for one month or one quarter, shown on the Export page and downloadable as an Excel file.

What counts as "in" a period is the day something happened:
  started   - the project's start day
  1st / 2nd payment - the payment day entered in the project's details
  ended     - the project's end day

Money, in whole đồng:
  received  - the amounts of the payments whose day falls in the period
  still owed - contract value minus everything received so far, for every project, as of today
              (a payment counts as received once its day is entered and that day has come)
"""
import io
from datetime import date, timedelta
from typing import Literal, get_args
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, schemas
from .db import get_db
from .i18n import language, tr
from .textutil import collate_key, nfc, xml_safe

router = APIRouter(prefix="/api/stats")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Kind = Literal["month", "quarter"]
STATUSES = get_args(schemas.Status)
STATUS_LABEL = {
    "started": "Started",
    "first_payment_done": "1st payment",
    "second_payment_done": "2nd payment",
    "service_done": "Service done",
    "ended": "Ended",
}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
NO_SERVICE = "No service type"
DAY_FORMAT = "dd/mm/yyyy"
MONEY_FORMAT = "#,##0"

# activity name -> the project column that holds its day
ACTIVITIES = {
    "Started": "started_at",
    "1st payment": "first_payment_at",
    "2nd payment": "second_payment_at",
    "Ended": "ended_at",
}


def period_range(kind: Kind, year: int, index: int) -> tuple[date, date, str]:
    """First day, last day (inclusive) and a readable name for the chosen month or quarter."""
    if kind == "month":
        if not 1 <= index <= 12:
            raise HTTPException(400, tr("The month must be between 1 and 12."))
        start = date(year, index, 1)
        end = (date(year + 1, 1, 1) if index == 12 else date(year, index + 1, 1)) - timedelta(days=1)
        return start, end, _label(kind, year, index)
    if not 1 <= index <= 4:
        raise HTTPException(400, tr("The quarter must be between 1 and 4."))
    first_month = 3 * (index - 1) + 1
    start = date(year, first_month, 1)
    end = (date(year + 1, 1, 1) if index == 4 else date(year, first_month + 3, 1)) - timedelta(days=1)
    return start, end, _label(kind, year, index)


def _label(kind: Kind, year: int, index: int) -> str:
    first = 3 * (index - 1) + 1
    if language() == "vi":
        return f"Tháng {index}/{year}" if kind == "month" else f"Quý {index}/{year} (tháng {first}–{first + 2})"
    return f"{MONTHS[index - 1]} {year}" if kind == "month" else f"Q{index} {year} ({MONTHS[first - 1][:3]}–{MONTHS[first + 1][:3]})"


def _today() -> date:
    return date.today()


def paid(day: date | None) -> bool:
    """A payment with a day that is still to come is only a plan (or a slip of the finger)."""
    return day is not None and day <= _today()


def received(p: models.Project) -> int:
    """Everything paid so far."""
    return (p.first_payment_amount if paid(p.first_payment_at) else 0) + (p.second_payment_amount if paid(p.second_payment_at) else 0)


def still_owed(p: models.Project) -> int:
    return max(p.contract_value - received(p), 0)  # 0 when no contract value was entered


def compute(db: Session, kind: Kind, year: int, index: int) -> dict:
    start, end, label = period_range(kind, year, index)
    in_period = lambda d: d is not None and start <= d <= end  # noqa: E731

    projects = db.scalars(select(models.Project)).all()
    projects.sort(key=lambda p: (not p.service_type, collate_key(p.service_type), -p.started_at.toordinal(), -p.id))

    totals = {"started": 0, "first_payments": 0, "second_payments": 0, "ended": 0}
    money = {"received_first": 0, "received_second": 0, "contracted": 0}
    payments_without_amount = 0  # dated in this period, so they add nothing to the money received
    started_by_status = {s: 0 for s in STATUSES}
    by_service: dict[str, dict] = {}
    rows = []

    for p in projects:
        done = [
            name for name, column in ACTIVITIES.items()
            if in_period(getattr(p, column)) and ("payment" not in name or paid(getattr(p, column)))
        ]
        if not done:
            continue
        service = by_service.setdefault(
            nfc(p.service_type).casefold(),
            {"service_type": p.service_type, "started": 0, "first_payments": 0, "second_payments": 0, "ended": 0, "received": 0},
        )
        for name, key in (("Started", "started"), ("1st payment", "first_payments"), ("2nd payment", "second_payments"), ("Ended", "ended")):
            if name in done:
                totals[key] += 1
                service[key] += 1
        if "Started" in done:
            started_by_status[p.status] += 1
            money["contracted"] += p.contract_value
        for name, key, amount in (
            ("1st payment", "received_first", p.first_payment_amount),
            ("2nd payment", "received_second", p.second_payment_amount),
        ):
            if name in done:
                money[key] += amount
                service["received"] += amount
                payments_without_amount += not amount
        rows.append(
            {
                "id": p.id,
                "name": p.name,
                "service_type": p.service_type,
                "status": p.status,
                "invoice_number": p.invoice_number,
                "started_at": p.started_at,
                "first_payment_at": p.first_payment_at,
                "second_payment_at": p.second_payment_at,
                "ended_at": p.ended_at,
                "contract_value": p.contract_value,
                "first_payment_amount": p.first_payment_amount,
                "second_payment_amount": p.second_payment_amount,
                "still_owed": still_owed(p),
                "activity": [tr(name) for name in done],
            }
        )

    owing = sorted((p for p in projects if still_owed(p)), key=lambda p: (-still_owed(p), -p.id))
    money["received"] = money["received_first"] + money["received_second"]

    return {
        "period": {"kind": kind, "year": year, "index": index, "label": label, "start": start, "end": end},
        "money": money,
        "payments_without_amount": payments_without_amount,
        # not tied to the period: what is owed now
        "owed": {
            "total": sum(still_owed(p) for p in owing),
            "projects": [
                {
                    "id": p.id,
                    "name": p.name,
                    "service_type": p.service_type,
                    "status": p.status,
                    "invoice_number": p.invoice_number,
                    "contract_value": p.contract_value,
                    "received": received(p),
                    "still_owed": still_owed(p),
                }
                for p in owing
            ],
            "without_value": sum(1 for p in projects if not p.contract_value),
            "amount_without_date": sum(
                bool(amount) and day is None
                for p in projects
                for amount, day in ((p.first_payment_amount, p.first_payment_at), (p.second_payment_amount, p.second_payment_at))
            ),
            "still_to_come": sum(
                day is not None and not paid(day) for p in projects for day in (p.first_payment_at, p.second_payment_at)
            ),
        },
        "totals": {**totals, "projects": len(rows)},
        "started_by_status": started_by_status,
        "by_service": list(by_service.values()),
        "projects": rows,
    }


def build_workbook(stats: dict) -> bytes:
    wb = Workbook()
    bold = Font(name="Calibri", size=11, bold=True)  # openpyxl's own font for all other cells, only bold
    head_fill = PatternFill("solid", fgColor="E3EFE5")
    period = stats["period"]

    def header(ws, row: int, labels: list[str]):
        for col, text in enumerate(labels, start=1):
            c = ws.cell(row=row, column=col, value=tr(text))
            c.font, c.fill = bold, head_fill
            c.alignment = Alignment(horizontal="left" if col == 1 else "center", wrap_text=True)

    # ---- Summary ----
    ws = wb.active
    ws.title = tr("Summary")
    ws["A1"] = tr("WiWiPhotography statistics")
    ws["A1"].font = Font(name="Calibri", size=14, bold=True)
    ws["A2"] = period["label"]
    ws["A2"].font = Font(name="Calibri", size=12, bold=True)
    ws["A3"] = f"{period['start']:%d/%m/%Y} – {period['end']:%d/%m/%Y}"

    def money_cell(sheet, row: int, column: int, value: int):
        sheet.cell(row=row, column=column, value=value).number_format = MONEY_FORMAT

    def block(row: int, title: str | None, head: list[str], lines: list[tuple], money: bool = False) -> int:
        """A small label/number table. Returns the row where the next one starts."""
        if title:
            ws.cell(row=row, column=1, value=tr(title)).font = bold
            row += 1
        header(ws, row, head)
        for label, value in lines:
            row += 1
            ws.cell(row=row, column=1, value=tr(label))
            if money:
                money_cell(ws, row, 2, value)
            else:
                ws.cell(row=row, column=2, value=value)
        return row + 2

    t, m = stats["totals"], stats["money"]
    row = block(
        5,
        None,
        ["In this period", "Projects"],
        [
            ("Projects started", t["started"]),
            ("1st payments received", t["first_payments"]),
            ("2nd payments received", t["second_payments"]),
            ("Projects ended", t["ended"]),
        ],
    )
    row = block(
        row,
        None,
        ["Money in this period", "VND"],
        [
            ("Received from 1st payments", m["received_first"]),
            ("Received from 2nd payments", m["received_second"]),
            ("Total received", m["received"]),
            ("Contract value of projects started", m["contracted"]),
        ],
        money=True,
    )
    row = block(
        row,
        None,
        ["As of today (all projects)", "VND"],
        [("Still owed by customers", stats["owed"]["total"])],
        money=True,
    )
    row = block(
        row,
        "Projects started in this period, by their status now",
        ["Status", "Projects"],
        [(STATUS_LABEL[s], stats["started_by_status"][s]) for s in STATUSES],
    )

    ws.cell(row=row, column=1, value=tr("By service type")).font = bold
    header(ws, row + 1, ["Service type", "Started", "1st payments", "2nd payments", "Ended", "Received (VND)"])
    first_service_row = row + 2
    for r, svc in enumerate(stats["by_service"], start=first_service_row):
        name = ws.cell(row=r, column=1, value=xml_safe(svc["service_type"]) or tr(NO_SERVICE))
        name.data_type = "s"  # never a formula
        for col, key in enumerate(("started", "first_payments", "second_payments", "ended"), start=2):
            ws.cell(row=r, column=col, value=svc[key])
        money_cell(ws, r, 6, svc["received"])
    if not stats["by_service"]:
        ws.cell(row=first_service_row, column=1, value=tr("Nothing happened in this period."))
    ws.column_dimensions["A"].width = 44
    for col in "BCDEF":
        ws.column_dimensions[col].width = 18

    def table(sheet, columns: list[tuple[str, int]], rows: list[list], money_columns: set[int]):
        """A list sheet: header, one line per project, dates and money as real dates and numbers."""
        header(sheet, 1, [name for name, _ in columns])
        for r, values in enumerate(rows, start=2):
            for col, value in enumerate(values, start=1):
                if isinstance(value, str):
                    value = xml_safe(value)
                c = sheet.cell(row=r, column=col, value=value)
                if isinstance(value, str):
                    c.data_type = "s"  # a name that starts with "=" is text, not a formula
                if isinstance(value, date):
                    c.number_format = DAY_FORMAT
                    c.alignment = Alignment(horizontal="center")
                if col in money_columns:
                    c.number_format = MONEY_FORMAT
        for col, (_, width) in enumerate(columns, start=1):
            longest = max((len(values[col - 1]) for values in rows if isinstance(values[col - 1], str)), default=0)
            sheet.column_dimensions[get_column_letter(col)].width = min(60, max(width, longest + 2))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(2, len(rows) + 1)}"

    # ---- Projects ----
    table(
        wb.create_sheet(tr("Projects")),
        [("Project", 36), ("Service type", 22), ("Status", 16), ("Invoice no.", 16), ("Day started", 14), ("1st payment day", 16),
         ("2nd payment day", 16), ("Day ended", 14), ("What happened in this period", 34), ("Contract value", 16),
         ("1st payment amount", 20), ("2nd payment amount", 20), ("Still owed today", 18)],
        [
            [
                p["name"],
                p["service_type"] or tr(NO_SERVICE),
                tr(STATUS_LABEL[p["status"]]),
                p["invoice_number"],
                p["started_at"],
                p["first_payment_at"],
                p["second_payment_at"],
                p["ended_at"],
                ", ".join(p["activity"]),
                p["contract_value"] or None,  # blank: not entered
                p["first_payment_amount"] or None,
                p["second_payment_amount"] or None,
                p["still_owed"] if p["contract_value"] else None,
            ]
            for p in stats["projects"]
        ],
        money_columns={10, 11, 12, 13},
    )

    # ---- Still owed ----
    ws = wb.create_sheet(tr("Still owed"))
    owed = stats["owed"]["projects"]
    table(
        ws,
        [("Project", 36), ("Service type", 22), ("Status", 16), ("Invoice no.", 16), ("Contract value", 16), ("Received", 16), ("Still owed", 16)],
        [
            [p["name"], p["service_type"] or tr(NO_SERVICE), tr(STATUS_LABEL[p["status"]]), p["invoice_number"], p["contract_value"], p["received"], p["still_owed"]]
            for p in owed
        ],
        money_columns={5, 6, 7},
    )
    if owed:
        total = len(owed) + 2
        ws.cell(row=total, column=1, value=tr("Total")).font = bold
        c = ws.cell(row=total, column=7, value=stats["owed"]["total"])
        c.font, c.number_format = bold, MONEY_FORMAT
    else:
        ws.cell(row=2, column=1, value=tr("Nothing is owed."))

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _filename(kind: str, year: int, index: int) -> str:
    part = f"{index:02d}" if kind == "month" else f"Q{index}"
    return f"WiWiPhotography-stats-{year}-{part}.xlsx"


@router.get("")
def stats(
    kind: Kind = "month",
    year: int = Query(ge=2000, le=2100),
    index: int = Query(ge=1, le=12),
    db: Session = Depends(get_db),
):
    return compute(db, kind, year, index)


@router.get("/export")
def export(
    kind: Kind = "month",
    year: int = Query(ge=2000, le=2100),
    index: int = Query(ge=1, le=12),
    db: Session = Depends(get_db),
):
    data = build_workbook(compute(db, kind, year, index))
    name = _filename(kind, year, index)
    return Response(
        data,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"},
    )
