"""Mixage audio final : voix + effets + musique (ducking) → loudnorm −14 LUFS.

- Chaque source est décodée par ffmpeg en mono float32 à ``sample_rate`` (flux brut
  ``f32le`` sur stdout : pas de fichier temporaire, rééchantillonnage par ffmpeg).
- Voix : ``lines[].wav`` placées à ``lines[].start`` (gain unitaire : les niveaux
  relatifs viennent de tts.py). Effets : ``shots[].sfx[]`` à ``time`` (absolu),
  −6 dB par défaut (``volume_db`` pour changer). Musique : ``music.file`` bouclée,
  ``volume_db``, fondu d'entrée 0,3 s / de sortie 1 s, ducking −8 dB sous les voix
  (attaque 50 ms, relâche 300 ms) si ``music.duck`` (vrai par défaut).
- Durée = ``timeline.duration``. Normalisation à I = −14 LUFS, TP ≤ −1,5 dBTP :
  mesure ``loudnorm`` puis gain linéaire (loudnorm deux passes ``linear=true``) ou,
  si le pic l'interdit, gain + limiteur sur-échantillonné (voir ``normalize_loudness``).
  Sortie WAV stéréo 48 kHz 16 bits.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

_LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]

SFX_DEFAULT_DB = -6.0
MUSIC_DEFAULT_DB = -20.0
MUSIC_FADE_IN_S = 0.3
MUSIC_FADE_OUT_S = 1.0
DUCK_DB = -8.0
DUCK_ATTACK_S = 0.050
DUCK_RELEASE_S = 0.300
DUCK_HOP_S = 0.010
DUCK_THRESHOLD_DB = -45.0     # RMS des voix (dBFS) au-dessus duquel on baisse la musique

TARGET_I = -14.0
TARGET_TP = -1.5
TARGET_LRA = 11.0


# ---------------------------------------------------------------------------
# Fonctions pures
# ---------------------------------------------------------------------------

def db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def place(track: np.ndarray, clip: np.ndarray, start_s: float, sr: int, gain: float = 1.0) -> None:
    """Additionne ``clip`` dans ``track`` à ``start_s`` (rogné aux bornes, en place)."""
    off = int(round(start_s * sr))
    if off >= len(track) or len(clip) == 0:
        return
    c0 = max(0, -off)
    off = max(0, off)
    n = min(len(clip) - c0, len(track) - off)
    if n > 0:
        track[off:off + n] += gain * clip[c0:c0 + n]


def loop_to_length(x: np.ndarray, n: int) -> np.ndarray:
    """Répète ``x`` jusqu'à ``n`` échantillons (ou le tronque)."""
    if len(x) == 0:
        return np.zeros(n, dtype=np.float32)
    reps = int(np.ceil(n / len(x)))
    return np.tile(x, reps)[:n]


def fades(n: int, sr: int, fade_in_s: float, fade_out_s: float) -> np.ndarray:
    """Enveloppe de gain avec fondus linéaires d'entrée et de sortie."""
    g = np.ones(n, dtype=np.float32)
    fi = min(n, int(round(fade_in_s * sr)))
    fo = min(n, int(round(fade_out_s * sr)))
    if fi > 0:
        g[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        g[n - fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return g


def duck_gain(
    voice: np.ndarray,
    sr: int,
    duck_db: float = DUCK_DB,
    attack_s: float = DUCK_ATTACK_S,
    release_s: float = DUCK_RELEASE_S,
    hop_s: float = DUCK_HOP_S,
    threshold_db: float = DUCK_THRESHOLD_DB,
) -> np.ndarray:
    """Gain (linéaire, par échantillon) à appliquer à la musique.

    1. RMS des voix par blocs de ``hop_s`` → voix présente si > ``threshold_db`` ;
    2. gain cible en dB (``duck_db`` ou 0) lissé par un suiveur attaque/relâche
       (constantes de temps exponentielles, calcul au rythme des blocs) ;
    3. interpolation linéaire à la fréquence d'échantillonnage.
    """
    n = len(voice)
    if n == 0:
        return np.ones(0, dtype=np.float32)
    hop = max(1, int(round(hop_s * sr)))
    nb = int(np.ceil(n / hop))
    pad = np.zeros(nb * hop, dtype=np.float64)
    pad[:n] = voice
    rms_db = 10 * np.log10(np.maximum(np.mean(pad.reshape(nb, hop) ** 2, axis=1), 1e-12))
    target = np.where(rms_db > threshold_db, duck_db, 0.0)
    a_att = np.exp(-hop_s / max(attack_s, 1e-6))
    a_rel = np.exp(-hop_s / max(release_s, 1e-6))
    g_db = np.empty(nb)
    cur = 0.0
    for i in range(nb):                       # quelques milliers de blocs : boucle OK
        coef = a_att if target[i] < cur else a_rel
        cur = coef * cur + (1 - coef) * target[i]
        g_db[i] = cur
    centers = (np.arange(nb) + 0.5) * hop
    g = np.interp(np.arange(n), centers, g_db)
    return (10 ** (g / 20)).astype(np.float32)


def parse_loudnorm_json(stderr: str) -> dict:
    """Extrait le dernier bloc JSON imprimé par ``loudnorm=print_format=json``."""
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, flags=re.S)
    if not blocks:
        raise RuntimeError(f"Mesure loudnorm introuvable dans la sortie ffmpeg : {stderr[-600:]}")
    return json.loads(blocks[-1])


# ---------------------------------------------------------------------------
# Sous-processus ffmpeg
# ---------------------------------------------------------------------------

def resolve(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def load_mono(path: str | Path, sr: int) -> np.ndarray:
    """Décode n'importe quel fichier audio en mono float32 à ``sr`` (via ffmpeg)."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(resolve(path)),
           "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "pipe:1"]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg n'a pas pu décoder {path} : {res.stderr.decode(errors='replace')[-400:]}")
    return np.frombuffer(res.stdout, dtype="<f4").astype(np.float32)


def _try_load(path: str | Path | None, sr: int, what: str) -> np.ndarray | None:
    if not path:
        return None
    if not resolve(path).exists():
        _LOG.warning("%s introuvable, ignoré : %s", what, path)
        return None
    try:
        return load_mono(path, sr)
    except RuntimeError as exc:
        _LOG.warning("%s illisible, ignoré : %s", what, exc)
        return None


def _ffmpeg(args: list[str], what: str) -> subprocess.CompletedProcess:
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"{what} a échoué : {res.stderr[-600:]}")
    return res


def measure_loudness(src: Path) -> dict:
    """Mesure EBU R128 (passe d'analyse ``loudnorm``) : input_i, input_tp, input_lra…"""
    res = _ffmpeg(["-i", str(src), "-af",
                   f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
                   "-f", "null", "-"], "Mesure loudnorm")
    return parse_loudnorm_json(res.stderr)


def _limited_gain(src: Path, dst: Path, gain_db: float, sr: int, final: bool) -> None:
    """Gain + limiteur à −2 dBFS calculé à 192 kHz (≈ true peak), délai compensé."""
    ceiling = db_to_lin(TARGET_TP - 0.5)
    af = (f"aresample=192000,volume={gain_db:.3f}dB,"
          f"alimiter=limit={ceiling:.4f}:attack=2:release=60:level=0:latency=1,aresample={sr}")
    codec = ["-ac", "2", "-c:a", "pcm_s16le"] if final else ["-c:a", "pcm_f32le"]
    _ffmpeg(["-y", "-i", str(src), "-af", af, "-ar", str(sr), *codec, str(dst)], "Limiteur")


def normalize_loudness(src: Path, dst: Path, sr: int, tol_lu: float = 0.2) -> dict:
    """``src`` → ``dst`` à −14 LUFS intégrés, true peak ≤ −1,5 dBTP, stéréo 16 bits.

    - Si un simple gain suffit (TP + gain ≤ −1,5) : ``loudnorm`` deux passes en mode
      ``linear=true`` (gain pur, exact).
    - Sinon ``loudnorm`` basculerait en mode dynamique, imprécis sur des clips courts
      (−15 LUFS mesurés pour −14 visés sur 7 s) : on applique gain + limiteur
      sur-échantillonné, et on corrige le gain jusqu'à ±``tol_lu`` (3 itérations max).
    Renvoie la mesure initiale.
    """
    m = measure_loudness(src)
    i_in, tp_in = float(m["input_i"]), float(m["input_tp"])
    if not np.isfinite(i_in) or i_in < -70:
        _LOG.warning("Mix silencieux (%s LUFS) : pas de normalisation", m["input_i"])
        _ffmpeg(["-y", "-i", str(src), "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le", str(dst)], "Copie")
        return m
    gain = TARGET_I - i_in
    if tp_in + gain <= TARGET_TP - 0.1:
        af = (f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:measured_I={m['input_i']}"
              f":measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
              f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
        _ffmpeg(["-y", "-i", str(src), "-af", af, "-ar", str(sr), "-ac", "2", "-c:a", "pcm_s16le",
                 str(dst)], "loudnorm passe 2")
        return m
    with tempfile.TemporaryDirectory(prefix="vidpipe_lim_") as tmp:
        probe = Path(tmp) / "probe.wav"
        for _ in range(3):
            _limited_gain(src, probe, gain, sr, final=False)
            err = TARGET_I - float(measure_loudness(probe)["input_i"])
            if abs(err) <= tol_lu:
                break
            gain += err
    _limited_gain(src, dst, gain, sr, final=True)
    return m


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

def build_mix(timeline: dict, sample_rate: int = 48000) -> np.ndarray:
    """Mix mono float32 (avant normalisation) de toute la timeline."""
    sr = sample_rate
    n = int(round(float(timeline["duration"]) * sr))
    voice = np.zeros(n, dtype=np.float32)
    sfx = np.zeros(n, dtype=np.float32)

    for line in timeline.get("lines", []):
        clip = _try_load(line.get("wav"), sr, f"Voix de la réplique {line.get('index')}")
        if clip is not None:
            place(voice, clip, float(line.get("start", 0.0)), sr)

    for shot in timeline.get("shots", []):
        for fx in shot.get("sfx") or []:
            clip = _try_load(fx.get("file"), sr, f"Effet {fx.get('id')}")
            if clip is not None:
                gain = db_to_lin(float(fx.get("volume_db", SFX_DEFAULT_DB)))
                place(sfx, clip, float(fx.get("time", shot.get("start", 0.0))), sr, gain)

    mix = voice + sfx
    music = timeline.get("music") or {}
    mclip = _try_load(music.get("file"), sr, "Musique")
    if mclip is not None and n > 0:
        m = loop_to_length(mclip, n) * db_to_lin(float(music.get("volume_db", MUSIC_DEFAULT_DB)))
        m *= fades(n, sr, MUSIC_FADE_IN_S, MUSIC_FADE_OUT_S)
        if music.get("duck", True):
            m *= duck_gain(voice, sr)
        mix += m
    return mix


def mix_audio(timeline: dict, out_wav: Path, sample_rate: int = 48000) -> None:
    """Écrit le mix final normalisé (−14 LUFS, −1,5 dBTP, stéréo 16 bits) dans ``out_wav``."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    mix = build_mix(timeline, sample_rate)
    peak = float(np.max(np.abs(mix))) if len(mix) else 0.0
    if peak > 1.0:                              # le float32 temporaire tolère > 1, mais on reste sain
        mix = mix / peak
    with tempfile.TemporaryDirectory(prefix="vidpipe_mix_") as tmp:
        raw = Path(tmp) / "premix.wav"
        # Stéréo AVANT la mesure : canaux identiques à plein niveau. (Laisser ffmpeg faire
        # l'upmix avec -ac 2 appliquerait la loi de panoramique −3 dB après la mesure.)
        sf.write(raw, np.stack([mix, mix], axis=1), sample_rate, subtype="FLOAT")
        m = normalize_loudness(raw, out_wav, sample_rate)
    _LOG.info("Mix : %.2f LUFS mesurés avant normalisation (TP %.2f dBTP)",
              float(m["input_i"]), float(m["input_tp"]))
