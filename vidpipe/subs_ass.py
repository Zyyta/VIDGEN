"""Sous-titres ASS « TikTok » (mot par mot) et textes d'accroche des plans.

- Résolution de script (PlayResX/Y) = résolution de la timeline : toutes les tailles
  ci-dessous sont des fractions de la hauteur H (8 px de contour à H = 1920).
- Police : « Montserrat ExtraBold » (statique, assets/fonts) ; le fichier variable
  ``Montserrat[wght].ttf`` n'est PAS utilisable par libass (instance par défaut seule),
  vérifié avec ``ffmpeg -loglevel debug`` (ligne ``fontselect``).
- Groupes de ``captions.words_per_screen`` mots, coupés aussi sur la ponctuation forte,
  les longues pauses et une longueur maximale. Un évènement Dialogue par mot actif,
  qui contient tout le groupe : mot actif jaune et agrandi (110 %), mots d'``emphasis``
  en rose quand ils ne sont pas actifs. Le premier évènement d'un groupe porte l'effet
  « pop » (80 → 100 % en 80 ms).
- Style ``cutscene`` (moteur ia) : la réplique entière d'un coup, sans animation, jaune à contour
  noir, centrée en bas comme dans un jeu vidéo ; ``emphasis`` et ``words_per_screen`` n'ont pas d'effet.
- Overlays de plans (``style: hook``) : gros texte noir dans un encadré blanc
  (BorderStyle 3) centré à 18 % de la hauteur, pendant tout le plan.
"""

from __future__ import annotations

import logging
import re
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

from vidpipe.words import display_words, norm_subtokens

_LOG = logging.getLogger(__name__)

# Couleurs ASS : &HAABBGGRR
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"
ACTIVE = "&H0000D4FF"     # #FFD400
ACCENT = "&H00A34FFF"     # #FF4FA3
SHADOW = "&H96000000"     # noir, alpha 0x96 (≈ 41 % opaque)
HOOK_TEXT = "&H00141414"

FONT_MAIN = "Montserrat ExtraBold"
FONT_HOOK = "Montserrat Black"

FONT_SCALE = 0.0566       # taille de police / H (≈ 109 px à 1920)
OUTLINE_SCALE = 8 / 1920
SHADOW_SCALE = 3 / 1920
CAPTION_Y_LOW = 0.72      # très gros plan : sous la bouche, qui occupe alors le centre
CAPTION_Y = 0.60          # centre vertical des sous-titres (zone sûre TikTok)
MARGIN_X = 0.10           # marges latérales
HOOK_SCALE = 0.058
HOOK_Y = 0.18
HOOK_PAD_SCALE = 18 / 1920
HOOK_MARGIN_X = 0.08

ACTIVE_SCALE = 110
POP_FROM = 80
POP_MS = 80
HOLD_S = 0.30             # maintien du dernier groupe d'une réplique après son dernier mot
BRIDGE_S = 0.60           # pause plus courte entre groupes → pas de trou à l'écran
BREAK_GAP_S = 0.60        # pause entre deux mots plus longue → nouveau groupe
MAX_GROUP_CHARS = 22

STRONG_PUNCT = re.compile(r"[.!?…:;]+[»”\")\]\u00a0]*$")


# ---------------------------------------------------------------------------
# Utilitaires purs
# ---------------------------------------------------------------------------

def ass_time(cs: int) -> str:
    """Centisecondes → ``H:MM:SS.cc``."""
    cs = max(0, int(cs))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def to_cs(t: float) -> int:
    return int(round(float(t) * 100))


def ass_escape(text: str) -> str:
    """Échappe un texte pour un champ Text ASS (libass).

    - ``\\`` → ``\\`` + U+2060 (gluon invisible) : ``\\n``, ``\\N``, ``\\h`` restent littéraux ;
    - ``{`` / ``}`` → ``\\{`` / ``\\}`` (échappement libass, pas de bloc de surcharge) ;
    - retours à la ligne → espace ; espaces insécables → ``\\h`` (pas de coupure).
    """
    text = re.sub(r"[\r\n]+", " ", text)
    text = text.replace("\\", "\\\u2060")
    text = text.replace("{", "\\{").replace("}", "\\}")
    return text.replace("\u00a0", "\\h").replace("\u202f", "\\h")


def rgb_hex_to_ass(hex_color: str, alpha: int = 0) -> str:
    """``#RRGGBB`` → ``&HAABBGGRR``."""
    h = hex_color.lstrip("#").upper()
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}"


@dataclass
class Word:
    text: str
    start: float          # absolu (s)
    end: float
    emph: bool = False


@dataclass
class Group:
    words: list[Word] = field(default_factory=list)
    low: bool = False               # sous-titre abaissé (très gros plan)
    limit: float | None = None      # fin du plan : le sous-titre ne déborde pas sur le suivant

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def emphasis_mask(words: list[str], phrases: list[str]) -> list[bool]:
    """Mots couverts par une des expressions d'``emphasis`` (comparaison normalisée,
    expressions de plusieurs mots acceptées : « 1 jour »)."""
    toks: list[str] = []
    owner: list[int] = []
    for i, w in enumerate(words):
        for t in norm_subtokens(w):
            toks.append(t)
            owner.append(i)
    mask = [False] * len(words)
    for ph in phrases or []:
        pt = norm_subtokens(str(ph))
        if not pt:
            continue
        for k in range(len(toks) - len(pt) + 1):
            if toks[k:k + len(pt)] == pt:
                for j in range(k, k + len(pt)):
                    mask[owner[j]] = True
    return mask


def group_words(words: list[Word], per_screen: int, max_chars: int = MAX_GROUP_CHARS) -> list[Group]:
    """Groupes d'au plus ``per_screen`` mots ; coupe après ponctuation forte,
    avant une longue pause et si le groupe dépasserait ``max_chars`` caractères."""
    per_screen = max(1, int(per_screen))
    groups: list[Group] = []
    cur = Group()
    for w in words:
        if cur.words:
            chars = sum(len(x.text) + 1 for x in cur.words) + len(w.text)
            gap = w.start - cur.words[-1].end
            # on ne coupe pas une expression d'emphase (« 1 jour ») : un mot de plus toléré
            keep_emph = w.emph and cur.words[-1].emph and len(cur.words) <= per_screen
            full = len(cur.words) >= per_screen and not keep_emph
            if full or chars > max_chars or gap > BREAK_GAP_S:
                groups.append(cur)
                cur = Group()
        cur.words.append(w)
        if STRONG_PUNCT.search(w.text):
            groups.append(cur)
            cur = Group()
    if cur.words:
        groups.append(cur)
    return groups


def ass_color(style_color: str) -> str:
    """Couleur de style ``&HAABBGGRR`` → couleur de balise ``&HBBGGRR&``."""
    return f"&H{style_color[-6:]}&"


# Thème « dossier » (univers interrogatoire) : machine à écrire sur bande sombre, titre d'affaire, tampon rouge
DOSSIER_Y = 0.745              # sous le menton : les visages occupent le centre
CREAM, INK, YELLOW, RED = "&H00D6F3FF", "&H000D1117", "&H003CC2FF", "&H003F30E8"


def _anton_width(text: str, size: float) -> float:
    from PIL import ImageFont

    from vidpipe.catalog import ROOT
    f = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "Anton.ttf"), 200)
    a, d = f.getmetrics()
    return f.getlength(text) * size / (a + d)          # libass : taille = hauteur montante + descendante


# Thème « cutscene » (moteur ia) : sous-titre de jeu vidéo, une réplique à la fois
CUT_YELLOW = "&H0000F2FF"      # #FFF200
CUT_BASELINE = 0.94            # ligne de base de la dernière ligne / H
CUT_CHARS = 38                 # caractères par ligne
CUT_SCALE = 0.060              # taille de police / largeur (38 caractères ≈ 85 % de l'image)
CUT_WIDTH = 0.92               # largeur maximale du texte / W
CUT_ASC, CUT_DESC = 1.109, 0.453      # usWinAscent et usWinDescent de Montserrat ExtraBold (em) : c'est avec eux que libass calcule la taille
CUT_OUTLINE = 0.0050           # contour / largeur


def _montserrat_width(text: str, size: float) -> float:
    from PIL import ImageFont

    from vidpipe.catalog import ROOT
    f = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "Montserrat-ExtraBold.ttf"), 200)
    return f.getlength(text) / 200 * size / (CUT_ASC + CUT_DESC)


def cutscene_events(timeline: dict, W: int, H: int) -> list[str]:
    """Un évènement par réplique, tiré de son texte et non des mots horodatés (whisper peut n'en rendre aucun sur un mot isolé)."""
    size0 = round(CUT_SCALE * W)
    lines = sorted((L for L in timeline.get("lines", []) if L.get("text", "").strip()), key=lambda L: float(L["start"]))
    shot_end = {s["id"]: float(s["end"]) for s in timeline.get("shots", []) if "end" in s}
    out = []
    for i, L in enumerate(lines):
        rows = textwrap.wrap(" ".join(display_words(L["text"])), CUT_CHARS, break_long_words=False, break_on_hyphens=False)
        widest = max(_montserrat_width(r, size0) for r in rows)
        size = min(size0, int(size0 * CUT_WIDTH * W / widest))
        end = min(float(L["end"]) + HOLD_S, shot_end.get(L.get("shot"), float("inf")),
                  float(lines[i + 1]["start"]) if i + 1 < len(lines) else float("inf"))
        s, e = to_cs(L["start"]), to_cs(end)
        y = round(CUT_BASELINE * H + size * CUT_DESC / (CUT_ASC + CUT_DESC))      # \an2 pose le bas de la ligne, sous la ligne de base
        fs = f"\\fs{size}" if size != size0 else ""
        out.append(f"Dialogue: 0,{ass_time(s)},{ass_time(max(e, s + 1))},cutscene,,0,0,0,,{{\\an2\\q2\\pos({W // 2},{y}){fs}}}"
                   + "\\N".join(map(ass_escape, rows)))
    return out


def dossier_overlay(ov: dict, title: str, s: int, e: int, W: int, H: int) -> list[str]:
    """Évènements ASS d'un titre d'affaire (numéro + accroche) ou d'un tampon qui claque sur l'image."""
    text = ass_escape(" ".join(display_words(str(ov["text"]).upper())))
    line = lambda layer, style, tag, txt: f"Dialogue: {layer},{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{{\\an5{tag}}}{txt}"
    if ov.get("style") == "stamp":
        size = round(.082 * H)
        w, h = _anton_width(text, size) / 2 + .030 * W, .040 * H
        size = min(size, round(size * .78 * W / (2 * w)))
        w, b = _anton_width(text, size) / 2 + .030 * W, .0055 * H
        W2, H2 = 2 * (w + b), 2 * (h + b)              # libass centre un dessin sur son étendue, qui doit partir de 0
        rect = lambda m: f"m 0 0 l {W2 - 2 * m:.0f} 0 l {W2 - 2 * m:.0f} {H2 - 2 * m:.0f} l 0 {H2 - 2 * m:.0f}"
        pop = f"\\pos({W // 2},{round(.185 * H)})\\frz7\\fscx190\\fscy190\\alpha&H60&\\t(0,110,\\fscx100\\fscy100\\alpha&H00&)"
        flat = pop + "\\bord0\\shad0\\p1"                # papier crème sous l'encre : lisible même sur la fraise
        return [line(1, "stamp", flat + f"\\1c{ass_color(CREAM)}", rect(0)), line(2, "stamp", flat + f"\\1c{ass_color(RED)}", rect(b)),
                line(3, "stamp", flat + f"\\1c{ass_color(CREAM)}", rect(2 * b)), line(4, "stamp", pop + f"\\bord0\\shad0\\fs{size}", text)]
    number = re.search(r"[Aa]ffaire n° ?\w+", title)
    size = min(round(.088 * H), round(.088 * H * .86 * W / _anton_width(text, .088 * H)))
    out = [line(1, "affaire", f"\\pos({W // 2},{round(.200 * H)})\\fs{size}\\fscx85\\fscy85\\t(0,120,\\fscx100\\fscy100)", text)]
    if number:
        out.append(line(1, "etiquette", f"\\pos({W // 2},{round(.127 * H)})\\frz2", ass_escape(number[0].upper())))
    return out


def _word_tag(color: str, scale: int, pop: bool) -> str:
    c = ass_color(color)
    if pop:
        s0 = round(scale * POP_FROM / 100)
        return (f"{{\\1c{c}\\fscx{s0}\\fscy{s0}"
                f"\\t(0,{POP_MS},\\fscx{scale}\\fscy{scale})}}")
    return f"{{\\1c{c}\\fscx{scale}\\fscy{scale}}}"


def render_group_text(group: Group, active: int, pop: bool, uppercase: bool, dossier: bool = False) -> str:
    """Texte ASS d'un groupe avec le mot ``active`` en surbrillance."""
    parts: list[str] = []
    for i, w in enumerate(group.words):
        txt = w.text.upper() if uppercase else w.text
        if dossier:                    # taille fixe : la bande sombre ne doit pas trembler
            tag = f"{{\\1c{ass_color(YELLOW if i == active or w.emph else CREAM)}}}"
        elif i == active:
            tag = _word_tag(ACTIVE, ACTIVE_SCALE, pop)
        else:
            tag = _word_tag(ACCENT if w.emph else WHITE, 100, pop)
        parts.append(tag + ass_escape(txt))
    return " ".join(parts)


def caption_events(groups: list[Group], pos: tuple[int, int], uppercase: bool, dossier: bool = False) -> list[tuple[int, int, str]]:
    """(début cs, fin cs, texte) pour tous les groupes, triés, sans chevauchement."""
    groups = sorted(groups, key=lambda g: g.start)
    events: list[tuple[int, int, str]] = []
    for gi, g in enumerate(groups):
        y = round(pos[1] * CAPTION_Y_LOW / CAPTION_Y) if g.low and not dossier else pos[1]
        prefix = f"{{\\an5\\pos({pos[0]},{y})}}"
        nxt = groups[gi + 1].start if gi + 1 < len(groups) else None
        g_end = g.end + HOLD_S
        # pause courte → on relie au groupe suivant ; jamais au-delà de son début
        if nxt is not None and (nxt - g.end < BRIDGE_S or nxt < g_end):
            g_end = nxt
        if g.limit is not None:
            g_end = max(min(g_end, g.limit), g.words[-1].start + 0.01)
        bounds = [to_cs(w.start) for w in g.words] + [to_cs(g_end)]
        for i in range(len(g.words)):
            s, e = bounds[i], bounds[i + 1]
            if events and s < events[-1][1]:          # jamais de chevauchement
                s = events[-1][1]
            if e <= s:
                e = s + 1
            events.append((s, e, prefix + render_group_text(g, i, pop=(i == 0), uppercase=uppercase, dossier=dossier)))
    return events


# ---------------------------------------------------------------------------
# Écriture du fichier
# ---------------------------------------------------------------------------

_STYLE_FORMAT = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                 "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                 "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")


def _style(name: str, font: str, size: int, primary: str, outline_col: str, back: str,
           border_style: int, outline: float, shadow: float, ml: int, mr: int) -> str:
    return (f"Style: {name},{font},{size},{primary},{primary},{outline_col},{back},"
            f"0,0,0,0,100,100,0,0,{border_style},{outline:g},{shadow:g},5,{ml},{mr},0,1")


LABEL_SCALE = 0.62            # taille de l'étiquette « label » par rapport à l'accroche
LABEL_BOX = "&H00402018"       # bleu nuit (BGR)


def build_ass(timeline: dict) -> str:
    """Contenu complet du fichier ASS pour une timeline (fonction pure)."""
    W, H = (int(x) for x in timeline.get("resolution", [1080, 1920]))
    cap = timeline.get("captions") or {}
    style = cap.get("style", "tiktok_bold")
    dossier, cutscene = style == "dossier", style == "cutscene"
    if style not in ("tiktok_bold", "dossier", "cutscene"):
        _LOG.warning("Style de sous-titres %r inconnu : tiktok_bold utilisé", style)
    per_screen = int(cap.get("words_per_screen", 3))
    uppercase = bool(cap.get("uppercase", False))

    size = round(FONT_SCALE * H)
    ml = round(MARGIN_X * W)
    hook_ml = round(HOOK_MARGIN_X * W)
    styles = [
        _style("tiktok_bold", FONT_MAIN, size, WHITE, BLACK, SHADOW, 1,
               round(OUTLINE_SCALE * H, 1), round(SHADOW_SCALE * H, 1), ml, ml),
        _style("hook", FONT_HOOK, round(HOOK_SCALE * H), HOOK_TEXT, WHITE, "&H00000000", 3,
               round(HOOK_PAD_SCALE * H, 1), 0, hook_ml, hook_ml),
        # label : étiquette d'information, plus petite, blanc sur fond sombre
        _style("label", FONT_HOOK, round(LABEL_SCALE * HOOK_SCALE * H), WHITE, LABEL_BOX, "&H00000000", 3,
               round(HOOK_PAD_SCALE * H * 0.8, 1), 0, hook_ml, hook_ml),
    ]

    if dossier:
        styles[0] = _style("tiktok_bold", "Special Elite", round(.047 * H), CREAM, INK, "&H00000000", 3, round(.0085 * H, 1), 0, ml, ml)
        styles += [_style("affaire", "Anton", round(.088 * H), CREAM, "&H00080B12", "&H78000000", 1, round(.0048 * H, 1), round(.005 * H, 1), 0, 0),
                   _style("stamp", "Anton", round(.082 * H), RED, "&H00080B12", "&H00000000", 1, round(.0022 * H, 1), 0, 0, 0),
                   _style("etiquette", "Special Elite", round(.031 * H), "&H00141B2B", "&H00B0D9E8", "&H00000000", 3, round(.0075 * H, 1), 0, 0, 0)]

    if cutscene:
        styles.append(_style("cutscene", FONT_MAIN, round(CUT_SCALE * W), CUT_YELLOW, BLACK, SHADOW, 1, round(CUT_OUTLINE * W, 1), 0, 0, 0))

    # Mots de toutes les répliques, en temps absolu
    groups: list[Group] = []
    shot_end = {s.get("id"): float(s["end"]) for s in timeline.get("shots", []) if "end" in s}
    tight = {s.get("id") for s in timeline.get("shots", [])
             if (s.get("camera") or {}).get("shot_type") == "extreme_closeup"}
    for line in [] if cutscene else timeline.get("lines", []):
        t0 = float(line.get("start", 0.0))
        lw = line.get("words") or []
        if not lw:
            _LOG.warning("Réplique %s sans mots horodatés : ignorée dans les sous-titres", line.get("index"))
            continue
        mask = emphasis_mask([w["text"] for w in lw], line.get("emphasis") or [])
        words = [Word(str(w["text"]), t0 + float(w["start"]), t0 + float(w["end"]), m)
                 for w, m in zip(lw, mask)]
        line_groups = group_words(words, per_screen)
        for g in line_groups:
            g.limit = shot_end.get(line.get("shot"))
            g.low = line.get("shot") in tight
        groups += line_groups

    events: list[str] = cutscene_events(timeline, W, H) if cutscene else []
    for s, e, txt in caption_events(groups, (W // 2, round((DOSSIER_Y if dossier else CAPTION_Y) * H)), uppercase, dossier):
        events.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},tiktok_bold,,0,0,0,,{txt}")

    for shot in timeline.get("shots", []):
        ov = shot.get("overlay") or {}
        if not ov.get("text"):
            continue
        ov_style = "label" if ov.get("style") == "label" else "hook"
        s, e = to_cs(shot["start"]), to_cs(shot["end"])
        if e <= s:
            continue
        if dossier and ov.get("style") in ("affaire", "stamp"):
            events += dossier_overlay(ov, timeline.get("title", ""), s, e, W, H)
            continue
        txt = (f"{{\\an5\\pos({W // 2},{round(HOOK_Y * H)})\\fscx85\\fscy85"
               f"\\t(0,120,\\fscx100\\fscy100)}}" + ass_escape(" ".join(display_words(str(ov["text"])))))
        events.append(f"Dialogue: 1,{ass_time(s)},{ass_time(e)},{ov_style},,0,0,0,,{txt}")

    header = [
        "[Script Info]",
        "; Généré par vidpipe.subs_ass",
        "ScriptType: v4.00+",
        f"PlayResX: {W}",
        f"PlayResY: {H}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: None",
        "",
        "[V4+ Styles]",
        _STYLE_FORMAT,
        *styles,
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    return "\n".join(header + events) + "\n"


def write_ass(timeline: dict, out_ass: Path) -> None:
    out_ass = Path(out_ass)
    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(build_ass(timeline), encoding="utf-8")
