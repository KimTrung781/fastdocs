import re
import unicodedata

# Word and Excel files are XML, which has no way to hold these (mostly invisible control characters that
# come along when text is copied out of a PDF). Writing one would make the whole export fail.
_NOT_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def nfc(text: str) -> str:
    """One spelling for each Vietnamese letter.

    "ư" can arrive as one character or as "u" plus a mark (some keyboard settings, and names that come from
    a Mac). The two look the same but do not match in a search, so everything typed is stored one way.
    """
    return unicodedata.normalize("NFC", text)


def xml_safe(text: str) -> str:
    return _NOT_XML.sub("", text)


# names Windows keeps for itself, whatever comes after the dot ("con" is also an ordinary Vietnamese word)
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


def file_stem(name: str, fallback: str, longest: int = 120) -> str:
    """A file name (without its ending) that Windows and macOS both accept."""
    cleaned = " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]+', " ", nfc(name)).split())[:longest].strip(" .")
    if _RESERVED.fullmatch(cleaned):
        cleaned = f"_{cleaned}"
    return cleaned or fallback


def found_in(typed: str, *texts: str) -> bool:
    """Is what was typed in the search box somewhere in these texts?

    Many people search without accents, so "dam cuoi" finds "Đám cưới". Someone who does type the accents
    means them: "đám" does not find "đầm".
    """
    needle = " ".join(nfc(typed).split()).casefold()
    if collate_key(needle)[0] == needle:
        return any(needle in " ".join(collate_key(nfc(t))[0].split()) for t in texts)
    return any(needle in " ".join(nfc(t).split()).casefold() for t in texts)


def collate_key(text: str) -> tuple[str, str]:
    """Sort key that puts Vietnamese words where a reader expects them (Đ with D, Ă/Â/Á with A, …).

    Plain code-point order would send "Đám cưới" after "Zoom". Ties between the same letters with and
    without accents are broken by the accented spelling, so the order is still stable.
    """
    folded = text.casefold()
    plain = unicodedata.normalize("NFD", folded.replace("đ", "d"))
    return "".join(ch for ch in plain if not unicodedata.combining(ch)), folded
