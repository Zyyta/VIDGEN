"""Mixage audio final : voix + effets + musique + ambiance → −14 LUFS stéréo.

- Voix : chaque réplique est mesurée (EBU R128, sans ffmpeg) puis ramenée à
  ``VOICE_LUFS`` ± un écart selon l'émotion : deux répliques voisines ne sautent plus de 9 LU.
- Musique : coupée sous 120 Hz, bouclée, réglée PAR RAPPORT à la voix : ``MUSIC_GAP_LU`` LU
  dessous dans les silences, ``-DUCK_DB`` de plus sous la parole. ``music.volume_db`` est une
  retouche autour de −20 (= aucune), appliquée à moitié : −24 → 2 dB plus bas.
- Un effet ``scratch`` coupe la musique jusqu'à la fin de son plan (chute, silence comique).
- Ambiance : boucle stéréo du décor (section ``ambiance`` du catalogue, clé = id du décor),
  fondue d'un décor à l'autre ; rien si le décor n'en a pas.
- Effets : ``shots[].sfx[]`` à ``time`` (absolu), −6 dB par défaut.
- Durée = ``timeline.duration``. Normalisation à I = −14 LUFS, TP ≤ −1,5 dBTP :
  mesure ``loudnorm`` puis gain linéaire ou, si le pic l'interdit, gain + limiteur
  sur-échantillonné (voir ``normalize_loudness``). Sortie WAV stéréo 48 kHz 16 bits.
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
MUSIC_TRIM_RATIO = 0.5        # part de (volume_db − défaut) réellement appliquée
MUSIC_GAP_LU = 12.0           # musique sous la voix, entre les répliques (18 pendant, avec DUCK_DB)
MUSIC_HIGHPASS_HZ = 120.0
MUSIC_STOP_SFX = {"scratch"}  # effets qui coupent la musique jusqu'au plan suivant
DUCK_DB = -6.0
VOICE_LUFS = -17.0            # mesuré en mono ; EMOTION_LU s'y ajoute (jamais plus de ±2)
EMOTION_LU = {"excited": 2.0, "angry": 2.0, "surprised": 1.5, "happy": 0.5, "proud": 0.5,
              "evil": -0.5, "scared": 0.5, "sly": -1.0, "sad": -2.0}
VOICE_MAX_GAIN_DB = 12.0      # au-delà, la prise est défectueuse : ne pas amplifier son souffle
AMBIANCE_LU = 23.0            # ambiance sous la voix
AMBIANCE_FADE_S = 0.25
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


def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    """Pondération K (BS.1770) appliquée dans le domaine fréquentiel (module seul)."""
    n = len(x) + sr // 5                       # marge : la réponse du filtre ne se replie pas
    w = np.exp(-2j * np.pi * np.fft.rfftfreq(n, 1 / sr) / sr)
    k = np.tan(np.pi * 1681.974450955533 / sr); q = 0.7071752369554196
    vh = 10 ** (3.999843853973347 / 20); vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = ((vh + vb * k / q + k * k) + 2 * (k * k - vh) * w + (vh - vb * k / q + k * k) * w ** 2) \
        / (a0 + 2 * (k * k - 1) * w + (1 - k / q + k * k) * w ** 2)
    k = np.tan(np.pi * 38.13547087602444 / sr); q = 0.5003270373238773
    a0 = 1 + k / q + k * k
    high = (1 - w) ** 2 / (1 + 2 * (k * k - 1) / a0 * w + (1 - k / q + k * k) / a0 * w ** 2)
    return np.fft.irfft(np.fft.rfft(x, n) * shelf * high, n)[:len(x)]


def loudness(x: np.ndarray, sr: int) -> float:
    """Niveau intégré (LUFS, porte absolue et relative) d'un signal mono (n,) ou stéréo (n, 2).
    Un clip plus court qu'un bloc de 400 ms est mesuré d'un seul tenant. −inf si silence."""
    x = np.asarray(x, dtype=np.float64)
    ch = [x] if x.ndim == 1 else list(x.T)
    if len(ch[0]) == 0:
        return -np.inf
    e = sum(_k_weight(c, sr) ** 2 for c in ch)
    size, hop = int(0.4 * sr), int(0.1 * sr)
    if len(e) <= size:
        z = np.array([e.mean()])
    else:
        c = np.concatenate([[0.0], np.cumsum(e)])
        i = np.arange(0, len(e) - size + 1, hop)
        z = (c[i + size] - c[i]) / size
    lufs = lambda v: -0.691 + 10 * np.log10(max(v, 1e-12))
    z = z[z > 10 ** ((-70 + 0.691) / 10)]
    if not len(z):
        return -np.inf
    z = z[z >= z.mean() * 0.1]                 # porte relative : −10 LU
    return float(lufs(z.mean()))


def voice_gain(clip: np.ndarray, sr: int, emotion: str | None) -> float:
    """Gain linéaire qui amène une réplique à VOICE_LUFS + l'écart de son émotion."""
    level = loudness(clip, sr)
    if not np.isfinite(level):
        return 1.0
    g = VOICE_LUFS + EMOTION_LU.get(emotion or "neutral", 0.0) - level
    return db_to_lin(float(np.clip(g, -VOICE_MAX_GAIN_DB, VOICE_MAX_GAIN_DB)))


def highpass_loop(x: np.ndarray, sr: int, hz: float) -> np.ndarray:
    """Passe-haut 12 dB/octave circulaire : une boucle sans couture le reste."""
    if len(x) == 0:
        return x
    f = np.fft.rfftfreq(len(x), 1 / sr)
    g = f ** 2 / np.sqrt(f ** 4 + hz ** 4)
    return np.fft.irfft(np.fft.rfft(x) * g, len(x)).astype(np.float32)


def music_gate(timeline: dict, n: int, sr: int, fade_s: float = 0.03) -> np.ndarray:
    """1 partout, 0 entre un effet de MUSIC_STOP_SFX et la fin de son plan."""
    g = np.ones(n, dtype=np.float32)
    for shot in timeline.get("shots", []):
        for fx in shot.get("sfx") or []:
            if fx.get("id") in MUSIC_STOP_SFX:
                a, b = int(float(fx["time"]) * sr), int(float(shot["end"]) * sr)
                k = int(fade_s * sr)
                g[a:b] = 0
                tail = g[max(0, a - k):a]
                tail *= np.linspace(1, 0, len(tail), dtype=np.float32)
    return g


def loop_to_length(x: np.ndarray, n: int) -> np.ndarray:
    """Répète ``x`` jusqu'à ``n`` échantillons (ou le tronque)."""
    if len(x) == 0:
        return np.zeros(n, dtype=np.float32)
    reps = int(np.ceil(n / len(x)))
    return np.tile(x, (reps,) + (1,) * (x.ndim - 1))[:n]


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


def load_mono(path: str | Path, sr: int, channels: int = 1) -> np.ndarray:
    """Décode n'importe quel fichier audio en float32 à ``sr`` (via ffmpeg) : (n,) ou (n, canaux)."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(resolve(path)),
           "-vn", "-ac", str(channels), "-ar", str(sr), "-f", "f32le", "pipe:1"]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg n'a pas pu décoder {path} : {res.stderr.decode(errors='replace')[-400:]}")
    x = np.frombuffer(res.stdout, dtype="<f4").astype(np.float32)
    return x if channels == 1 else x.reshape(-1, channels)


def _try_load(path: str | Path | None, sr: int, what: str, channels: int = 1) -> np.ndarray | None:
    if not path:
        return None
    if not resolve(path).exists():
        _LOG.warning("%s introuvable, ignoré : %s", what, path)
        return None
    try:
        return load_mono(path, sr, channels)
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

def ambiance_track(timeline: dict, files: dict[str, str], n: int, sr: int) -> np.ndarray:
    """Ambiance stéréo (n, 2) des décors successifs, à AMBIANCE_LU sous la voix."""
    out = np.zeros((n, 2), dtype=np.float32)
    shots = timeline.get("shots", [])
    for sid in dict.fromkeys(s.get("set") for s in shots):
        clip = _try_load(files.get(sid), sr, f"Ambiance {sid}", channels=2) if files.get(sid) else None
        if clip is None or not len(clip):
            continue
        env = np.zeros(n, dtype=np.float32)
        for s in shots:
            if s.get("set") == sid:
                env[int(float(s["start"]) * sr):int(float(s["end"]) * sr) + 1] = 1
        k = int(AMBIANCE_FADE_S * sr)
        c = np.cumsum(np.concatenate([np.full(k, env[0]), env, np.full(k, env[-1])]), dtype=np.float64)
        env = ((c[2 * k:] - c[:-2 * k]) / (2 * k))[:n].astype(np.float32)      # fondu entre décors
        g = db_to_lin(VOICE_LUFS - AMBIANCE_LU + 3.01 - loudness(clip, sr))    # +3 : stéréo contre mono
        out += loop_to_length(clip, n) * (g * env)[:, None]
    return out * fades(n, sr, MUSIC_FADE_IN_S, MUSIC_FADE_OUT_S)[:, None]


def build_stems(timeline: dict, sample_rate: int = 48000, ambiance: dict[str, str] | None = None) -> dict[str, np.ndarray]:
    """Pistes séparées avant normalisation : voice, sfx, music (mono) et ambiance (stéréo).
    ``ambiance`` : {id de décor: fichier} ; par défaut, celle du catalogue."""
    sr = sample_rate
    n = int(round(float(timeline["duration"]) * sr))
    voice = np.zeros(n, dtype=np.float32)
    sfx = np.zeros(n, dtype=np.float32)
    bed = np.zeros(n, dtype=np.float32)

    for line in timeline.get("lines", []):
        clip = _try_load(line.get("wav"), sr, f"Voix de la réplique {line.get('index')}")
        if clip is not None:
            place(voice, clip, float(line.get("start", 0.0)), sr, voice_gain(clip, sr, line.get("emotion")))

    for shot in timeline.get("shots", []):
        for fx in shot.get("sfx") or []:
            clip = _try_load(fx.get("file"), sr, f"Effet {fx.get('id')}")
            if clip is not None:
                gain = db_to_lin(float(fx.get("volume_db", SFX_DEFAULT_DB)))
                place(sfx, clip, float(fx.get("time", shot.get("start", 0.0))), sr, gain)

    music = timeline.get("music") or {}
    mclip = _try_load(music.get("file"), sr, "Musique")
    if mclip is not None and n > 0:
        mclip = highpass_loop(mclip, sr, MUSIC_HIGHPASS_HZ)
        level = loudness(mclip, sr)
        if np.isfinite(level):
            ref = loudness(voice, sr)                       # niveau réel de la voix, silences exclus
            ref = ref if np.isfinite(ref) else VOICE_LUFS
            trim = (float(music.get("volume_db", MUSIC_DEFAULT_DB)) - MUSIC_DEFAULT_DB) * MUSIC_TRIM_RATIO
            bed = loop_to_length(mclip, n) * db_to_lin(ref - MUSIC_GAP_LU + trim - level)
            bed *= fades(n, sr, MUSIC_FADE_IN_S, MUSIC_FADE_OUT_S) * music_gate(timeline, n, sr)
            if music.get("duck", True):
                bed *= duck_gain(voice, sr)
    if ambiance is None:
        from .catalog import load_catalog
        ambiance = load_catalog().get("ambiance") or {}
    return {"voice": voice, "sfx": sfx, "music": bed, "ambiance": ambiance_track(timeline, ambiance, n, sr)}


def build_mix(timeline: dict, sample_rate: int = 48000, ambiance: dict[str, str] | None = None) -> np.ndarray:
    """Mix stéréo float32 (n, 2), avant normalisation, de toute la timeline."""
    st = build_stems(timeline, sample_rate, ambiance)
    return st["ambiance"] + (st["voice"] + st["sfx"] + st["music"])[:, None]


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
        sf.write(raw, mix, sample_rate, subtype="FLOAT")      # déjà stéréo : la mesure porte sur le mix réel
        m = normalize_loudness(raw, out_wav, sample_rate)
    _LOG.info("Mix : %.2f LUFS mesurés avant normalisation (TP %.2f dBTP)",
              float(m["input_i"]), float(m["input_tp"]))
