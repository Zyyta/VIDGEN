"""Texte affiché → texte prononçable par le TTS (nombres, unités, symboles, sigles)."""
from __future__ import annotations

import re

from num2words import num2words

# Sigles et abréviations courantes (à enrichir au fil des vidéos).
LEXICON: dict[str, str] = {
    "km/h": "kilomètres heure",
    "km": "kilomètres",
    "kg": "kilos",
    "°C": "degrés",
    "%": "pour cent",
    "NASA": "Nasa",
    "CO2": "CO deux",
    "ADN": "A D N",
    "etc.": "et cetera",
    "vs": "contre",
    "&": "et",
    "+": "plus",
}

# Nombre éventuellement suivi d'une unité collée ou espacée.
_NUM_RE = re.compile(r"(?<![\w])(\d{1,3}(?:[   ]\d{3})+|\d+)(?:[,.](\d+))?")
_ORD_RE = re.compile(r"\b(\d+)(er|ère|e|ème)\b")


def _say_number(int_part: str, dec_part: str | None) -> str:
    n = int(re.sub(r"[   ]", "", int_part))
    words = num2words(n, lang="fr")
    if dec_part:
        # « 3,5 » → « trois virgule cinq » ; « 0,05 » → « zéro virgule zéro cinq »
        lead = len(dec_part) - len(dec_part.lstrip("0"))
        rest = dec_part.lstrip("0")
        dec_words = " ".join(["zéro"] * lead + ([num2words(int(rest), lang="fr")] if rest else []))
        words += " virgule " + dec_words
    return words


# --- anglais -------------------------------------------------------------------------------------------------
LEXICON_EN: dict[str, str] = {
    "km/h": "kilometers per hour", "mph": "miles per hour", "km": "kilometers", "kg": "kilos", "lbs": "pounds",
    "°C": "degrees Celsius", "°F": "degrees Fahrenheit", "°": "degrees", "%": "percent", "CO2": "C O two", "DNA": "D N A",
    "etc.": "et cetera", "vs.": "versus", "vs": "versus", "&": "and", "+": "plus",
}
_NUM_EN = re.compile(r"(?<![\w])(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?")


def _lexicon(s: str, lexicon: dict[str, str]) -> str:
    for k in sorted(lexicon, key=len, reverse=True):
        if re.match(r"\w", k):
            s = re.sub(rf"(?<!\w){re.escape(k)}(?![\w])", lexicon[k], s)
        else:
            s = s.replace(k, f" {lexicon[k]} ")
    return s


def _hour_en(m: re.Match) -> str:
    h, mn = int(m[1]), int(m[2])
    return num2words(h) + (" o'clock" if mn == 0 and not m[3] else "" if mn == 0 else " oh " + num2words(mn) if mn < 10 else " " + num2words(mn))


def _number_en(m: re.Match) -> str:
    n = int(m[1].replace(",", ""))
    if m[2]:
        return num2words(n) + " point " + " ".join(num2words(int(d)) for d in m[2])
    year = "," not in m[1] and len(m[1]) == 4 and 1100 <= n <= 2099          # « 2014 » → « twenty fourteen »
    return num2words(n, to="year") if year else num2words(n)


def _to_spoken_en(s: str) -> str:
    s = re.sub(r"\b(\d{1,2}):(\d{2})\b(?=(\s*[ap]\.?m\b)?)", _hour_en, s, flags=re.I)
    s = re.sub(r"\$(\d[\d,]*)(?:\.(\d{2}))?", lambda m: f"{m[1]} dollar{'s' if m[1] != '1' else ''}" + (f" and {int(m[2])} cents" if m[2] and int(m[2]) else ""), s)
    s = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: num2words(int(m[1]), to="ordinal"), s)
    s = _NUM_EN.sub(_number_en, _lexicon(s, LEXICON_EN))
    s = s.replace(">", " more than ").replace("<", " less than ")
    return re.sub(r"\s+", " ", s).strip()


def to_spoken(text: str, lang: str = "fr") -> str:
    """Convertit le texte affiché en texte prononcé. Idempotent sur un texte déjà en lettres."""
    if lang == "en":
        return _to_spoken_en(text)
    s = text
    s = _ORD_RE.sub(lambda m: "premier" if m.group(1) == "1" and m.group(2) == "er"
                    else ("première" if m.group(1) == "1" else num2words(int(m.group(1)), lang="fr", to="ordinal")), s)
    for k in sorted(LEXICON, key=len, reverse=True):
        if re.match(r"\w", k):
            s = re.sub(rf"(?<!\w){re.escape(k)}(?![\w])", LEXICON[k], s)
        else:
            s = s.replace(k, f" {LEXICON[k]} ")
    s = _NUM_RE.sub(lambda m: _say_number(m.group(1), m.group(2)), s)
    s = s.replace(">", " plus que ").replace("<", " moins que ")
    return re.sub(r"\s+", " ", s).strip()
