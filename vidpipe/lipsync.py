"""Lip-sync : formes de bouche (« mouth cues ») d'une réplique.

Source principale : Rhubarb Lip Sync 1.14 avec le reconnaisseur ``phonetic``
(indépendant de la langue). L'option ``-d dialog.txt`` n'est PAS passée : elle ne sert
qu'au reconnaisseur PocketSphinx (anglais, dictionnaire + G2P anglais) ; vérifié
empiriquement, la sortie ``-r phonetic`` est identique au caractère près avec ou sans.

Repli (Rhubarb absent ou en échec) : lip-sync par enveloppe RMS (numpy).

Dans les deux cas, les cues sont assainis : contigus, triés, de 0 à la durée exacte
du WAV, voisins identiques fusionnés. Temps relatifs au début de la réplique.
"""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

_LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
RHUBARB = ROOT / "tools" / "rhubarb" / "rhubarb.exe"
SHAPES = set("ABCDEFGHX")

# Paramètres du repli RMS
FALLBACK_HOP_S = 1.0 / 30.0     # une valeur par image à 30 i/s
SILENCE_REL_DB = -38.0          # sous ce niveau (relatif au max) : silence
B_QUANTILE = 0.30               # 30 % des trames parlées les plus faibles → B (peu ouverte)
C_QUANTILE = 0.75               # jusqu'à 75 % → C ; le quart le plus fort → D (grande ouverture)
B_REL_DB = -24.0                # tout ce qui est < max − 24 dB est au plus B
C_REL_DB = -12.0                # le seuil B/C ne dépasse pas max − 12 dB
D_REL_DB = -6.0                 # le seuil C/D ne dépasse pas max − 6 dB
SILENCE_ABS_DB = -55.0          # plancher absolu : en dessous, toujours silence
SHORT_PAUSE_S = 0.30            # silence interne plus court → A (lèvres closes), sinon X
MIN_CUE_FRAMES = 2              # segments plus courts fusionnés avec un voisin


# ---------------------------------------------------------------------------
# Fonctions pures
# ---------------------------------------------------------------------------

def sanitize_cues(cues: list[dict], duration: float, ndigits: int = 3) -> list[dict]:
    """Rend une liste de cues contiguë, triée, couvrant exactement [0, duration].

    - valeurs inconnues → ``X`` ; cues hors durée rognés ; trous comblés par ``X`` ;
    - le premier cue démarre à 0, le dernier finit à ``duration`` ;
    - voisins de même valeur fusionnés, cues de durée nulle supprimés.
    """
    duration = round(max(0.0, float(duration)), ndigits)
    if duration <= 0:
        return []
    items: list[tuple[float, float, str]] = []
    for c in sorted(cues, key=lambda c: float(c["start"])):
        s = max(0.0, float(c["start"]))
        e = min(duration, float(c["end"]))
        v = str(c.get("value", "X")).upper()
        if v not in SHAPES:
            v = "X"
        if e > s:
            items.append((s, e, v))

    out: list[list] = []
    t = 0.0
    for s, e, v in items:
        if s > t + 1e-6:                      # trou → bouche au repos
            out.append([t, s, "X"])
        elif s < t:                            # chevauchement → on décale le début
            s = t
            if e <= s:
                continue
        out.append([s, e, v])
        t = e
    if t < duration - 1e-6:
        out.append([t, duration, "X"])

    merged: list[list] = []
    for s, e, v in out:
        s, e = round(s, ndigits), round(e, ndigits)
        if merged:
            s = merged[-1][1]                  # contiguïté stricte après arrondi
        if e <= s:
            continue
        if merged and merged[-1][2] == v:
            merged[-1][1] = e
        else:
            merged.append([s, e, v])
    if merged:
        merged[0][0] = 0.0
        merged[-1][1] = duration
    return [{"start": s, "end": e, "value": v} for s, e, v in merged]


def rms_levels_db(audio: np.ndarray, sr: int, hop_s: float = FALLBACK_HOP_S) -> np.ndarray:
    """Enveloppe RMS (dBFS) sur des fenêtres de ``hop_s`` (une par image), lissée.

    Lissage : moyenne pondérée [1, 2, 1] / 4 sur l'énergie, pour éviter le papillotement
    sans retarder l'ouverture de la bouche.
    """
    hop = max(1, int(round(sr * hop_s)))
    n = int(np.ceil(len(audio) / hop))
    if n == 0:
        return np.zeros(0)
    padded = np.zeros(n * hop, dtype=np.float64)
    padded[: len(audio)] = audio
    energy = np.mean(padded.reshape(n, hop) ** 2, axis=1)
    if n >= 3:
        k = np.array([1.0, 2.0, 1.0]) / 4.0
        energy = np.convolve(np.pad(energy, 1, mode="edge"), k, mode="valid")
    return 10.0 * np.log10(np.maximum(energy, 1e-12))


def levels_to_shapes(levels_db: np.ndarray) -> list[str]:
    """Classe chaque trame : silence (``_``), B, C ou D.

    Silence : niveau < max + ``SILENCE_REL_DB`` ou < ``SILENCE_ABS_DB``.
    Trames parlées : seuils adaptatifs = quantiles de leur propre distribution
    (``B_QUANTILE`` / ``C_QUANTILE``), bornés par des écarts minimaux au max
    (``B_REL_DB`` / ``C_REL_DB``) pour qu'un signal très comprimé ne soit pas
    « grand ouvert » en permanence ni l'inverse.
    """
    if levels_db.size == 0:
        return []
    ref = float(np.max(levels_db))
    voiced = (levels_db >= ref + SILENCE_REL_DB) & (levels_db >= SILENCE_ABS_DB)
    if not voiced.any():
        return ["_"] * len(levels_db)
    v = levels_db[voiced]
    # sous t_b → B ; sous t_c → C ; sinon D
    t_b = max(min(float(np.quantile(v, B_QUANTILE)), ref + C_REL_DB), ref + B_REL_DB)
    t_c = max(min(float(np.quantile(v, C_QUANTILE)), ref + D_REL_DB), t_b)
    shapes: list[str] = []
    for lvl, is_v in zip(levels_db, voiced):
        if not is_v:
            shapes.append("_")
        elif lvl < t_b:
            shapes.append("B")
        elif lvl < t_c:
            shapes.append("C")
        else:
            shapes.append("D")
    return shapes


def _runs(seq: list[str]) -> list[list]:
    """[valeur, début, fin) des suites de valeurs identiques."""
    runs: list[list] = []
    for i, v in enumerate(seq):
        if runs and runs[-1][0] == v:
            runs[-1][2] = i + 1
        else:
            runs.append([v, i, i + 1])
    return runs


def shapes_to_cues(shapes: list[str], hop_s: float, duration: float) -> list[dict]:
    """Trames classées → cues : silences en X (bords, longues pauses) ou A (pauses courtes),
    segments trop courts absorbés par le voisin le plus long."""
    if not shapes:
        return sanitize_cues([], duration)
    runs = _runs(shapes)
    # 1) silences : X au début/à la fin et pour les longues pauses ; A pour les pauses brèves
    short = int(round(SHORT_PAUSE_S / hop_s))
    for k, r in enumerate(runs):
        if r[0] == "_":
            inner = 0 < k < len(runs) - 1
            r[0] = "A" if inner and (r[2] - r[1]) < short else "X"
    # 2) absorption des segments trop courts (< 2 images) par le plus long voisin parlé ;
    #    les X (repos) ne sont jamais absorbés ni absorbants
    changed = True
    while changed and len(runs) > 1:
        changed = False
        for k, r in enumerate(runs):
            if r[2] - r[1] >= MIN_CUE_FRAMES or r[0] == "X":
                continue
            left = runs[k - 1] if k > 0 else None
            right = runs[k + 1] if k + 1 < len(runs) else None
            cands = [n for n in (left, right) if n is not None and n[0] != "X"]
            if not cands:
                continue
            tgt = max(cands, key=lambda n: n[2] - n[1])
            r[0] = tgt[0]
            changed = True
        # refusion des voisins identiques
        fused: list[list] = []
        for r in runs:
            if fused and fused[-1][0] == r[0]:
                fused[-1][2] = r[2]
            else:
                fused.append(r)
        runs = fused
    cues = [{"start": r[1] * hop_s, "end": r[2] * hop_s, "value": r[0]} for r in runs]
    return sanitize_cues(cues, duration)


def rms_cues(audio: np.ndarray, sr: int, hop_s: float = FALLBACK_HOP_S) -> list[dict]:
    """Repli complet : signal → cues (X / A / B / C / D)."""
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    duration = len(audio) / sr
    return shapes_to_cues(levels_to_shapes(rms_levels_db(audio, sr, hop_s)), hop_s, duration)


# ---------------------------------------------------------------------------
# Sous-processus
# ---------------------------------------------------------------------------

def run_rhubarb(wav: Path, out_json: Path, timeout: float = 300.0) -> list[dict]:
    """Lance Rhubarb (reconnaisseur phonétique) et renvoie ``mouthCues`` brut."""
    if not RHUBARB.exists():
        raise FileNotFoundError(f"Rhubarb introuvable : {RHUBARB}")
    cmd = [
        str(RHUBARB), "-q", "-r", "phonetic", "-f", "json", "--extendedShapes", "GHX",
        "-o", str(out_json), str(wav),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if res.returncode != 0 or not out_json.exists():
        raise RuntimeError(f"Rhubarb a échoué ({res.returncode}) : {res.stderr.decode(errors='replace')[-600:]}")
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return list(data["mouthCues"])


def mouth_cues(wav: Path, out_json: Path, text: str | None = None) -> list[dict]:
    """Cues de bouche d'une réplique, écrits dans ``out_json`` (format Rhubarb JSON).

    ``text`` est accepté pour compatibilité mais non utilisé (voir docstring du module).
    """
    wav, out_json = Path(wav), Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    info = sf.info(str(wav))
    duration = info.frames / info.samplerate
    source = "rhubarb"
    try:
        cues = sanitize_cues(run_rhubarb(wav, out_json), duration)
    except Exception as exc:  # noqa: BLE001 — tout échec → repli
        _LOG.warning("Rhubarb indisponible (%s) : repli RMS pour %s", exc, wav.name)
        audio, sr = sf.read(str(wav), dtype="float32", always_2d=False)
        cues = rms_cues(audio, sr)
        source = "rms"
    payload = {
        "metadata": {"soundFile": wav.name, "duration": round(duration, 3), "source": source},
        "mouthCues": cues,
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return cues
