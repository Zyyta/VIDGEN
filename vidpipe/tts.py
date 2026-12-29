"""Synthèse vocale d'une réplique (moteur Piper, point d'extension Chatterbox).

Chaîne de traitement (dans cet ordre) :
    synthèse Piper (float32, fréquence native du modèle)
    → transposition éventuelle (ffmpeg ``rubberband``, durée conservée)
    → rognage des silences de début/fin (seuil −45 dBFS, marge 30 ms)
    → normalisation du pic à −1 dBFS + ``gain_db`` (plafonné à −0,1 dBFS)
    → WAV mono 16 bits.

``gain_db`` sert à équilibrer les voix entre elles : il est appliqué *après* la
normalisation du pic. Un gain positif ne peut donc dépasser +0,9 dB (pas d'écrêtage) ;
le niveau final de la vidéo est de toute façon fixé par ``mix.py`` (loudnorm).
"""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

_LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]

# Paramètres du post-traitement
TRIM_THRESHOLD_DB = -45.0
TRIM_KEEP_S = 0.030
PEAK_TARGET_DB = -1.0
PEAK_CEILING_DB = -0.1
SENTENCE_GAP_S = 0.20  # Piper renvoie un bloc par phrase, sans silence entre eux

# Cache des voix Piper chargées : chemin absolu du .onnx → PiperVoice
_VOICES: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# Fonctions pures (numpy)
# ---------------------------------------------------------------------------

def db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def frame_rms_db(audio: np.ndarray, sr: int, win_s: float = 0.010) -> np.ndarray:
    """RMS par trames non recouvrantes de ``win_s`` secondes, en dBFS."""
    win = max(1, int(round(sr * win_s)))
    n = len(audio) // win
    if n == 0:
        return np.array([20 * np.log10(max(float(np.sqrt(np.mean(audio**2))) if len(audio) else 0.0, 1e-10))])
    frames = audio[: n * win].reshape(n, win).astype(np.float64)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    # la dernière trame incomplète compte aussi
    if len(audio) > n * win:
        tail = audio[n * win:].astype(np.float64)
        rms = np.append(rms, np.sqrt(np.mean(tail**2)))
    return 20.0 * np.log10(np.maximum(rms, 1e-10))


def trim_silence(
    audio: np.ndarray,
    sr: int,
    threshold_db: float = TRIM_THRESHOLD_DB,
    keep_s: float = TRIM_KEEP_S,
    win_s: float = 0.010,
) -> np.ndarray:
    """Rogne le silence de début et de fin (RMS sur 10 ms < seuil), en gardant ``keep_s``.

    Si tout le signal est sous le seuil, il est renvoyé inchangé.
    """
    if len(audio) == 0:
        return audio
    levels = frame_rms_db(audio, sr, win_s)
    loud = np.flatnonzero(levels > threshold_db)
    if loud.size == 0:
        return audio
    win = max(1, int(round(sr * win_s)))
    keep = int(round(sr * keep_s))
    start = max(0, int(loud[0]) * win - keep)
    end = min(len(audio), (int(loud[-1]) + 1) * win + keep)
    return audio[start:end]


def normalize_peak(audio: np.ndarray, target_db: float = PEAK_TARGET_DB) -> np.ndarray:
    """Met le pic absolu à ``target_db`` dBFS (signal nul renvoyé tel quel)."""
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak <= 1e-9:
        return audio
    return (audio * (db_to_lin(target_db) / peak)).astype(np.float32)


def peak_target_with_gain(gain_db: float) -> float:
    """Pic visé après ``gain_db``, plafonné pour ne jamais écrêter."""
    target = PEAK_TARGET_DB + gain_db
    if target > PEAK_CEILING_DB:
        _LOG.warning("gain_db=%+.1f plafonné (pic max %.1f dBFS)", gain_db, PEAK_CEILING_DB)
        target = PEAK_CEILING_DB
    return target


def join_chunks(chunks: list[np.ndarray], sr: int, gap_s: float = SENTENCE_GAP_S) -> np.ndarray:
    """Concatène les blocs (un par phrase) en insérant ``gap_s`` de silence entre eux."""
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    gap = np.zeros(int(round(sr * gap_s)), dtype=np.float32)
    parts: list[np.ndarray] = []
    for i, c in enumerate(chunks):
        if i:
            parts.append(gap)
        parts.append(np.asarray(c, dtype=np.float32).reshape(-1))
    return np.concatenate(parts)


# ---------------------------------------------------------------------------
# Moteurs
# ---------------------------------------------------------------------------

def resolve(path: str | Path) -> Path:
    """Chemin relatif → relatif à la racine du projet (convention CONTRACTS.md)."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def _load_piper(model: str | Path) -> Any:
    from piper_tts import PiperVoice  # import local : chargement lent (onnxruntime)

    path = resolve(model).resolve()
    key = str(path)
    if key not in _VOICES:
        if not path.exists():
            raise FileNotFoundError(f"Modèle Piper introuvable : {path}")
        _LOG.info("Chargement de la voix Piper %s", path.name)
        dl = Path(tempfile.gettempdir()) / "vidpipe_piper"
        dl.mkdir(exist_ok=True)
        _VOICES[key] = PiperVoice.load(path, use_cuda=False, download_dir=dl)
    return _VOICES[key]


def _synth_piper(text: str, voice: dict) -> tuple[np.ndarray, int]:
    from piper_tts import SynthesisConfig

    pv = _load_piper(voice["model"])
    speaker = voice.get("speaker")
    n_spk = int(getattr(pv.config, "num_speakers", 1))
    if speaker is not None and n_spk <= 1:
        _LOG.warning("Voix mono-locuteur : speaker=%s ignoré", speaker)
        speaker = None
    if speaker is not None and not 0 <= int(speaker) < n_spk:
        raise ValueError(f"speaker={speaker} hors limites (0..{n_spk - 1}) pour {voice['model']}")
    cfg = SynthesisConfig(
        speaker_id=None if speaker is None else int(speaker),
        length_scale=float(voice.get("length_scale") or 1.0),
        normalize_audio=True,
    )
    chunks = [c.audio_float_array for c in pv.synthesize(text, syn_config=cfg)]
    sr = int(pv.config.sample_rate)
    return join_chunks(chunks, sr), sr


def _synth_chatterbox(text: str, voice: dict) -> tuple[np.ndarray, int]:
    raise NotImplementedError(
        "Moteur 'chatterbox' pas encore branché : prévu en V1 (clonage à partir d'un extrait "
        "de référence, cf. rapport §3.5). Utiliser engine: piper en attendant."
    )


QWEN = ROOT / "tools" / "qwen"
QWEN_REFS = ROOT / "assets" / "voices" / "qwen"
QWEN_TAKES = 1                 # prises d’avance par réplique ; les reprises se font à la demande
QWEN_EMOTION = {"excited": "happy", "sad": "scared", "proud": "neutral", "sly": "neutral", "evil": "neutral"}
_TAKE: dict[str, int] = {}     # prochaine prise à utiliser, par réplique


def qwen_emotion(voice: dict) -> str:
    """Référence à utiliser : celle de l'émotion si elle est enregistrée, sinon la plus proche."""
    emo = voice.get("emotion", "neutral")
    for e in (emo, QWEN_EMOTION.get(emo, emo)):
        if (QWEN_REFS / f"{voice['ref']}_{e}.wav").exists():
            return e
    return "neutral"


def _qwen_request(text: str, voice: dict, take: int) -> dict:
    import hashlib
    import json
    emo = qwen_emotion(voice)
    ref = QWEN_REFS / f"{voice['ref']}_{emo}.wav"
    ref_text = json.loads((QWEN_REFS / "refs.json").read_text(encoding="utf-8"))[ref.stem]
    key = hashlib.sha256(json.dumps([text, ref.stem, ref.stat().st_mtime_ns, take]).encode()).hexdigest()[:16]     # la langue est déjà dans ref.stem (« rex_en_happy »)
    return {"language": voice.get("language", "French"), "out": str(ROOT / "out" / "_voix" / f"{key}.wav"), "text": text, "ref": str(ref), "ref_text": ref_text, "seed": 100 + take}


def python_qwen() -> Path:
    """Python de l'environnement de Qwen : la place change entre Windows et Linux."""
    import os
    return QWEN / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _qwen_run(reqs: list[dict]) -> None:
    """Un seul chargement du modèle pour tout le lot, dans son propre environnement."""
    import json
    reqs = [r for r in reqs if not Path(r["out"]).exists()]
    if not reqs:
        return
    f = ROOT / "out" / "_voix" / "lot.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(reqs, ensure_ascii=False), encoding="utf-8")
    res = subprocess.run([str(python_qwen()), "-X", "utf8", str(QWEN / "worker.py"), "speak", str(f)],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"Synthèse Qwen en échec : {res.stderr[-1500:]}")


def prefetch_qwen(batch: list[tuple[str, dict]]) -> None:
    _qwen_run([_qwen_request(t, v, k) for t, v in batch for k in range(QWEN_TAKES)])


def _synth_qwen(text: str, voice: dict) -> tuple[np.ndarray, int]:
    base = _qwen_request(text, voice, 0)["out"]
    take = _TAKE.get(base, 0)
    _TAKE[base] = take + 1
    req = _qwen_request(text, voice, take)
    _qwen_run([req])
    audio, sr = sf.read(req["out"], dtype="float32")
    return audio, int(sr)


_ENGINES = {"piper": _synth_piper, "chatterbox": _synth_chatterbox, "qwen": _synth_qwen}


# ---------------------------------------------------------------------------
# Sous-processus ffmpeg
# ---------------------------------------------------------------------------

def pitch_shift(audio: np.ndarray, sr: int, semitones: float) -> np.ndarray:
    """Transpose de ``semitones`` demi-tons (durée conservée) via ffmpeg rubberband."""
    ratio = 2.0 ** (semitones / 12.0)
    with tempfile.TemporaryDirectory(prefix="vidpipe_pitch_") as tmp:
        src = Path(tmp) / "in.wav"
        sf.write(src, audio, sr, subtype="FLOAT")
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
            "-af", f"rubberband=pitch={ratio:.6f}:pitchq=quality",
            "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1",
        ]
        res = subprocess.run(cmd, capture_output=True)
        if res.returncode != 0:
            raise RuntimeError(f"ffmpeg rubberband a échoué : {res.stderr.decode(errors='replace')[-800:]}")
    return np.frombuffer(res.stdout, dtype="<f4").astype(np.float32)


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

def synthesize_line(text: str, voice: dict, out_wav: Path) -> float:
    """Synthétise ``text`` avec ``voice`` (entrée catalogue) dans ``out_wav``. Renvoie la durée (s)."""
    engine = str(voice.get("engine", "piper")).lower()
    if engine not in _ENGINES:
        raise ValueError(f"Moteur TTS inconnu : {engine!r} (attendu : {sorted(_ENGINES)})")
    if not text.strip():
        raise ValueError("Texte vide : rien à synthétiser")

    audio, sr = _ENGINES[engine](text, voice)
    if len(audio) == 0:
        raise RuntimeError(f"La synthèse n'a produit aucun échantillon pour {text!r}")

    semitones = float(voice.get("pitch_semitones") or 0.0)
    if abs(semitones) > 1e-6:
        audio = pitch_shift(audio, sr, semitones)

    audio = trim_silence(audio, sr)
    audio = normalize_peak(audio, peak_target_with_gain(float(voice.get("gain_db") or 0.0)))

    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out_wav, np.clip(audio, -1.0, 1.0), sr, subtype="PCM_16")
    return len(audio) / sr
