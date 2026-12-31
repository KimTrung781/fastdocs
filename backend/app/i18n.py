"""What the app says, in Vietnamese or English.

In the code every text is in English; vi.py has the Vietnamese for each of them (a test sees to it that none is missing).
This is only about the app itself. What is made for customers, a quotation for example, has its own language.
"""
import json
import logging
from typing import Literal

from .db import DATA_DIR
from .vi import VI

log = logging.getLogger("fastdocs.i18n")

Language = Literal["vi", "en"]
SETTINGS = DATA_DIR / "settings.json"  # electron/main.js reads it too, for its own windows
_ENGLISH_OF = {vietnamese: english for english, vietnamese in VI.items()}
_chosen: Language | None = None


def language() -> Language:
    global _chosen
    if _chosen is None:
        try:
            _chosen = "en" if json.loads(SETTINGS.read_text(encoding="utf-8"))["language"] == "en" else "vi"
        except (OSError, ValueError, KeyError, TypeError):  # nobody has chosen yet
            _chosen = "vi"
    return _chosen


def use(language: Language) -> None:
    global _chosen
    _chosen = language
    try:
        SETTINGS.write_text(json.dumps({"language": language}), encoding="utf-8")
    except OSError:  # a full disk, say: then it only holds until the app is closed
        log.warning("The choice of language could not be saved", exc_info=True)


def tr(text: str, **values) -> str:
    """This text in the chosen language, with the values put in where it says {name}."""
    found = VI.get(text, text) if language() == "vi" else text
    return found.format(**values) if values else found


def tr_saved(text: str) -> str:
    """The same for a message that was saved in the database, maybe while the app spoke the other language."""
    return tr(_ENGLISH_OF.get(text, text))
