"""Quotation arithmetic in whole đồng, and amounts written out in words."""
from decimal import ROUND_HALF_UP, Decimal


def dong(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def line_total(qty: float, unit_price: int) -> int:
    return dong(Decimal(str(qty)) * unit_price)


def totals(items: list[dict], vat_rate: float) -> dict:
    amount = sum(line_total(i["qty"], i["unit_price"]) for i in items)
    vat = dong(Decimal(amount) * Decimal(str(vat_rate)) / 100)
    return {"amount": amount, "vat": vat, "grand": amount + vat}


_VI = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")
_EN = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen"
).split()
_EN_TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()


def _vi_group(n: int, full: bool) -> str:
    """0-999. `full` says a larger group stands before it, so leading zeros are read out."""
    h, t, u = n // 100, n // 10 % 10, n % 10
    words = [_VI[h], "trăm"] if h or full else []
    if t == 0:
        if u:
            words += (["lẻ"] if words else []) + [_VI[u]]
    else:
        words += ["mười"] if t == 1 else [_VI[t], "mươi"]
        if u == 1 and t > 1:
            words.append("mốt")
        elif u == 4 and t > 1:
            words.append("tư")
        elif u == 5:
            words.append("lăm")
        elif u:
            words.append(_VI[u])
    return " ".join(words)


def _vi(n: int) -> str:
    if n == 0:
        return "không"
    if n >= 10**9:  # "tỷ" repeats for anything larger: một nghìn tỷ, …
        rest = n % 10**9
        return _vi(n // 10**9) + " tỷ" + (" " + _vi_below_billion(rest, True) if rest else "")
    return _vi_below_billion(n, False)


def _vi_below_billion(n: int, full: bool) -> str:
    words = []
    for value, unit in ((n // 10**6, "triệu"), (n // 1000 % 1000, "nghìn"), (n % 1000, "")):
        if value:
            words.append(f"{_vi_group(value, full)} {unit}".strip())
            full = True
        # an empty group is skipped, but what follows is still read with its zeros
        full = full or bool(words)
    return " ".join(words)


def _en(n: int) -> str:
    if n < 20:
        return _EN[n]
    if n < 100:
        return _EN_TENS[n // 10] + (f"-{_EN[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_EN[n // 100]} hundred" + (f" {_en(n % 100)}" if n % 100 else "")
    for size, name in ((10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= size:
            return f"{_en(n // size)} {name}" + (f" {_en(n % size)}" if n % size else "")
    raise AssertionError


def in_words(n: int, language: str) -> str:
    text = f"{_en(n)} Vietnamese dong" if language == "en" else f"{_vi(n)} đồng"
    return text[0].upper() + text[1:]
