"""Filling the fields of a template from a project.

A field gets one of the project's own details when its name says which one ("Giá trị hợp đồng", "Số hóa đơn (nếu có)",
"Invoice no."), otherwise the parameter with the same name. A field with any other name stays empty: a wrong amount in
a contract is worse than a missing one.

The text that stands at that place in the template shows how to write the value: "5.000.000 đ" becomes "25.000.000 đ",
"ngày 05 tháng 01 năm 2026" becomes "ngày 29 tháng 12 năm 2026". If something else stands there, a whole clause for
example, the field is left alone too.
"""
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Callable, Literal

from . import models
from .i18n import tr
from .money import in_words
from .stats import still_owed
from .textutil import collate_key, nfc
from .vi import VI

Kind = Literal["text", "name", "money", "words", "day"]
Value = str | int | date | None


# ---------- which detail a field is for ----------

@dataclass(frozen=True)
class Detail:
    label: str  # the app's own name for it, in English; the Vietnamese one is in vi.py. Both are recognised.
    kind: Kind
    value: Callable[[models.Project, models.Quote | None], Value]
    also: tuple[str, ...] = ()  # other names for it, without accents and capitals


def _names(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(","))


def _of_quote(column: str):
    return lambda p, q: getattr(q, column) if q else None


def _money(label: str, value, also: tuple[str, ...]) -> list[Detail]:
    """An amount, and the same amount written out in words."""
    in_letters = tuple(f"{name} {how}" for name in also for how in ("bang chu", "viet bang chu", "in words"))
    return [Detail(label, "money", value, also), Detail(f"{label} in words", "words", value, in_letters)]


def _payment(number: str, amount: str, day: str, names: tuple[str, ...]) -> list[Detail]:
    """ "Đợt 1" is also "Thanh toán đợt 1", "Số tiền thanh toán đợt 1" and so on."""
    amounts = tuple(before + n for n in names for before in ("", "thanh toan ", "so tien ", "so tien thanh toan "))
    days = tuple(f"ngay {n}" for n in amounts) + tuple(f"{n} date" for n in names)
    return [
        *_money(f"{number} payment amount", lambda p, q: getattr(p, amount) or None, amounts + tuple(f"{n} amount" for n in names)),
        Detail(f"{number} payment date", "day", lambda p, q: getattr(p, day), days),
    ]


DETAILS = [
    # the project (0 means that an amount was not entered)
    Detail("Project name", "name", lambda p, q: p.name, _names("du an, ten project, project, name of project")),
    Detail("Service type", "text", lambda p, q: p.service_type, _names("dich vu, ten dich vu, goi dich vu, loai hinh dich vu, service, type of service")),
    Detail("Day started", "day", lambda p, q: p.started_at, _names("ngay bat dau du an, ngay bat dau thuc hien, start date, starting date, date started")),
    Detail("Day ended", "day", lambda p, q: p.ended_at, _names("ngay ket thuc du an, ngay hoan thanh, ngay hoan tat, end date, date ended, completion date")),
    *_money(
        "Contract value",
        lambda p, q: p.contract_value or None,
        _names(
            "tong gia tri hop dong, gia tri hd, tong gia tri hd, tri gia hop dong, gia hop dong, so tien hop dong, tong tien hop dong, "
            "tong gia tri, total contract value, value of contract, value of the contract, contract amount, contract price"
        ),
    ),
    Detail("Invoice number", "text", lambda p, q: p.invoice_number, _names("hoa don so, ma hoa don, hoa don, so hoa don gtgt, so hoa don vat, invoice no, invoice")),
    *_payment("1st", "first_payment_amount", "first_payment_at", _names("dot 1, lan 1, tien coc, tien dat coc, coc, dat coc, tam ung, tien tam ung, 1st payment, first payment, deposit, advance payment, down payment")),
    *_payment("2nd", "second_payment_amount", "second_payment_at", _names("dot 2, lan 2, 2nd payment, second payment")),
    # Only under the app's own names for it. "Số tiền còn lại" in a contract is what is left after the deposit, whether
    # that has been paid or not, so that would be another amount.
    *_money("Still owed", lambda p, q: still_owed(p) if p.contract_value else None, _names("so tien con no")),
    # the quotation that it was made from, if there is one
    Detail("Customer name", "name", _of_quote("customer_name"), _names("khach hang, ten khach, ho ten khach hang, ho va ten khach hang, customer, client, client name, name of customer")),
    Detail("Contact", "text", _of_quote("contact"), _names("thong tin lien he, contact details, contact information")),
    Detail("Customer ID", "text", _of_quote("customer_id"), _names("ma kh, client id, customer code")),
    Detail("Quote number", "text", _of_quote("quote_number"), _names("bao gia so, ma bao gia, quotation number, quote no, quotation no")),
    Detail("Quote date", "day", _of_quote("quote_date"), _names("quotation date")),
    Detail("Estimated shooting time", "text", _of_quote("shooting_time"), _names("thoi gian chup, ngay chup, ngay chup du kien, lich chup, shooting time, shooting date")),
    # neither
    Detail("Today", "day", lambda p, q: date.today(), _names("ngay hom nay, ngay lap, todays date")),
]

# a remark behind a name, a number before it, and the "(2)" that a second field with the same name gets
_REMARK = re.compile(r"[(\[]\s*(?:vnđ|vnd|đồng|đ|₫|nếu có|bằng số|if any|if applicable|in vnd|in figures)\s*[)\]]", re.IGNORECASE)
_NUMBERING = re.compile(r"^\s*(?:\d+[.)]\s*)+")
_AGAIN = re.compile(r"\s*\(\d+\)\s*$")


def _key(name: str) -> str:
    """ "2. Giá trị hợp đồng (VNĐ):" and "GIÁ TRỊ HỢP ĐỒNG" are the same name."""
    text = re.sub("['’]", "", _NUMBERING.sub("", _REMARK.sub(" ", nfc(name))))
    return " ".join(re.sub(r"[\W_]+", " ", collate_key(text)[0]).split())


_BY_NAME = {_key(name): d for d in DETAILS for name in (d.label, VI[d.label], *d.also)}
_IN_WORDS_OF = {d.label.removesuffix(" in words"): d for d in DETAILS if d.kind == "words"}
# By themselves these do not say which amount. That is the one just before them.
_JUST_IN_WORDS = {
    "bang chu", "viet bang chu", "ghi bang chu", "so tien bang chu", "so tien viet bang chu", "gia tri bang chu", "in words", "amount in words",
}


def _first_place(f: models.TemplateField) -> tuple[int, int]:
    return min(((spot["p"], spot["s"]) for spot in json.loads(f.spots or "[]")), default=(0, 0))


def details_of(t: models.Template) -> dict[int, Detail]:
    """The fields of a template that are for one of the project's details, by their id."""
    found: dict[int, Detail] = {}
    before: Detail | None = None
    for f in sorted(t.fields, key=_first_place):
        if _key(_AGAIN.sub("", f.name)) in _JUST_IN_WORDS:
            detail = _IN_WORDS_OF.get(before.label) if before else None
        else:
            detail = _BY_NAME.get(_key(f.name))
        if detail:
            found[f.id] = detail
        before = detail
    return found


# ---------- writing a value the way the template does ----------
# Each of these gives None when the text in the template is something else than such a value.

_LINE = r"(?:[.…_‐-―-]{2,}|…)"  # dots or dashes to write on
_UNIT = r"(?:vnđ|vnd|đồng|dong|đ|₫)(?!\w)"
_AMOUNT = re.compile(
    rf"(?:{_UNIT}\s*)?(?P<number>\d{{1,3}}(?:[.,\s]\d{{3}})+(?!\d)|\d+|{_LINE})(?P<cents>[.,]\d{{1,2}}(?!\d))?"
    rf"(?P<scale>\s*(?:triệu|tr|nghìn|ngàn|k|tỷ|tỉ)(?!\w))?(?P<unit>\s*{_UNIT})?",
    re.IGNORECASE,
)

_JUST_AMOUNT = re.compile(rf"\W*{_AMOUNT.pattern}\W*", re.IGNORECASE)

_SPELLED = {
    "vi": set("không một mốt hai ba bốn tư năm lăm nhăm sáu bảy bẩy tám chín mười mươi trăm nghìn ngàn triệu tỷ tỉ lẻ linh".split()),
    "en": set(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen "
        "twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion trillion and".split()
    ),
}
_DONG = {"vi": r"(?:việt\s+nam\s+)?đồng(?:\s+việt\s+nam)?|vnđ|vnd", "en": r"(?:vietnamese\s+)?dongs?|vnd"}
_EXACTLY = {"vi": "chẵn", "en": "only"}
_WORDS = [
    (
        language,
        re.compile(
            rf"(?P<lead>(?:[^\w.…‐-―-]|[‐-―-](?![‐-―-]))*(?:(?:số\s+tiền\s+)?(?:viết\s+|ghi\s+)?bằng\s+chữ|in\s+words)?\s*[:：]?\s*)"
            rf"(?P<words>[^\W\d_]+(?:[\s,-]+[^\W\d_]+)*?|{_LINE})"
            rf"(?P<unit>\s*(?:{_DONG[language]}))?(?P<exactly>\s+{_EXACTLY[language]})?(?P<rest>{rest})",
            re.IGNORECASE | re.DOTALL,
        ),
    )
    for rest in (r"\W*", r"\s*[,;(].*")
    for language in ("vi", "en")
]
_SAYS_AMOUNT = re.compile(r"\d|\b(?:trăm|nghìn|ngàn|triệu|tỷ|tỉ|hundred|thousand|million|billion)\b", re.IGNORECASE)
_IN_WORDS = re.compile(r"bằng\s+chữ|in\s+words", re.IGNORECASE)
_VAT = re.compile(r"\b(?:vat|thuế(?:\s+gtgt)?|gtgt)\b[\s:(]*\d+(?:[.,]\d+)?\s*%|\d+(?:[.,]\d+)?\s*%\s*(?:thuế|vat|gtgt)\b", re.IGNORECASE)


def _would_be_stale(text: str) -> bool:
    """Does what stands around the value say more about an amount or a day? Then only a person can say what to do."""
    return bool(_SAYS_AMOUNT.search(_VAT.sub("", text)))


def _same_capitals(sample: str, text: str) -> str:
    if len(sample) > 1 and sample.isupper():
        return text.upper()
    if len(sample.split()) > 1 and sample.istitle():
        return text.title()
    return text[0].lower() + text[1:] if sample[:1].islower() else text


def _words_like(sample: str, amount: int) -> str | None:
    if not re.search(r"\w", sample):
        return in_words(amount, "vi")
    for language, pattern in _WORDS:
        m = pattern.fullmatch(sample)
        if not m or not set(spelled := re.findall(r"[^\W\d_]+", m["words"].casefold())) <= _SPELLED[language]:
            continue
        rest = m["rest"]
        if _would_be_stale(rest):
            if not _JUST_AMOUNT.fullmatch(rest):
                continue
            rest = _amount_like(rest, amount)  # "Năm triệu đồng (5.000.000 đ)"
        words = in_words(amount, language).removesuffix(" đồng").removesuffix(" Vietnamese dong")
        exactly = m["exactly"] if m["exactly"] and (language == "en" or amount % 1000 == 0) else ""
        return f"{m['lead']}{_same_capitals(m['words'], words) if spelled else words}{m['unit'] or ''}{exactly}{rest}"
    return None


def _amount_like(sample: str, amount: int) -> str | None:
    if not re.search(r"\w", sample):
        return f"{amount:,}".replace(",", ".")
    m = max(_AMOUNT.finditer(sample), key=lambda found: sum(c.isdigit() for c in found["number"]), default=None)
    if not m:
        return None
    digits = sum(c.isdigit() for c in m["number"])
    if 0 < digits < 4 and not (m["unit"] or m["scale"]):
        return None  # "50%", "2 đợt"
    separator = "." if digits < 4 else next((c for c in m["number"] if not c.isdigit()), "")
    before, after = sample[: m.start()], sample[m.end():]
    if _SAYS_AMOUNT.search(before):
        return None
    # "5.000.000 đ (bằng chữ: năm triệu đồng)": the same amount once more
    if _would_be_stale(after) or _IN_WORDS.search(after):
        repeated = _words_like(after, amount) or (_amount_like(after, amount) if _JUST_AMOUNT.fullmatch(after) else None)
        if repeated is None and _would_be_stale(after):
            return None
        after = repeated or after
    prefix = m[0][: m.start("number") - m.start()]
    return f"{before}{prefix}{f'{amount:,}'.replace(',', separator)}{m['unit'] or ''}{after}"


_D = rf"(?:\d{{1,2}}|{_LINE})"
_Y = rf"(?:\d{{4}}|\d*{_LINE}|\d{{2}}(?!\d))"
_MONTHS = "January February March April May June July August September October November December".split()
_MONTH = "|".join(f"{name[:3]}(?:{name[3:]})?" for name in _MONTHS)
_DAYS = {
    "words": re.compile(rf"(?P<d>{_D})(?P<a>\s*tháng\s*)(?P<m>{_D})(?P<b>\s*,?\s*năm\s*)(?P<y>{_Y})", re.IGNORECASE),
    "English": re.compile(rf"\b(?P<d>\d{{1,2}})(?P<th>st|nd|rd|th)?(?P<a>\s+)(?P<m>{_MONTH})(?P<b>\.?,?\s+)(?P<y>\d{{4}})", re.IGNORECASE),
    "American": re.compile(rf"\b(?P<m>{_MONTH})(?P<a>\.?\s+)(?P<d>\d{{1,2}})(?P<th>st|nd|rd|th)?(?P<b>,?\s+)(?P<y>\d{{4}})", re.IGNORECASE),
    "figures": re.compile(rf"(?P<d>{_D})(?P<a>\s*[/.-]\s*)(?P<m>{_D})(?P<b>(?P=a))(?P<y>{_Y})"),
}
_WEEKDAY = re.compile(r"\bthứ\b|\bchủ\s+nhật\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", re.IGNORECASE)


def _day_like(sample: str, day: date) -> str | None:
    if not re.search(r"\w", sample):
        return f"{day:%d/%m/%Y}"
    style, m = next(((style, m) for style, pattern in _DAYS.items() if (m := pattern.search(sample))), (None, None))
    if not m:
        return None
    year = f"{day:%y}" if re.fullmatch(r"\d{2}", m["y"]) else str(day.year)
    if style in ("English", "American"):
        full = _MONTHS[day.month - 1]
        month = full if len(m["m"]) > 3 or m["m"].lower() == "may" else full[:3]
        th = ("th" if day.day in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(day.day % 10, "th")) if m["th"] else ""
        first, second = (f"{day.day}{th}", month) if style == "English" else (month, f"{day.day}{th}")
    else:
        short = any(len(part) == 1 and part.isdigit() for part in (m["d"], m["m"]))  # "5/1/2026"
        first = str(day.day) if short else f"{day.day:02d}"
        # official letters write "tháng 01" and "tháng 02", but "tháng 3"
        second = str(day.month) if short or (style == "words" and day.month > 2) else f"{day.month:02d}"
    new = f"{first}{m['a']}{second}{m['b']}{year}"
    before, after = sample[: m.start()], sample[m.end():]
    if re.search(r"\d", before + after) or _WEEKDAY.search(before + after):
        return new  # a time or a day of the week belonged to the day in the example
    return f"{before}{new}{after}"  # "Đà Nẵng, ngày …" stays


def write_like(sample: str, value: Value, kind: Kind) -> str | None:
    sample = nfc(sample).strip()
    if kind == "money":
        return _amount_like(sample, value)
    if kind == "words":
        return _words_like(sample, value)
    if kind == "day":
        return _day_like(sample, value)
    if kind == "name" and len(sample) > 1 and sample.isupper():
        return value.upper()  # "ÔNG NGUYỄN VĂN A"
    return value


# ---------- the whole template ----------

def fill(t: models.Template, p: models.Project, q: models.Quote | None) -> list[dict]:
    """What this project can fill in, as {field_id, value, detail}. `detail` is "" when it came from a parameter."""
    params: dict[str, str] = {}
    for param in p.params:
        if param.value.strip():
            params.setdefault(nfc(param.key).strip().casefold(), param.value)
    details = details_of(t)
    out = []
    for f in t.fields:
        detail = details.get(f.id)
        value = detail.value(p, q) if detail else None
        written = write_like(f.sample_value, value, detail.kind) if value not in (None, "") else None
        if written is not None:
            out.append({"field_id": f.id, "value": written, "detail": tr(detail.label)})
        elif (found := params.get(nfc(f.name).strip().casefold())) is not None:
            out.append({"field_id": f.id, "value": found, "detail": ""})
    return out
