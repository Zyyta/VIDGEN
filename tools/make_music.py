"""Compose les boucles musicales originales par synthèse (aucun droit tiers, aucun échantillon).

    uv run python tools/make_music.py   →  assets/music/{joyeux,mystere,malicieux,suspense}.wav

Chaque note est écrite « en anneau » (ce qui dépasse la fin revient au début) : la boucle est sans couture.
"""
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000
OUT = Path(__file__).resolve().parent.parent / "assets" / "music"


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def add(buf: np.ndarray, x: np.ndarray, t: float, gain: float) -> None:
    idx = (int(t * SR) + np.arange(len(x))) % len(buf)
    np.add.at(buf, idx, gain * x)


def marimba(m: float, d: float = 0.7) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    f = hz(m)
    x = np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + 0.35 * np.sin(2 * np.pi * 3.93 * f * t) * np.exp(-t * 22)
    return x * np.minimum(1, t / 0.003)


def bass(m: float, d: float) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    f = hz(m)
    x = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)
    return x * np.minimum(1, t / 0.01) * np.minimum(1, (d - t) / 0.06) * np.exp(-t * 1.5)


def pad(m: float, d: float) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    x = sum(np.sin(2 * np.pi * hz(m + c) * t + p) for c, p in ((-0.06, 0), (0, 1.1), (0.06, 2.3)))
    return x / 3 * np.clip(np.minimum(t / 0.5, (d - t) / 0.5), 0, 1)


def shaker(rng: np.random.Generator) -> np.ndarray:
    n = int(SR * 0.05)
    return np.diff(rng.standard_normal(n + 1)) * np.exp(-np.arange(n) / SR * 90)


def kick() -> np.ndarray:
    t = np.arange(int(SR * 0.22)) / SR
    return np.sin(2 * np.pi * np.cumsum(50 + 90 * np.exp(-t * 35)) / SR) * np.exp(-t * 16)


def song(bpm: float, chords: list[tuple[int, ...]], arp: list[int], swing_fx: bool, seed: int) -> np.ndarray:
    beat = 60 / bpm
    rng = np.random.default_rng(seed)
    buf = np.zeros(int(round(len(chords) * 4 * beat * SR)))
    for bar, ch in enumerate(chords):
        t0 = bar * 4 * beat
        for note in ch:
            add(buf, pad(note, 4 * beat + 0.5), t0, 0.10)
        for b in (0, 2):
            add(buf, bass(ch[0] - 24, 1.7 * beat), t0 + b * beat, 0.35)
        for i, deg in enumerate(arp):
            if deg < 0 or rng.random() < 0.08:
                continue
            octave, k = divmod(deg, len(ch))
            add(buf, marimba(ch[k] + 12 * octave + 12), t0 + i * beat / 2, 0.20 * rng.uniform(0.8, 1.1))
        if swing_fx:
            for b in range(4):
                add(buf, kick(), t0 + b * beat, 0.30 if b % 2 == 0 else 0.16)
                add(buf, shaker(rng), t0 + (b + 0.5) * beat, 0.05)
    return buf / np.max(np.abs(buf)) * 10 ** (-3 / 20)


def pizz(m: float, d: float = 0.35) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    x = sum(np.sin(2 * np.pi * h * hz(m) * t) / h * np.exp(-t * (9 + 6 * h)) for h in range(1, 7))
    return x * np.minimum(1, t / 0.002)


def clarinet(m: float, d: float) -> np.ndarray:
    t = np.arange(int(SR * d)) / SR
    x = sum(np.sin(2 * np.pi * h * hz(m) * t) / h ** 1.4 for h in (1, 3, 5, 7))
    return x * np.minimum(1, t / 0.02) * np.minimum(1, (d - t) / 0.05)


def ring_buffer(bars: int, bpm: float) -> tuple[np.ndarray, float]:
    beat = 60 / bpm
    return np.zeros(int(round(bars * 4 * beat * SR))), beat


def malicieux() -> np.ndarray:
    """Pas de loup : pizzicati chromatiques en la mineur, clarinette narquoise, claquements de doigts."""
    buf, beat = ring_buffer(8, 104)
    rng = np.random.default_rng(3)
    for bar, root in enumerate((57, 57, 62, 64, 57, 57, 53, 64)):
        t0 = bar * 4 * beat
        for b, iv in enumerate((0, 7, 3, 6)):                     # la quinte diminuée fait la grimace
            add(buf, pizz(root - 12 + iv, 0.5), t0 + b * beat, 0.55)
            add(buf, pizz(root + 12 + (3 if b % 2 else 0)), t0 + (b + 0.5) * beat, 0.22)
        for b in (1, 3):
            add(buf, shaker(rng), t0 + b * beat, 0.10)
        if bar % 2:                                              # réponse de la clarinette une mesure sur deux
            for off, iv, d in ((0, 12, .5), (.67, 11, .3), (1, 10, .5), (1.67, 9, .3), (2, 8, .9)):
                add(buf, clarinet(root + iv, d * beat), t0 + off * beat, 0.16)
    return buf / np.max(np.abs(buf)) * 10 ** (-3 / 20)


def suspense() -> np.ndarray:
    """Battement sourd, ostinato serré qui monte d'un demi-ton, nappes en mineur."""
    buf, beat = ring_buffer(8, 92)
    for bar, root in enumerate((50, 50, 51, 51, 50, 50, 53, 49)):
        t0 = bar * 4 * beat
        for iv in (0, 3, 7, 12):
            add(buf, pad(root + iv, 4 * beat + 0.5), t0, 0.11)
        for b in (0, 0.5, 2, 2.5):
            add(buf, kick(), t0 + b * beat, 0.32 if b % 1 == 0 else 0.18)
        for i in range(16):
            add(buf, pizz(root + 12 + (0, 0, 3, 0, 1, 0, 3, 7)[i % 8], 0.2), t0 + i * beat / 4, 0.16 + 0.10 * (i % 4 == 0))
    return buf / np.max(np.abs(buf)) * 10 ** (-3 / 20)


TRACKS = {
    "malicieux": malicieux,
    "suspense": suspense,
    # do majeur : I–vi–IV–V, deux fois avec variation
    "joyeux": lambda: song(112, [(60, 64, 67), (57, 60, 64), (53, 57, 60), (55, 59, 62),
                                 (60, 64, 67), (64, 67, 71), (53, 57, 60), (55, 59, 62)],
                           [0, 2, 3, 2, 4, 2, 3, -1], True, 1),
    # ré mineur, lent et flottant
    "mystere": lambda: song(84, [(62, 65, 69), (58, 62, 65), (55, 58, 62), (57, 61, 64)] * 2,
                            [0, -1, 2, 4, -1, 3, 5, -1], False, 2),
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in TRACKS.items():
        x = fn()
        sf.write(OUT / f"{name}.wav", x.astype(np.float32), SR, subtype="PCM_16")
        print(f"ecrit {name}.wav ({len(x) / SR:.1f} s)")
