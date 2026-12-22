"""Compose deux boucles musicales originales par synthèse (aucun droit tiers, aucun échantillon).

    uv run python tools/make_music.py   →  assets/music/joyeux.wav, assets/music/mystere.wav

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


TRACKS = {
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
