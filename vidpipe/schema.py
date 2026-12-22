"""Modèles Pydantic du scénario (script.yaml) et validation contre le catalogue.

Principe : aucune coordonnée ni horodatage absolu dans le scénario. Uniquement des
identifiants du catalogue, des repères nommés, des cadrages prédéfinis et des ancrages
relatifs (`at: start | end | line:N | <secondes>`).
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

_AT_RE = re.compile(r"^(start|end|line:\d+|\d+(\.\d+)?)$")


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
            raise ValueError(f"ancrage 'at' invalide : {v!r} (attendu start|end|line:N|secondes)")
        return s


class Action(_Anchored):
    actor: str
    anim: str
    look_at: str | None = None


class Sfx(_Anchored):
    id: str


class Overlay(_Strict):
    text: str = Field(max_length=40)
    style: Literal["hook", "label"] = "hook"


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
    lines: list[Line] = []
    duration: float | None = Field(default=None, gt=0, le=15)  # obligatoire si plan muet
    pad_before: float = Field(default=0.15, ge=0, le=3)
    pad_after: float = Field(default=0.25, ge=0, le=3)

    @model_validator(mode="after")
    def _silent_needs_duration(self) -> "Shot":
        if not self.lines and self.duration is None:
            raise ValueError(f"plan {self.id} : plan muet sans 'duration'")
        n = len(self.lines)
        for a in [*self.actions, *self.sfx]:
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
    language: Literal["fr"] = "fr"
    target_duration: float | None = None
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
        for s in self.shots:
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
    errors: list[str] = []
    chars = catalog.get("characters", {})
    voices = catalog.get("voices", {})
    sets = catalog.get("sets", {})
    anims = catalog.get("animations", {})
    sfx = catalog.get("sfx", {})
    music = catalog.get("music", {})

    def check_set(set_id: str, where: str) -> None:
        if set_id not in sets:
            errors.append(f"{where} : décor inconnu '{set_id}' (connus : {sorted(sets)})")

    check_set(script.set, "set")
    for c in script.cast:
        if c.character not in chars:
            errors.append(f"cast {c.id} : personnage inconnu '{c.character}' (connus : {sorted(chars)})")
            continue
        voice = c.voice or chars[c.character].get("default_voice")
        if voice and voice not in voices:
            errors.append(f"cast {c.id} : voix inconnue '{voice}' (connues : {sorted(voices)})")
        if c.voice is None and voice is None and any(l.actor == c.id for s in script.shots for l in s.lines):
            errors.append(f"cast {c.id} : parle mais n'a pas de voix")
    if script.meta.music and script.meta.music.id not in music:
        errors.append(f"musique inconnue '{script.meta.music.id}' (connues : {sorted(music)})")
    for s in script.shots:
        set_id = s.set or script.set
        if s.set:
            check_set(s.set, f"plan {s.id}")
        marks = sets.get(set_id, {}).get("marks", [])
        for who, m in s.place.items():
            if who not in {c.id for c in script.cast} or m not in marks:
                errors.append(f"plan {s.id} : place {who}→{m} inconnue (repères : {list(marks)})")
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
