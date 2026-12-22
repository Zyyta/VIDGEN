"""Génère les effets (assets/sfx/) et les ambiances de décor (assets/ambiance/), par synthèse : licence, les nôtres.

    uv run python tools/make_sfx.py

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


# --- outils ------------------------------------------------------------------
def tt(d: float) -> np.ndarray: return np.arange(int(SR * d)) / SR
def tone(f, d: float) -> np.ndarray: return np.sin(2 * np.pi * np.cumsum(np.broadcast_to(f, len(tt(d)))) / SR)


def band(n: int, lo: float, hi: float, seed: int, slope: float = 0.0) -> np.ndarray:
    """Bruit limité à [lo, hi] Hz, calculé en anneau : il boucle sans couture. Écart type 1."""
    f = np.fft.rfftfreq(n, 1 / SR)
    g = 1 / np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** 6) / np.sqrt(1 + (f / hi) ** 6) * np.maximum(f, 20.0) ** slope
    x = np.fft.irfft(np.fft.rfft(np.random.default_rng(seed).standard_normal(n)) * g, n)
    return x / x.std()


def at(buf: np.ndarray, x: np.ndarray, t: float, g: float = 1.0) -> None:
    i = int(t * SR); x = x[:max(0, len(buf) - i)]; buf[i:i + len(x)] += g * x


def horn(f, d: float, partials: int = 8, k: float = 1.3) -> np.ndarray:
    """Cuivre de dessin animé : harmoniques en 1/n^k."""
    return sum(tone(np.asarray(f) * h, d) / h ** k for h in range(1, partials + 1))


# --- effets --------------------------------------------------------------------
def boing(d: float = 0.8):
    t = tt(d); f = 190 + 130 * np.exp(-t * 3) * np.sin(2 * np.pi * 13 * t) + 60 * t
    return (tone(f, d) + .4 * tone(2 * f, d) + .2 * tone(3 * f, d)) * np.exp(-t * 4.5)


def pouf(d: float = 0.7):
    t = tt(d); return band(len(t), 150, 2600, 3) * np.minimum(1, t / .012) * np.exp(-t * 8) + .8 * tone(110 * np.exp(-t * 9) + 50, d) * np.exp(-t * 12)


def gloups(d: float = 0.45):
    t = tt(d); x = np.zeros(len(t))
    for a, f0, f1, g in ((0, 420, 170, 1), (.17, 230, 620, .8)):
        u = tt(.16); at(x, tone(f0 + (f1 - f0) * (u / .16) ** 1.5, .16) * np.sin(np.pi * u / .16) ** 1.2, a, g)
    return x


def tada(d: float = 1.5):
    x = np.zeros(int(SR * d))
    for a, l, notes in ((0, .16, (67, 71, 74)), (.2, 1.25, (72, 76, 79, 84))):
        u = tt(l); e = np.minimum(1, u / .015) * np.minimum(1, (l - u) / .12) * (.6 + .4 * np.exp(-u * 5))
        for m in notes: at(x, horn(440 * 2 ** ((m - 69) / 12) * (1 + .003 * np.sin(2 * np.pi * 5.5 * u)), l) * e, a)
    return x


def rate(d: float = 1.9):
    x = np.zeros(int(SR * d))
    for i, m in enumerate((58, 57, 56, 55)):
        l = .32 if i < 3 else .85; u = tt(l)
        f = 440 * 2 ** ((m - 69) / 12) * (1 + (.03 if i == 3 else .006) * np.sin(2 * np.pi * 6 * u)); e = np.minimum(1, u / .03) * np.minimum(1, (l - u) / .08)
        at(x, horn(f, l, 7, 1.1) * e * (.65 + .35 * np.sin(np.pi * u / l)), i * .34)
    return x


def tic_tac(d: float = 2.0):
    x = np.zeros(int(SR * d)); u = tt(.05)
    for i in range(4): at(x, (tone(2300 if i % 2 == 0 else 1700, .05) + .5 * band(len(u), 2000, 7000, 5 + i)) * np.exp(-u * 130), i * .5 + .01)
    return x


def battement(d: float = 1.8):
    x = np.zeros(int(SR * d))
    for b in (0, .9):
        for a, g in ((0, 1), (.22, .7)):
            u = tt(.3); at(x, (tone(75 * np.exp(-u * 6) + 45, .3) + .35 * tone(150 * np.exp(-u * 6) + 90, .3)) * np.minimum(1, u / .006) * np.exp(-u * 14), b + a, g)
    return x


def boum(d: float = 1.6):
    t = tt(d); return np.tanh(2.2 * tone(120 * np.exp(-t * 7) + 42, d) * np.exp(-t * 3.2)) + .5 * band(len(t), 60, 900, 7) * np.exp(-t * 9)


def montee(d: float = 1.6):
    t = tt(d); u = t / d; lo, hi = band(len(t), 200, 900, 8), band(len(t), 1500, 7000, 9)
    return ((1 - u) * lo + u * hi) * u ** 2.2 + .5 * tone(180 * 2 ** (2.3 * u), d) * u ** 1.6


def scratch(d: float = 0.6):
    t = tt(d); v = np.abs(np.sin(2 * np.pi * 2.6 * t)) ** .7 * np.exp(-t * 2)
    return band(len(t), 500, 5000, 10) * v * (.6 + .4 * np.sign(tone(300 + 1500 * v, d))) + .5 * tone(200 + 1700 * v, d) * v


def plouf(d: float = 1.0):
    t = tt(d); x = band(len(t), 400, 5000, 11) * np.minimum(1, t / .005) * np.exp(-t * 10) + tone(95 * np.exp(-t * 6) + 60, d) * np.exp(-t * 9)
    for i, a in enumerate((.2, .31, .39, .52, .66)):
        u = tt(.09); at(x, tone(500 + 140 * i + 5000 * u, .09) * np.sin(np.pi * u / .09), a, .5 - .06 * i)
    return x


def croc(d: float = 0.5):
    x = np.zeros(int(SR * d)); r = np.random.default_rng(12)
    for i in range(26):
        a = r.choice((.0, .17)) + abs(r.normal(0, .035)); u = tt(.02)
        at(x, band(len(u), 700, 6500, 40 + i) * np.exp(-u * r.uniform(150, 400)), a, r.uniform(.3, 1))
    return x


def grillon(d: float = 2.0):
    """Grillon solitaire : le silence gênant après une blague ratée."""
    x = np.zeros(int(SR * d))
    for b in (.05, .75, 1.45):
        for k in range(4): u = tt(.035); at(x, (tone(4300, .035) + .3 * tone(8600, .035)) * np.sin(np.pi * u / .035) ** 2, b + k * .055, .6 + .13 * k)
    return x


def scintille(d: float = 1.4):
    x = np.zeros(int(SR * d)); r = np.random.default_rng(13)
    for i, m in enumerate((84, 88, 91, 96, 93, 98, 103, 100, 108)):
        u = tt(.6); f = 440 * 2 ** ((m - 69) / 12); at(x, (tone(f, .6) + .3 * tone(2.76 * f, .6) * np.exp(-u * 10)) * np.exp(-u * 8), i * .075 + r.uniform(0, .015), 1 - .06 * i)
    return x


def buzzer(d: float = 0.7):
    t = tt(d); return np.tanh(1.5 * (horn(146, d, 12, .8) + horn(155, d, 12, .8))) * np.minimum(1, t / .008) * np.minimum(1, (d - t) / .04)


def glisse(d: float = 0.9):
    t = tt(d); return tone(1750 * 2 ** (-2.1 * (t / d) ** 1.3) * (1 + .012 * np.sin(2 * np.pi * 7 * t)), d) * np.minimum(1, t / .02) * np.minimum(1, (d - t) / .15)


def level(x: np.ndarray, target: float = -17.0) -> np.ndarray:
    """Même niveau perçu pour tous les effets (−17 LUFS), sans dépasser −1 dBFS."""
    from vidpipe.mix import loudness
    x = x - x.mean(); g = 10 ** ((target - loudness(x, SR)) / 20)
    return x * min(g, 10 ** (-1 / 20) / np.max(np.abs(x)))


NEW = dict(boing=boing, pouf=pouf, gloups=gloups, tada=tada, rate=rate, tic_tac=tic_tac, battement=battement, boum=boum,
           montee=montee, scratch=scratch, plouf=plouf, croc=croc, grillon=grillon, scintille=scintille, buzzer=buzzer, glisse=glisse)


# --- ambiances : boucles stéréo de 24 s, écrites en anneau ----------------------------------
LOOP = 24.0
def ring(buf: np.ndarray, x: np.ndarray, t: float, g: float, pan: float) -> None:
    """Ajoute x en t ; pan de −1 (gauche) à 1 (droite), puissance constante."""
    i = (int(t * SR) + np.arange(len(x))) % len(buf); a = (pan + 1) * np.pi / 4
    np.add.at(buf[:, 0], i, x * g * np.cos(a)); np.add.at(buf[:, 1], i, x * g * np.sin(a))


def wind(lo: float, hi: float, seed: int, gust: float = .5) -> np.ndarray:
    n = int(SR * LOOP); t = np.arange(n) / n
    e = 1 + gust * (np.sin(2 * np.pi * 2 * t + seed) * .6 + np.sin(2 * np.pi * 5 * t + 2 * seed) * .4)      # cycles entiers : la boucle reste continue
    return np.stack([band(n, lo, hi, seed * 10 + c, -.5) * e for c in (0, 1)], 1)


def bird(r: np.random.Generator, f0: float) -> np.ndarray:
    x = np.zeros(int(SR * 1.2)); a = 0.0; up = r.choice((-1, 1))
    for _ in range(int(r.integers(2, 6))):
        d = r.uniform(.05, .14); u = tt(d); f = f0 * (1 + up * .22 * (u / d) + .05 * np.sin(2 * np.pi * 28 * u))
        at(x, tone(f, d) * np.sin(np.pi * u / d) ** 1.5, a, r.uniform(.6, 1)); a += d + r.uniform(.03, .1)
    return x


def birds(buf, seed, count, g):
    r = np.random.default_rng(seed); voices = [(r.uniform(2300, 4600), r.uniform(-.9, .9)) for _ in range(4)]
    for _ in range(count): f, p = voices[r.integers(4)]; ring(buf, bird(r, f), r.uniform(0, LOOP), g * r.uniform(.3, 1), p)


def crickets(buf, seed, g):
    r = np.random.default_rng(seed)
    for f, p, per in ((3900, -.7, .75), (4350, .6, .96), (4800, .1, 1.2)):      # LOOP est un multiple de chaque période
        for i in range(int(round(LOOP / per))):
            for k in range(3): u = tt(.04); ring(buf, tone(f, .04) * np.sin(np.pi * u / .04) ** 2, i * per + k * .06, g * r.uniform(.6, 1), p)


def owl(buf, t, g):
    for a, d in ((0, .28), (.45, .16), (.68, .55)):
        u = tt(d); ring(buf, (tone(390 * (1 - .06 * u / d), d) + .15 * tone(780, d)) * np.sin(np.pi * u / d), t + a, g, -.5)


def amb_jour(): b = wind(120, 1500, 1); birds(b, 21, 16, 1.6); return b
def amb_aube(): b = wind(120, 900, 2, .3) * .7; birds(b, 22, 44, 1.6); return b
def amb_soir(): b = wind(100, 900, 3); crickets(b, 23, .8); birds(b, 24, 4, .8); return b
def amb_nuit(): b = wind(80, 500, 4, .3) * .7; crickets(b, 25, 1.3); owl(b, 6, 1.4); owl(b, 17.5, .9); return b


def amb_feu():
    b = wind(60, 420, 5, .3) + .25 * wind(500, 3000, 6, .6); r = np.random.default_rng(26)
    for i in range(230): u = tt(.03); ring(b, band(len(u), 900, 8000, 300 + i) * np.exp(-u * r.uniform(200, 700)), r.uniform(0, LOOP), 3.5 * r.uniform(.1, 1) ** 2, r.uniform(-.5, .5))
    return b


AMB = dict(foret_jour=amb_jour, foret_aube=amb_aube, foret_soir=amb_soir, foret_nuit=amb_nuit, foret_feu=amb_feu)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(OUT.parent.parent))
    OUT.mkdir(parents=True, exist_ok=True); (OUT.parent / "ambiance").mkdir(exist_ok=True)
    for name, fn in {"whoosh": whoosh, "pop": pop, "ding": ding}.items():
        sf.write(OUT / f"{name}.wav", fn().astype(np.float32), SR, subtype="PCM_16")
    for name, fn in NEW.items():
        x = level(_fade(np.array(fn()), 4)); sf.write(OUT / f"{name}.wav", x.astype(np.float32), SR, subtype="PCM_16"); print(f"{name} {len(x) / SR:.2f} s")
    for name, fn in AMB.items():
        x = fn(); x = (x / np.max(np.abs(x)) * .7).astype(np.float32)
        with sf.SoundFile(OUT.parent / "ambiance" / f"{name}.ogg", "w", SR, 2, format="OGG", subtype="VORBIS") as f:      # par blocs : libsndfile plante sur un gros bloc Vorbis
            for i in range(0, len(x), 4096): f.write(x[i:i + 4096])
        print("ambiance", name)
