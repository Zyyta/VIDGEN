"""Modèles Pydantic du scénario (script.yaml) et validation contre le catalogue.

Principe : aucune coordonnée ni horodatage absolu dans le scénario. Uniquement des
identifiants du catalogue, des repères nommés, des cadrages prédéfinis et des ancrages
relatifs (`at: start | end | line:N | word:<mot> | <secondes>`).
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ShotType = Literal["wide", "medium", "closeup", "extreme_closeup", "two_shot"]
Move = Literal["static", "push_in", "pull_out", "orbit_left", "orbit_right", "pan_left", "pan_right", "shake"]
Angle = Literal["eye", "low", "high"]
Emotion = Literal["neutral", "happy", "excited", "surprised", "proud", "sad", "angry", "scared", "sly", "evil"]
Transition = Literal["cut", "whip", "fade"]

GESTURES = ("rest", "hips", "open", "give", "point", "up", "think", "fear", "shrug", "fists", "wave", "down", "big", "chest")

PLAN_IA_MAX = 4.8     # moteur ia (s) : 81 images à 16 ips au plus par prise ; au-delà, couper le plan en deux

_AT_RE = re.compile(r"^(start|end|line:\d+|word:.+|\d+(\.\d+)?)$")


def find_word(target: str, texts: list[str]) -> int | None:
    """Position dans ``texts`` du premier texte où commence ``target`` (casse, accents et ponctuation ignorés)."""
    from .words import norm_subtokens
    want = norm_subtokens(target)
    toks = [(t, i) for i, x in enumerate(texts) for t in norm_subtokens(x)]
    for k in range(len(toks) - len(want) + 1) if want else ():
        if [t for t, _ in toks[k:k + len(want)]] == want:
            return toks[k][1]
    return None


class _Strict(BaseModel):
    # Refuse les champs inconnus : Claude ne peut pas inventer de clés.
    model_config = ConfigDict(extra="forbid")


class Line(_Strict):
    actor: str
    text: str = Field(min_length=1, max_length=160)
    say: str | None = None
    emotion: Emotion = "neutral"
    emphasis: list[str] = []
    look: str | None = None      # moteur film : acteur regardé, ou « camera »
    gesture: str | None = None   # moteur film : premier geste de la réplique

    @model_validator(mode="after")
    def _emphasis_in_text(self) -> "Line":
        for e in self.emphasis:
            if e not in self.text:
                raise ValueError(f"emphasis '{e}' absent du texte affiché : {self.text!r}")
        return self


class Camera(_Strict):
    shot_type: ShotType
    target: str | list[str]
    move: Move = "static"
    angle: Angle = "eye"
    side: Literal["left", "right"] | None = None

    @property
    def targets(self) -> list[str]:
        return [self.target] if isinstance(self.target, str) else list(self.target)


class _Anchored(_Strict):
    at: str | float = "start"

    @field_validator("at", mode="before")
    @classmethod
    def _check_at(cls, v):
        s = str(v)
        if not _AT_RE.match(s):
            raise ValueError(f"ancrage 'at' invalide : {v!r} (attendu start|end|line:N|word:mot|secondes)")
        return s


class Action(_Anchored):
    actor: str
    anim: str
    look_at: str | None = None


class Sfx(_Anchored):
    id: str


class Prop(_Anchored):
    """Objet montré à l'écran (moteur film) : plan de coupe (`insert`) ou flottant à côté du personnage."""
    id: str
    duration: float = Field(default=1.3, ge=0.4, le=6)
    mode: Literal["insert", "float"] = "insert"


class Overlay(_Strict):
    text: str = Field(max_length=40)
    style: Literal["hook", "label", "affaire", "stamp"] = "hook"


class Gen(_Strict):
    """Consignes du moteur ia pour un plan (les autres moteurs ne les lisent pas)."""
    mode: Literal["silent", "talk", "hold"] = "silent"      # hold : image fixe avec un zoom lent
    image: str = Field(min_length=1, max_length=600)
    motion: str = Field(default="", max_length=200)
    refs: list[str] = Field(default=[], max_length=2)       # personnages dont la planche sert de référence
    plate: str | None = None                                # angle du décor
    from_: str | None = Field(default=None, alias="from")   # part de la dernière image d'un plan précédent
    seed: int | None = None


class Shot(_Strict):
    id: str
    set: str | None = None  # surcharge du décor global (format story)
    present: list[str] | None = None  # personnages visibles dans ce plan (absent = tous)
    place: dict[str, str] = {}   # moteur film : repère d'un personnage pour ce plan
    react: dict[str, Emotion] = {}  # moteur film : réaction muette d'un personnage
    camera: Camera
    transition: Transition = "cut"
    overlay: Overlay | None = None
    actions: list[Action] = []
    sfx: list[Sfx] = []
    props: list[Prop] = []       # moteur film : objets montrés pendant le plan
    gen: Gen | None = None       # moteur ia : image, mouvement et références du plan
    lines: list[Line] = []
    duration: float | None = Field(default=None, gt=0, le=15)  # obligatoire si plan muet
    pad_before: float = Field(default=0.15, ge=0, le=3)
    pad_after: float = Field(default=0.25, ge=0, le=3)

    @model_validator(mode="after")
    def _silent_needs_duration(self) -> "Shot":
        if not self.lines and self.duration is None:
            raise ValueError(f"plan {self.id} : plan muet sans 'duration'")
        n = len(self.lines)
        if self.gen and self.gen.mode == "talk" and n != 1:
            raise ValueError(f"plan {self.id} : gen.mode talk demande exactement une réplique ({n} ici)")
        for a in [*self.actions, *self.sfx, *self.props]:
            if isinstance(a.at, str) and a.at.startswith("word:") and find_word(a.at[5:], [l.text for l in self.lines]) is None:
                raise ValueError(f"plan {self.id} : ancrage {a.at!r} : mot absent des répliques de ce plan")
            if isinstance(a.at, str) and a.at.startswith("line:") and int(a.at[5:]) >= n:
                raise ValueError(f"plan {self.id} : ancrage {a.at} hors limites ({n} répliques)")
        return self


class CastMember(_Strict):
    id: str
    character: str
    voice: str | None = None
    mark: str = "center"


class Music(_Strict):
    id: str
    volume_db: float = -20
    duck: bool = True


class Captions(_Strict):
    style: str = "tiktok_bold"
    words_per_screen: int = Field(default=3, ge=1, le=6)


class Meta(_Strict):
    title: str
    format: Literal["fact", "story"] = "fact"
    language: Literal["fr", "en"] = "fr"        # voix, contrôle, textes dessinés
    target_duration: float | None = None
    style: Literal["2d", "3d", "ia"] | None = None      # rendu habituel de ce scénario ; `--style` l'emporte, 3d par défaut
    fps: int = 30
    resolution: tuple[int, int] = (1080, 1920)
    music: Music | None = None
    captions: Captions = Captions()


class Script(_Strict):
    version: Literal[1] = 1
    meta: Meta
    cast: list[CastMember] = Field(min_length=1)
    set: str
    shots: list[Shot] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_refs(self) -> "Script":
        ids = [c.id for c in self.cast]
        if len(ids) != len(set(ids)):
            raise ValueError("identifiants de cast en double")
        shot_ids = [s.id for s in self.shots]
        if len(shot_ids) != len(set(shot_ids)):
            raise ValueError("identifiants de plan en double")
        known = set(ids)
        for i, s in enumerate(self.shots):
            if self.meta.style == "ia":
                if s.gen is None:
                    raise ValueError(f"plan {s.id} : 'gen' est obligatoire avec le style ia")
                if s.duration and s.duration > PLAN_IA_MAX:
                    raise ValueError(f"plan {s.id} : {s.duration:g} s, {PLAN_IA_MAX} s au plus avec le style ia : couper ce plan en deux")
            if s.gen:
                for r in s.gen.refs:
                    if r not in known:
                        raise ValueError(f"plan {s.id} : gen.refs inconnu '{r}' (connus : {sorted(known)})")
                if s.gen.from_ is not None and s.gen.from_ not in shot_ids[:i]:
                    raise ValueError(f"plan {s.id} : gen.from '{s.gen.from_}' doit être un plan précédent")
            if s.present is not None:
                seen = {*s.camera.targets, *(l.actor for l in s.lines), *(a.actor for a in s.actions)}
                for t in s.present:
                    if t not in known:
                        raise ValueError(f"plan {s.id} : present inconnu '{t}'")
                if hidden := sorted(seen - set(s.present)):
                    raise ValueError(f"plan {s.id} : {hidden} parle, agit ou est filmé mais absent de 'present'")
            for t in s.camera.targets:
                if t not in known:
                    raise ValueError(f"plan {s.id} : cible caméra inconnue '{t}'")
            for l in s.lines:
                if l.actor not in known:
                    raise ValueError(f"plan {s.id} : acteur inconnu '{l.actor}'")
            for a in s.actions:
                if a.actor not in known:
                    raise ValueError(f"plan {s.id} : acteur inconnu '{a.actor}'")
                if a.look_at and a.look_at not in known:
                    raise ValueError(f"plan {s.id} : look_at inconnu '{a.look_at}'")
        return self


def validate_against_catalog(script: Script, catalog: dict) -> list[str]:
    """Renvoie la liste des erreurs de références au catalogue (vide si tout va bien)."""
    from .catalog import voix_pour
    errors: list[str] = []
    chars = catalog.get("characters", {})
    voices = catalog.get("voices", {})
    sets = catalog.get("sets", {})
    anims = catalog.get("animations", {})
    sfx = catalog.get("sfx", {})
    music = catalog.get("music", {})
    props = catalog.get("props", {})
    cast_ids = {c.id for c in script.cast}
    kinds = {chars.get(c.character, {}).get("kind") for c in script.cast}
    film, enquete, ia = "studio" in kinds, "enquete" in kinds, "ia" in kinds
    if ia and (autres := sorted(c.id for c in script.cast if chars.get(c.character, {}).get("kind") not in ("ia", None))):
        errors.append(f"cast : {autres} n'appartiennent pas à l'univers ia : ne pas mélanger les univers")
    if ia and script.meta.style != "ia":
        errors.append("meta.style : ces personnages n'existent que pour le moteur ia, mettre `style: ia`")
    if script.meta.style == "ia" and not ia and kinds != {None}:
        errors.append(f"meta.style ia : aucun personnage de cet univers (possibles : {sorted(k for k, v in chars.items() if v.get('kind') == 'ia')})")

    def check_set(set_id: str, where: str) -> None:
        if set_id not in sets:
            errors.append(f"{where} : décor inconnu '{set_id}' (connus : {sorted(sets)})")
        elif ia != (sets[set_id].get("kind") == "ia"):
            errors.append(f"{where} : le décor '{set_id}' et les personnages ne sont pas du même univers (décors ia : "
                          f"{sorted(k for k, v in sets.items() if v.get('kind') == 'ia')})")
        elif enquete != (sets[set_id].get("engine") == "enquete"):
            errors.append(f"{where} : le décor '{set_id}' et les personnages ne sont pas du même univers (décors d'enquête : "
                          f"{sorted(k for k, v in sets.items() if v.get('engine') == 'enquete')})")
        elif film and not sets[set_id].get("file"):
            ok = sorted(k for k, v in sets.items() if v.get("file"))
            errors.append(f"{where} : le décor '{set_id}' n'existe pas en 3D pour le moteur film (possibles : {ok})")

    check_set(script.set, "set")
    for c in script.cast:
        if c.character not in chars:
            errors.append(f"cast {c.id} : personnage inconnu '{c.character}' (connus : {sorted(chars)})")
            continue
        voice = c.voice or chars[c.character].get("default_voice")
        if voice and voice not in voices:
            errors.append(f"cast {c.id} : voix inconnue '{voice}' (connues : {sorted(voices)})")
        if voice in voices and script.meta.language != "fr" and any(l.actor == c.id for s in script.shots for l in s.lines):
            try:
                voix_pour(catalog, voice, script.meta.language)
            except ValueError as e:
                errors.append(f"cast {c.id} : {e}")
        if c.voice is None and voice is None and any(l.actor == c.id for s in script.shots for l in s.lines):
            errors.append(f"cast {c.id} : parle mais n'a pas de voix")
    if script.meta.music and script.meta.music.id not in music:
        errors.append(f"musique inconnue '{script.meta.music.id}' (connues : {sorted(music)})")
    for s in script.shots:
        set_id = s.set or script.set
        if s.set:
            check_set(s.set, f"plan {s.id}")
        plates = sets.get(set_id, {}).get("plates", [])
        if s.gen and s.gen.plate is not None and s.gen.plate not in plates:
            errors.append(f"plan {s.id} : gen.plate '{s.gen.plate}' absent du décor '{set_id}' (connus : {plates})")
        marks = sets.get(set_id, {}).get("marks", [])
        for who, m in s.place.items():
            if who not in cast_ids or m not in marks:
                errors.append(f"plan {s.id} : place {who}→{m} inconnue (repères : {list(marks)})")
        for who in s.react:
            if who not in cast_ids:
                errors.append(f"plan {s.id} : react : personnage inconnu '{who}' (connus : {sorted(cast_ids)})")
        for l in s.lines:
            if l.gesture is not None and l.gesture not in GESTURES:
                errors.append(f"plan {s.id} : geste inconnu '{l.gesture}' (connus : {', '.join(GESTURES)})")
            if l.look is not None and l.look != "camera" and l.look not in cast_ids:
                errors.append(f"plan {s.id} : look inconnu '{l.look}' (attendu : camera ou {sorted(cast_ids)})")
        for p in s.props:
            if p.id not in props:
                errors.append(f"plan {s.id} : objet inconnu '{p.id}' (connus : {sorted(props)})")
        for a in s.actions:
            if a.anim not in anims:
                errors.append(f"plan {s.id} : animation inconnue '{a.anim}' (connues : {sorted(anims)})")
        for x in s.sfx:
            if x.id not in sfx:
                errors.append(f"plan {s.id} : effet sonore inconnu '{x.id}' (connus : {sorted(sfx)})")
    for c in script.cast:
        marks = sets.get(script.set, {}).get("marks", [])
        if marks and c.mark not in marks:
            errors.append(f"cast {c.id} : repère '{c.mark}' absent du décor '{script.set}' ({marks})")
    return errors
