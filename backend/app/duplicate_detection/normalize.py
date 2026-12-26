"""Normalisation of German names, addresses and contact data for comparison only.

The results are never stored or shown. They are lossy on purpose: "Müller", "MUELLER" and
"Mueller" become the same string.
"""

import re
import unicodedata
from typing import Any

# Texts people type into mandatory fields when they do not know the value.
PLACEHOLDERS: tuple[str, ...] = (
    "unbekannt",
    "keine angabe",
    "k.a.",
    "n/a",
    "xxx",
    "test",
    "dummy",
    "-",
)

_TRANSCRIPTION = str.maketrans(
    {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "ß": "ss",
        "æ": "ae",
        "œ": "oe",
        "ø": "oe",
        "ı": "i",
        "ł": "l",
        "đ": "d",
    }
)
_NOT_ALPHANUMERIC = re.compile(r"[^0-9a-z]+")

# Longest first, so that "gmbh co kg" wins over "kg". Written in normalised form.
_LEGAL_FORMS: tuple[tuple[str, str], ...] = (
    ("gesellschaft mit beschraenkter haftung", "gmbh"),
    ("gesellschaft buergerlichen rechts", "gbr"),
    ("kommanditgesellschaft", "kg"),
    ("offene handelsgesellschaft", "ohg"),
    ("eingetragene genossenschaft", "eg"),
    ("eingetragener verein", "ev"),
    ("aktiengesellschaft", "ag"),
    ("ug haftungsbeschraenkt co kg", "ug co kg"),
    ("ug haftungsbeschraenkt", "ug"),
    ("gmbh und co kgaa", "gmbh co kgaa"),
    ("gmbh co kgaa", "gmbh co kgaa"),
    ("gmbh und co kg", "gmbh co kg"),
    ("gmbh co kg", "gmbh co kg"),
    ("ag und co kg", "ag co kg"),
    ("ag co kg", "ag co kg"),
    ("ug co kg", "ug co kg"),
    ("ggmbh", "ggmbh"),
    ("gmbh", "gmbh"),
    ("mbh", "gmbh"),
    ("kgaa", "kgaa"),
    ("ohg", "ohg"),
    ("gbr", "gbr"),
    ("e kfm", "ek"),
    ("e kfr", "ek"),
    ("e k", "ek"),
    ("ek", "ek"),
    ("e v", "ev"),
    ("ev", "ev"),
    ("e g", "eg"),
    ("eg", "eg"),
    ("ag", "ag"),
    ("kg", "kg"),
    ("ug", "ug"),
    ("se", "se"),
)

_STREET_SUFFIXES = (
    "strasse", "allee", "platz", "ring", "gasse", "damm", "ufer", "stieg", "steig", "chaussee",
    "promenade", "markt", "weg",
)  # fmt: skip
_STREET_WITH_NUMBER = re.compile(r"(.*[^\d\s].*?)\s+(\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+\s*[a-zA-Z]?)?)")


def fold(value: str) -> str:
    """Casefold, transcribe umlauts and ß, drop all other diacritics."""
    composed = unicodedata.normalize("NFC", value).casefold().translate(_TRANSCRIPTION)
    decomposed = unicodedata.normalize("NFKD", composed)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_text(value: Any) -> str:
    """Folded words separated by single spaces; punctuation is removed."""
    return "" if value is None else _NOT_ALPHANUMERIC.sub(" ", fold(str(value))).strip()


_PLACEHOLDER_KEYS = frozenset(str(p).strip().casefold() for p in PLACEHOLDERS)


def is_placeholder(value: Any) -> bool:
    return value is not None and str(value).strip().casefold() in _PLACEHOLDER_KEYS


# "G.m.b.H.", "e. V.", "K.G."
_DOTTED_LETTERS = re.compile(r"(?<!\w)(?:[^\W\d_]\.\s*){2,}")


def split_legal_form(name: Any) -> tuple[str, str]:
    """("Müller Bau GmbH & Co. KG") -> ("mueller bau", "gmbh co kg"); the form may be ""."""
    joined = _DOTTED_LETTERS.sub(
        lambda m: re.sub(r"[.\s]", "", m.group()) + " ", "" if name is None else str(name)
    )
    text = normalize_text(joined)
    for written, canonical in _LEGAL_FORMS:
        if text.endswith(f" {written}"):
            return text[: -len(written) - 1].rstrip(), canonical
    return text, ""


def normalize_street(value: Any) -> str:
    """ "Haupt-Str.", "Hauptstr." and "Hauptstraße" -> "hauptstrasse"."""
    words = [
        re.sub(r"str$", "strasse", re.sub(r"pl$", "platz", word)) for word in normalize_text(value).split()
    ]
    joined: list[str] = []
    for word in words:
        # "Haupt Straße" and "Hauptstraße" are the same street.
        if word in _STREET_SUFFIXES and joined:
            joined[-1] += word
        else:
            joined.append(word)
    return " ".join(joined)


def split_street_type(street: str) -> tuple[str, str]:
    """("bergstrasse") -> ("berg", "strasse"). The type is "" when the ending is unknown."""
    for suffix in _STREET_SUFFIXES:
        if street.endswith(suffix) and len(street) > len(suffix):
            return street[: -len(suffix)].rstrip(), suffix
    return street, ""


def normalize_house_number(value: Any) -> str:
    return "" if value is None else re.sub(r"\s+", "", fold(str(value))).lstrip("0").rstrip(".")


def normalize_address(street: Any, house_number: Any) -> tuple[str, str]:
    """Normalised street and house number; a number typed into the street field is split off."""
    house = normalize_house_number(house_number)
    text = "" if street is None else str(street).strip()
    if not house and (match := _STREET_WITH_NUMBER.fullmatch(text)):
        text, house = match.group(1), normalize_house_number(match.group(2))
    return normalize_street(text), house


def normalize_postal_code(value: Any) -> str:
    """ "D-20095" and "20095" are equal; leading zeros are significant."""
    text = "" if value is None else re.sub(r"\s+", "", fold(str(value)))
    return re.sub(r"^d-?(?=\d)", "", text)


def normalize_email(value: Any) -> str:
    text = "" if value is None else str(value).strip().casefold()
    return text if "@" in text.strip("@") else ""


def normalize_phone(value: Any) -> str:
    """National digits: "+49 (0)40 12 34-56", "0049 40 123456" and "040/123456" are equal."""
    if value is None:
        return ""
    text = str(value).replace("(0)", "").strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        digits = f"00{digits}"
    if digits.startswith("0049"):
        digits = f"0{digits[4:].lstrip('0')}"
    # Extensions and fragments such as "0" or "112" do not identify anybody.
    return digits if len(digits) >= 6 else ""


def cologne_phonetics(value: Any) -> str:
    """Kölner Phonetik (Postel 1969): similar sounding German words get the same digits."""
    return " ".join(filter(None, (_cologne_word(w) for w in normalize_text(value).split())))


def _cologne_word(word: str) -> str:
    letters = "".join(c for c in word if c.isalpha())
    codes: list[str] = []
    for i, char in enumerate(letters):
        before = letters[i - 1] if i else ""
        after = letters[i + 1] if i + 1 < len(letters) else ""
        codes.append(_cologne_code(char, before, after))
    raw = "".join(codes)
    collapsed = "".join(c for i, c in enumerate(raw) if i == 0 or c != raw[i - 1])
    return collapsed[:1] + collapsed[1:].replace("0", "")


def _cologne_code(char: str, before: str, after: str) -> str:
    match char:
        case "a" | "e" | "i" | "j" | "o" | "u" | "y":
            return "0"
        case "h":
            return ""
        case "b":
            return "1"
        case "p":
            return "3" if after == "h" else "1"
        case "d" | "t":
            return "8" if after and after in "csz" else "2"
        case "f" | "v" | "w":
            return "3"
        case "g" | "k" | "q":
            return "4"
        case "x":
            return "8" if before and before in "ckq" else "48"
        case "l":
            return "5"
        case "m" | "n":
            return "6"
        case "r":
            return "7"
        case "c":
            hard = "ahkloqrux" if not before else "ahkoqux"
            return "4" if after and after in hard and before not in ("s", "z") else "8"
        case _:  # s, z
            return "8"
