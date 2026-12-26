"""Construction de timeline.json : l'audio fixe le temps.

1. Synthèse de chaque réplique (avec cache par empreinte).
2. Durées mesurées → début/fin de chaque réplique et de chaque plan.
3. Ancrages relatifs (start/end/line:N/secondes) → temps absolus et numéros d'image.
4. Lip-sync et horodatage des mots par réplique (avec cache).
"""
from __future__ import annotations

import hashlib
import json
from functools import partial
from pathlib import Path
from typing import Callable

import soundfile as sf

from .catalog import ROOT, voix_pour
from .normalize import to_spoken
from .schema import PLAN_IA_MAX, Script, find_word

GAP_BETWEEN_LINES = 0.12  # silence entre deux répliques d'un même plan (s)


class ScenarioError(ValueError):
    """Le scénario est valide sur le papier mais impossible à minuter (message destiné à l'auteur)."""


def t2f(t: float, fps: int) -> int:
    """Temps (s) → numéro d'image 1-based. Toute conversion passe par ici."""
    return int(round(t * fps)) + 1


def rel(p: Path) -> str:
    """Chemin relatif à la racine du projet, avec des '/'."""
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return Path(p).resolve().as_posix()


def _digest(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _cached(meta_path: Path, key: str) -> dict | None:
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("key") == key:
                return meta
        except json.JSONDecodeError:
            pass
    return None


def _ref_stamp(voice: dict) -> str | None:
    """Empreinte de l'extrait de référence d'une voix Qwen (contenu, et non date : git change les dates)."""
    if voice.get("engine") != "qwen":
        return None
    from .tts import QWEN_REFS, qwen_emotion
    ref = QWEN_REFS / f"{voice['ref']}_{qwen_emotion(voice)}.wav"
    return f"{ref.stem}:{hashlib.sha1(ref.read_bytes()).hexdigest()[:12]}" if ref.exists() else None


def _cached_line(meta_path: Path, key: str, voice: dict) -> dict | None:
    """Audio en cache encore valable. Un cache d'avant l'empreinte de référence est accepté une fois, puis complété."""
    meta = _cached(meta_path, key)
    if meta is None or (ref := _ref_stamp(voice)) is None:
        return meta
    if "ref" not in meta:
        meta["ref"] = ref
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta if meta["ref"] == ref else None


def _shot_props(shot, catalog: dict, start: float, end: float, line_starts: list[float], words: list[dict], fps: int) -> list[dict]:
    """Objets du plan, en numéros d'image (bornes incluses), toujours à l'intérieur du plan."""
    out = []
    lo, hi = t2f(start, fps), t2f(end, fps) - 1
    for p in shot.props:
        at = _resolve_at(str(p.at), start, end, line_starts, words)
        f0 = max(lo, t2f(at, fps))
        f1 = min(hi, t2f(at + p.duration, fps) - 1)
        if f1 - f0 + 1 < fps * 0.3:
            raise ScenarioError(f"plan {shot.id} : l'objet '{p.id}' (at: {p.at}) arrive trop tard, il resterait moins de 0,3 s à l'écran")
        out.append({"id": p.id, "mode": p.mode, "start_frame": f0, "end_frame": f1, "spec": dict(catalog["props"][p.id])})
    ins = sorted((x for x in out if x["mode"] == "insert"), key=lambda x: x["start_frame"])
    for a, b in zip(ins, ins[1:]):
        if b["start_frame"] <= a["end_frame"]:
            raise ScenarioError(f"plan {shot.id} : les plans de coupe '{a['id']}' et '{b['id']}' se chevauchent "
                                "(raccourcir 'duration' ou décaler 'at')")
    return out


def _resolve_at(at: str, shot_start: float, shot_end: float, line_starts: list[float], words: list[dict] = ()) -> float:
    if at == "start":
        return shot_start
    if at == "end":
        return max(shot_start, shot_end - 0.5)
    if at.startswith("line:"):
        return line_starts[int(at[5:])]
    if at.startswith("word:"):               # words : mots du plan, `start` en temps absolu
        k = find_word(at[5:], [w["text"] for w in words])
        if k is None:
            raise ScenarioError(f"ancrage {at!r} : mot introuvable dans les mots horodatés du plan")
        return words[k]["start"]
    return min(shot_start + float(at), shot_end)


MAX_ATTEMPTS = 3      # essais de synthèse avant la voix de secours
MIN_MATCH = 0.80      # similarité minimale (voix saines mesurées ≥ 0,94 ; babillage ≤ 0,5)
GOOD_MATCH = 0.95     # en dessous, on refait un essai et on garde le meilleur
NO_CHECK = -1.0       # whisper était attendu mais n'a rien pu mesurer
QA_VERSION = 2        # à incrémenter si le contrôle change : invalide l'audio en cache


def max_plausible_duration(say: str) -> float:
    """Durée maximale plausible d'une réplique (s). Les voix retenues parlent à 14-20
    caractères/s ; nettement plus lent, la voix a probablement « babillé »."""
    return 0.8 + len(say) / 10.0


def _synth_with_qa(say, text, voice, voices, wav, synthesize, word_times, quality, log):
    """Synthèse avec contrôle qualité : durée plausible et transcription fidèle (si whisper
    est disponible). La synthèse est aléatoire : on réessaie sous GOOD_MATCH, on accepte le
    meilleur essai au-dessus de MIN_MATCH, sinon on passe à la voix de secours (`fallback` dans le catalogue : surcharges de clés, ex. {model: …siwis…, speaker: null})."""
    candidates = [("principale", voice)] * MAX_ATTEMPTS
    if voice.get("fallback"):
        fb = {**voice, **voice["fallback"]}
        fb.pop("fallback", None)
        candidates += [("secours", fb)] * MAX_ATTEMPTS
    best = None
    for n, (label, v) in enumerate(candidates, 1):
        if best and label != best[4]["voice"] and not best[4]["problems"]:
            break                                  # la voix principale convient : pas de voix de secours
        synthesize(say, {k: x for k, x in v.items() if k != "fallback"}, wav)
        duration = sf.info(str(wav)).duration
        words = word_times(wav, say, text)
        match = quality()
        problems = []
        if duration > max_plausible_duration(say):
            problems.append(f"durée {duration:.1f} s > {max_plausible_duration(say):.1f} s")
        if match == NO_CHECK:
            match = None
            problems.append("contrôle whisper en échec")
        if match is not None and match < MIN_MATCH:
            problems.append(f"transcription {match:.2f} < {MIN_MATCH}")
        qa = {"attempt": n, "voice": label, "match": match, "problems": problems}
        if not problems and (match is None or match >= GOOD_MATCH):
            return duration, words, qa
        log(f"  [qa] essai {n} ({label}) " + (f"rejeté : {', '.join(problems)}" if problems else f"moyen : transcription {match:.2f}, nouvel essai"))
        score = (not problems, (match if match is not None else 0.0) - max(0.0, duration - max_plausible_duration(say)))
        if best is None or score > best[0]:
            best = (score, wav.read_bytes(), duration, words, qa)
    # aucun essai parfait : on garde le meilleur, signalé s'il est en dessous du minimum
    _, data, duration, words, qa = best
    wav.write_bytes(data)
    if not qa["problems"]:
        return duration, words, qa
    log(f"  [qa] ⚠ aucun essai satisfaisant, conservé : essai {qa['attempt']} — À ÉCOUTER")
    return duration, words, qa


def build_timeline(
    script: Script,
    catalog: dict,
    video_dir: Path,
    *,
    synthesize: Callable | None = None,
    lipsync: Callable | None = None,
    word_times: Callable | None = None,
    log: Callable[[str], None] = print,
) -> dict:
    """Construit la timeline complète. Les fonctions de synthèse, lip-sync et horodatage
    sont injectables (tests) ; par défaut, celles de vidpipe.tts / lipsync / words."""
    if synthesize is None:
        from .tts import synthesize_line as synthesize
    if lipsync is None:
        from .lipsync import mouth_cues as lipsync
    quality: Callable[[], float | None] = lambda: None
    lang = script.meta.language
    if word_times is None:
        from . import words as _words
        word_times = _words.word_times if lang == "fr" else partial(_words.word_times, language=lang)

        def quality() -> float | None:
            return _words.LAST_STATS.pop("match", NO_CHECK)

    fps = script.meta.fps
    video_dir = Path(video_dir)
    audio_dir = video_dir / "audio"
    lips_dir = video_dir / "lipsync"
    audio_dir.mkdir(parents=True, exist_ok=True)
    lips_dir.mkdir(parents=True, exist_ok=True)

    chars = catalog["characters"]
    voices = catalog["voices"]
    cast_by_id = {c.id: c for c in script.cast}

    # --- 1. Synthèse + analyse par réplique --------------------------------------------
    from .tts import prefetch_qwen
    batch = []
    for k, line in enumerate(l for s in script.shots for l in s.lines):
        m = cast_by_id[line.actor]
        v = voix_pour(catalog, m.voice or chars[m.character].get("default_voice"), lang)
        if v.get("engine") == "qwen":
            v["emotion"] = line.emotion
            say = line.say or to_spoken(line.text, lang)
            if not (audio_dir / f"line_{k:02d}.wav").exists() or _cached_line(audio_dir / f"line_{k:02d}.meta.json", _digest(QA_VERSION, say, v, line.text), v) is None:
                batch.append((say, v))
    if batch:
        log(f"[voix] {len(batch)} répliques à jouer")
        prefetch_qwen(batch)
    lines_out: list[dict] = []
    idx = 0
    for shot in script.shots:
        for line in shot.lines:
            member = cast_by_id[line.actor]
            voice_id = member.voice or chars[member.character].get("default_voice")
            voice = voix_pour(catalog, voice_id, lang)
            if voice.get("engine") == "qwen":
                voice["emotion"] = line.emotion
            say = line.say or to_spoken(line.text, lang)
            wav = audio_dir / f"line_{idx:02d}.wav"
            meta_path = audio_dir / f"line_{idx:02d}.meta.json"
            key = _digest(QA_VERSION, say, voice, line.text)
            meta = _cached_line(meta_path, key, voice) if wav.exists() else None
            if meta is None:
                log(f"[tts] {idx:02d} {line.actor}: {say}")
                duration, words, qa = _synth_with_qa(say, line.text, voice, voices, wav,
                                                     synthesize, word_times, quality, log)
                cues_json = lips_dir / f"line_{idx:02d}.json"
                log(f"[lipsync] {idx:02d}")
                cues = lipsync(wav, cues_json, say)
                meta = {"key": key, "duration": duration, "words": words,
                        "mouth_cues": cues, "qa": qa}
                if ref := _ref_stamp(voice):
                    meta["ref"] = ref
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            duration = meta["duration"]

            lines_out.append({
                "index": idx, "shot": shot.id, "actor": line.actor,
                "text": line.text, "say": say, "emotion": line.emotion, "look": line.look, "gesture": line.gesture, "emphasis": line.emphasis,
                "voice": voice_id, "wav": rel(wav), "duration": round(duration, 4),
                "mouth_cues": meta["mouth_cues"], "words": meta["words"], "qa": meta.get("qa", {}),
            })
            idx += 1

    # --- 2. Placement temporel ----------------------------------------------------------
    shots_out: list[dict] = []
    t = 0.0
    li = 0
    for si, shot in enumerate(script.shots):
        start = t
        cursor = start + shot.pad_before
        line_indices, line_starts = [], []
        for k, _ in enumerate(shot.lines):
            L = lines_out[li]
            if k > 0:
                cursor += GAP_BETWEEN_LINES
            L["start"] = round(cursor, 4)
            L["end"] = round(cursor + L["duration"], 4)
            L["start_frame"] = t2f(L["start"], fps)
            L["end_frame"] = t2f(L["end"], fps)
            line_indices.append(li)
            line_starts.append(L["start"])
            cursor = L["end"]
            li += 1
        end = cursor + shot.pad_after if shot.lines else start
        if shot.duration is not None:
            end = max(end, start + shot.duration)
        # les plans tombent sur des images entières : évite la dérive audio/vidéo
        end = (t2f(end, fps) - 1) / fps

        words = [{**w, "start": lines_out[i]["start"] + w["start"]} for i in line_indices for w in lines_out[i]["words"]]
        actions = []
        for a in shot.actions:
            at = _resolve_at(str(a.at), start, end, line_starts, words)
            actions.append({"actor": a.actor, "anim": a.anim, "time": round(at, 4),
                            "frame": t2f(at, fps), "look_at": a.look_at})
        sfx = []
        for x in shot.sfx:
            at = _resolve_at(str(x.at), start, end, line_starts, words)
            sfx.append({"id": x.id, "file": catalog["sfx"][x.id] if isinstance(catalog["sfx"][x.id], str)
                        else catalog["sfx"][x.id].get("file"), "time": round(at, 4)})

        shots_out.append({
            "id": shot.id, "index": si, "set": shot.set or script.set,
            "set_spec": dict(catalog["sets"][shot.set or script.set]),
            "start": round(start, 4), "end": round(end, 4),
            "start_frame": t2f(start, fps), "end_frame": t2f(end, fps) - 1,
            "camera": {"shot_type": shot.camera.shot_type, "target": shot.camera.targets,
                       "move": shot.camera.move, "angle": shot.camera.angle, "side": shot.camera.side},
            "transition": shot.transition, "present": shot.present,
            "place": shot.place, "react": shot.react,
            "overlay": shot.overlay.model_dump() if shot.overlay else None,
            "actions": actions, "sfx": sfx, "line_indices": line_indices,
        })
        if shot.props:
            shots_out[-1]["props"] = _shot_props(shot, catalog, start, end, line_starts, words, fps)
        if script.meta.style == "ia":               # clés absentes des autres styles : leur empreinte de rendu ne change pas
            shots_out[-1]["gen"] = shot.gen.model_dump(by_alias=True)
        t = end

    if script.meta.style == "ia":
        duree = lambda s: (s["end_frame"] - s["start_frame"] + 1) / fps
        if longs := [f"{s['id']} ({duree(s):.2f} s)" for s in shots_out if duree(s) > PLAN_IA_MAX + 1e-6]:
            raise ScenarioError(f"plans trop longs pour le moteur ia ({PLAN_IA_MAX} s au plus) : {', '.join(longs)}. Couper ces plans en deux ou raccourcir le texte")

    duration = t
    total_frames = shots_out[-1]["end_frame"]

    # --- 3. Décor, distribution, musique -----------------------------------------------
    set_spec = dict(catalog["sets"][script.set])
    music = None
    if script.meta.music:
        m = catalog["music"][script.meta.music.id]
        music = {"id": script.meta.music.id, "file": m.get("file") if isinstance(m, dict) else m,
                 "volume_db": script.meta.music.volume_db, "duck": script.meta.music.duck}

    timeline = {
        "video_id": video_dir.name,
        "title": script.meta.title,
        "language": lang,
        "fps": fps,
        "resolution": list(script.meta.resolution),
        "duration": round(duration, 4),
        "total_frames": total_frames,
        "set": {"id": script.set, **set_spec},
        "cast": [{"id": c.id, "character": c.character, "mark": c.mark,
                  "voice": c.voice or chars[c.character].get("default_voice"),
                  "spec": chars[c.character]} for c in script.cast],
        "music": music,
        "captions": script.meta.captions.model_dump(),
        "shots": shots_out,
        "lines": lines_out,
    }
    if script.meta.style == "ia":
        timeline["style"] = "ia"
    return timeline


def write_timeline(timeline: dict, path: Path) -> None:
    Path(path).write_text(json.dumps(timeline, ensure_ascii=False, indent=1), encoding="utf-8")
