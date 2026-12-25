"""Horodatage des mots affichés d'une réplique (faster-whisper CPU + alignement difflib).

Alignement en deux temps (rapport §3.6) :
  (a) mots reconnus par Whisper ↔ sous-tokens de ``say`` (texte prononcé) :
      ``equal`` → intervalle copié ; ``replace`` → union des intervalles reconnus répartie
      au prorata des caractères (Whisper écrit souvent « 225 » pour « deux cent vingt-cinq ») ;
      sous-tokens non reconnus → interpolés dans le trou entre voisins horodatés ;
  (b) sous-tokens de ``say`` ↔ sous-tokens de ``text`` (texte affiché) : chaque mot
      affiché reçoit l'intervalle couvrant ses mots prononcés correspondants
      (« 225 » ↔ « deux cent vingt-cinq »).
Repli : répartition de la durée au prorata du nombre de caractères.

Deux niveaux de tokens :
  - mots *affichés* : découpage sur les espaces ordinaires, ponctuation attachée
    (« Vénus, »). La ponctuation isolée de la typographie française (« vrai ? ») est
    rattachée au mot précédent avec une espace insécable ; les espaces insécables
    (U+00A0, U+202F) ne coupent pas un mot ;
  - *sous-tokens* normalisés (minuscules, sans accents, coupés sur tout ce qui n'est pas
    alphanumérique : « vingt-cinq » → vingt, cinq ; « l'année » → l, annee).
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from .normalize import to_spoken

_LOG = logging.getLogger(__name__)

DEFAULT_MODEL = "small"
MIN_WORD_S = 0.04          # durée minimale d'un mot après mise en ordre
_MODELS: dict[str, Any] = {}
LAST_STATS: dict[str, float] = {}   # diagnostic : durée du dernier appel whisper, etc.

_SPLIT_DISPLAY = re.compile(r"[ \t\r\n]+")           # PAS les espaces insécables
_NON_ALNUM = re.compile(r"[^0-9a-z]+")
_OPENING = set("«“‘([{¿¡")                             # ponctuation ouvrante → mot suivant
_LIGATURES =str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ß": "ss"})


# ---------------------------------------------------------------------------
# Tokenisation (pure)
# ---------------------------------------------------------------------------

def norm_subtokens(s: str) -> list[str]:
    """Normalise : minuscules, sans accents ni ponctuation ; coupe sur tirets/apostrophes."""
    s = s.translate(_LIGATURES)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return [t for t in _NON_ALNUM.split(s) if t]


def display_words(text: str) -> list[str]:
    """Mots affichés, ponctuation attachée.

    Un token sans caractère alphanumérique (« ? », « ! », « : », « — », « » ») est
    rattaché au mot précédent par une espace insécable ; s'il est ouvrant (« « », « ( »)
    ou en tête de réplique, il est rattaché au mot suivant.
    """
    raw = [t for t in _SPLIT_DISPLAY.split(text.strip()) if t]
    out: list[str] = []
    pending = ""
    for tok in raw:
        if not norm_subtokens(tok):
            if out and not (tok[-1] in _OPENING):
                out[-1] = f"{out[-1]} {tok}"
            else:
                pending = f"{pending}{tok} "
            continue
        out.append(pending + tok)
        pending = ""
    if pending and not out:                 # texte uniquement fait de ponctuation
        out.append(pending.strip(" "))
    return out


def _subtokens_of(words: list[str]) -> tuple[list[str], list[int]]:
    """Aplati les sous-tokens d'une liste de mots ; renvoie (sous-tokens, index du mot)."""
    toks: list[str] = []
    owner: list[int] = []
    for i, w in enumerate(words):
        for t in norm_subtokens(w):
            toks.append(t)
            owner.append(i)
    return toks, owner


# ---------------------------------------------------------------------------
# Alignement (pur)
# ---------------------------------------------------------------------------

Interval = tuple[float, float]


def _spread(span: Interval, weights: list[int]) -> list[Interval]:
    """Découpe ``span`` en intervalles consécutifs proportionnels à ``weights``."""
    s, e = span
    total = float(sum(max(1, w) for w in weights)) or 1.0
    out: list[Interval] = []
    t = s
    for w in weights:
        d = (e - s) * max(1, w) / total
        out.append((t, t + d))
        t += d
    if out:
        out[-1] = (out[-1][0], e)
    return out


def _fill_gaps(iv: list[Interval | None], weights: list[int], duration: float) -> list[Interval]:
    """Interpole les intervalles manquants entre voisins connus (prorata des caractères)."""
    n = len(iv)
    out: list[Interval | None] = list(iv)
    i = 0
    while i < n:
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < n and out[j] is None:
            j += 1
        lo = out[i - 1][1] if i > 0 and out[i - 1] is not None else 0.0
        hi = out[j][0] if j < n and out[j] is not None else duration
        if hi < lo:
            hi = lo
        for k, sp in enumerate(_spread((lo, hi), weights[i:j])):
            out[i + k] = sp
        i = j
    return [x if x is not None else (0.0, 0.0) for x in out]


def align_tokens(
    src: list[str], src_iv: list[Interval], dst: list[str], duration: float
) -> list[Interval]:
    """Transfère les intervalles de la séquence ``src`` vers la séquence ``dst`` (difflib).

    equal → copie un à un ; replace → union des intervalles source répartie sur la
    destination au prorata des caractères ; delete (dst sans équivalent) → interpolé ;
    insert (src sans équivalent) → ignoré.
    """
    res: list[Interval | None] = [None] * len(dst)
    sm = SequenceMatcher(None, src, dst, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                res[j1 + k] = src_iv[i1 + k]
        elif tag == "replace":
            span = (min(x[0] for x in src_iv[i1:i2]), max(x[1] for x in src_iv[i1:i2]))
            for k, sp in enumerate(_spread(span, [len(t) for t in dst[j1:j2]])):
                res[j1 + k] = sp
        # "delete" (src seul) : ignoré ; "insert" (dst seul) : laissé à None
    return _fill_gaps(res, [len(t) for t in dst], duration)


def make_monotonic(iv: list[Interval], duration: float, min_dur: float = MIN_WORD_S) -> list[Interval]:
    """Intervalles croissants, sans chevauchement, dans [0, duration], durée ≥ ``min_dur`` si possible."""
    n = len(iv)
    if n == 0:
        return []
    duration = max(duration, 1e-3)
    min_dur = min(min_dur, duration / n)
    out: list[list[float]] = []
    prev_end = 0.0
    for k, (s, e) in enumerate(iv):
        s = max(min(s, duration), prev_end)
        # on laisse assez de place pour les mots restants
        latest_start = duration - (n - k) * min_dur
        s = min(s, max(latest_start, prev_end))
        e = max(min(e, duration), s + min_dur)
        out.append([s, e])
        prev_end = e
    # dépassement éventuel en fin : on comprime la queue
    if out[-1][1] > duration + 1e-9:
        out[-1][1] = duration
        for k in range(n - 1, 0, -1):
            if out[k][0] > out[k][1] - min_dur:
                out[k][0] = max(out[k][1] - min_dur, 0.0)
            if out[k - 1][1] > out[k][0]:
                out[k - 1][1] = out[k][0]
    return [(round(s, 3), round(e, 3)) for s, e in out]


def proportional_words(text: str, duration: float, say: str | None = None) -> list[dict]:
    """Repli : la durée est répartie au prorata des caractères.

    Si ``say`` est fourni, la répartition se fait sur les mots *prononcés* puis passe par
    l'étape (b) : « 225 » reçoit la durée de « deux cent vingt-cinq », pas celle de 3 chiffres.
    """
    words = display_words(text)
    if not words:
        return []
    say_toks, _ = _subtokens_of(display_words(say)) if say else ([], [])
    if say_toks:
        say_iv = _spread((0.0, duration), [len(t) for t in say_toks])
        return align_words(
            [{"word": t, "start": s, "end": e} for t, (s, e) in zip(say_toks, say_iv)],
            say or text, text, duration,
        )
    weights = [sum(len(t) for t in norm_subtokens(w)) or 1 for w in words]
    iv = make_monotonic(_spread((0.0, duration), weights), duration)
    return [{"text": w, "start": s, "end": e} for w, (s, e) in zip(words, iv)]


def align_words(recognized: list[dict], say: str, text: str, duration: float) -> list[dict]:
    """Aligne des mots horodatés (``[{word,start,end}]``, ex. Whisper) sur ``text`` via ``say``.

    Fonction pure : c'est le cœur testable de ``word_times``.
    """
    disp = display_words(text)
    if not disp:
        return []
    # sous-tokens reconnus, chacun avec une part de l'intervalle de son mot
    rec_toks: list[str] = []
    rec_iv: list[Interval] = []
    for w in recognized:
        toks = norm_subtokens(str(w.get("word", w.get("text", ""))))
        if not toks:
            continue
        s, e = float(w["start"]), float(w["end"])
        if e < s:
            s, e = e, s
        rec_toks += toks
        rec_iv += _spread((s, e), [len(t) for t in toks])
    say_toks, _ = _subtokens_of(display_words(say or text))
    if not rec_toks or not say_toks:
        return proportional_words(text, duration)
    # (a) reconnu → prononcé
    say_iv = align_tokens(rec_toks, rec_iv, say_toks, duration)
    # (b) prononcé → affiché
    txt_toks, owner = _subtokens_of(disp)
    if not txt_toks:
        return proportional_words(text, duration)
    txt_iv = align_tokens(say_toks, say_iv, txt_toks, duration)
    word_iv: list[Interval] = []
    for i in range(len(disp)):
        ivs = [txt_iv[k] for k in range(len(txt_toks)) if owner[k] == i]
        word_iv.append((min(x[0] for x in ivs), max(x[1] for x in ivs)))
    word_iv = make_monotonic(word_iv, duration)
    return [{"text": w, "start": s, "end": e} for w, (s, e) in zip(disp, word_iv)]


def match_quality(recognized: list[dict], say: str, lang: str = "fr") -> float:
    """Similarité (0..1), au niveau des caractères, entre la transcription et ``say``.

    La transcription doit avoir été faite SANS prompt : si l'on souffle ``say`` à Whisper, il
    « reconnaît » la phrase attendue même dans du charabia et le score ne veut plus rien dire.
    Comparer des caractères (et non des mots) tolère les homophones (« deux cœurs » / « de cœur »)."""
    heard = " ".join(str(w.get("word", "")).strip() for w in recognized)
    if lang == "fr":
        heard = re.sub(r"\b(\d{1,2}) ?h ?(\d{2})?\b", r"\1 heures \2 ", heard)     # « 2h47 »
    ref = "".join(norm_subtokens(to_spoken(say, lang)))
    readings = [heard] + ([re.sub(r"\b(\d{1,2})([0-5]\d)\b", r"\1:\2", heard)] if lang == "en" else [])     # whisper écrit « 247 » pour « 2:47 »
    recs = ["".join(norm_subtokens(to_spoken(h, lang))) for h in readings]
    return max((SequenceMatcher(None, rec, ref, autojunk=False).ratio() for rec in recs if rec and ref), default=0.0)


# ---------------------------------------------------------------------------
# Whisper (sous-processus CTranslate2, CPU)
# ---------------------------------------------------------------------------

def _get_model(name: str) -> Any:
    if name not in _MODELS:
        from faster_whisper import WhisperModel  # import local : lourd

        t0 = time.perf_counter()
        _MODELS[name] = WhisperModel(name, device="cpu", compute_type="int8")
        LAST_STATS["load_s"] = time.perf_counter() - t0
        _LOG.info("faster-whisper %s chargé en %.1f s", name, LAST_STATS["load_s"])
    return _MODELS[name]


def load_16k(wav: Path) -> np.ndarray:
    """Décode en mono 16 kHz float32 via ffmpeg.

    On n'utilise pas le décodeur interne de faster-whisper (PyAV) : faster-whisper 1.2.1
    appelle ``av.open(..., metadata_errors=...)``, refusé par PyAV 19 installé.
    """
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(wav),
           "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg n'a pas pu décoder {wav} : {res.stderr.decode(errors='replace')[-400:]}")
    return np.frombuffer(res.stdout, dtype="<f4").copy()


def transcribe_words(wav: Path, prompt: str | None = None, model_name: str | None = None, language: str = "fr") -> list[dict]:
    """Mots reconnus par faster-whisper : ``[{word, start, end, probability}]``."""
    name = model_name or os.environ.get("VIDPIPE_WHISPER_MODEL", DEFAULT_MODEL)
    model = _get_model(name)
    t0 = time.perf_counter()
    segments, _info = model.transcribe(
        load_16k(Path(wav)),
        language=language,
        word_timestamps=True,
        beam_size=5,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=prompt,
    )
    words = [
        {"word": w.word, "start": float(w.start), "end": float(w.end), "probability": float(w.probability)}
        for seg in segments
        for w in (seg.words or [])
    ]
    LAST_STATS["transcribe_s"] = time.perf_counter() - t0
    return words


def silences(x: np.ndarray, sr: int = 16000, min_s: float = 0.3, drop_db: float = 32.0) -> list[tuple[float, float]]:
    """Pauses nettes (début, fin) à l'intérieur d'une réplique."""
    h = sr // 100
    n = len(x) // h
    if n < 3:
        return []
    e = 20 * np.log10(np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1)) + 1e-6)
    quiet = np.concatenate([[False], e < np.percentile(e, 95) - drop_db, [False]])
    edge = np.flatnonzero(np.diff(quiet.astype(int)))
    return [(a / 100, b / 100) for a, b in zip(edge[::2], edge[1::2]) if (b - a) / 100 >= min_s and a > 0 and b < n]


def snap_to_silences(words: list[dict], pauses: list[tuple[float, float]]) -> list[dict]:
    """whisper écrase parfois le mot d'avant une pause et étire le suivant par-dessus : la frontière revient sur la pause."""
    out = [dict(w) for w in words]
    for a, b in pauses:
        for w, nxt in zip(out, out[1:]):
            if w["text"][-1:] in ".,!?…:;" and w["start"] < a and w["end"] < a - .1 and nxt["start"] < a and nxt["end"] > b:
                w["end"], nxt["start"] = round(a, 3), round(b, 3)
    return out


def word_times(wav: Path, say: str, text: str, language: str = "fr") -> list[dict]:
    """``[{text, start, end}]`` pour les mots de ``text``, relatifs au début de la réplique."""
    info = sf.info(str(wav))
    duration = info.frames / info.samplerate
    try:
        # 1er passage SANS prompt : juge honnêtement si la voix a bien dit le texte.
        q = match_quality(transcribe_words(Path(wav), language=language), say, language)
        LAST_STATS["match"] = q
        if q < 0.5:
            _LOG.warning("Transcription trop éloignée de say (%.2f) : repli proportionnel", q)
            return proportional_words(text, duration, say)
        # 2e passage AVEC prompt : oriente l'orthographe vers `say`, pour l'alignement seulement.
        rec = transcribe_words(Path(wav), prompt=say, language=language)
        return snap_to_silences(align_words(rec, say, text, duration), silences(load_16k(Path(wav))))
    except Exception as exc:  # noqa: BLE001 — tout échec → repli
        _LOG.warning("faster-whisper indisponible (%s) : repli proportionnel", exc)
        return proportional_words(text, duration, say)
