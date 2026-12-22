"""Génère des effets sonores procéduraux (licence : les nôtres) dans assets/sfx/.

whoosh : bruit blanc filtré passe-bande dont la fréquence centrale balaie 300 → 3000 Hz
pop    : impulsion sinusoïdale courte avec glissement de fréquence descendant
ding   : cloche (somme de partiels inharmoniques à décroissance exponentielle)
"""
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000
OUT = Path(__file__).resolve().parent.parent / "assets" / "sfx"


def _fade(x: np.ndarray, ms: float = 5) -> np.ndarray:
    n = int(SR * ms / 1000)
    x[:n] *= np.linspace(0, 1, n)
    x[-n:] *= np.linspace(1, 0, n)
    return x


def _norm(x: np.ndarray, peak_db: float = -3) -> np.ndarray:
    return x / np.max(np.abs(x)) * 10 ** (peak_db / 20)


def whoosh(d: float = 0.45) -> np.ndarray:
    n = int(SR * d)
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(n)
    # filtre résonant du 2e ordre à fréquence variable (balayage exponentiel)
    fc = 300 * (10 ** (np.linspace(0, 1, n)))
    q = 2.5
    y = np.zeros(n)
    y1 = y2 = x1 = x2 = 0.0
    for i in range(n):
        w0 = 2 * np.pi * fc[i] / SR
        alpha = np.sin(w0) / (2 * q)
        b0, b2 = alpha, -alpha
        a0, a1, a2 = 1 + alpha, -2 * np.cos(w0), 1 - alpha
        yi = (b0 * noise[i] + b2 * x2 - a1 * y1 - a2 * y2) / a0
        x2, x1 = x1, noise[i]
        y2, y1 = y1, yi
        y[i] = yi
    env = np.sin(np.linspace(0, np.pi, n)) ** 1.5
    return _fade(_norm(y * env))


def pop(d: float = 0.12) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    f = 900 * np.exp(-t * 25) + 250
    phase = 2 * np.pi * np.cumsum(f) / SR
    return _fade(_norm(np.sin(phase) * np.exp(-t * 40)))


def ding(d: float = 1.2) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    f0 = 1318.5  # mi6
    partials = [(1.0, 1.0, 3.0), (2.76, 0.5, 5.0), (5.40, 0.25, 8.0), (8.93, 0.12, 12.0)]
    x = sum(a * np.sin(2 * np.pi * f0 * r * t) * np.exp(-t * k) for r, a, k in partials)
    return _fade(_norm(x), ms=2)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in {"whoosh": whoosh, "pop": pop, "ding": ding}.items():
        sf.write(OUT / f"{name}.wav", fn().astype(np.float32), SR, subtype="PCM_16")
        print("écrit", OUT / f"{name}.wav")
