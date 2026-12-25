"""Tests rapides des modules audio / sous-titres / assemblage.

Lancer : ``uv run python -m pytest tests/test_audio.py -m "not slow"`` (≈ 10 s)
ou sans filtre pour inclure faster-whisper (télécharge le modèle au premier lancement).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from vidpipe import assemble as AS
from vidpipe import lipsync as L
from vidpipe import mix as M
from vidpipe import subs_ass as S
from vidpipe import tts as T
from vidpipe import words as W

ROOT = Path(__file__).resolve().parents[1]
SIWIS = {"engine": "piper", "model": "assets/voices/fr_FR-siwis-medium.onnx"}
HAS_FFMPEG = shutil.which("ffmpeg") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg absent du PATH")


def _contiguous(cues: list[dict], duration: float) -> None:
    assert cues, "aucun cue"
    assert cues[0]["start"] == 0.0
    assert abs(cues[-1]["end"] - duration) < 2e-3
    for a, b in zip(cues, cues[1:]):
        assert a["end"] == b["start"]
        assert a["value"] != b["value"]
    assert all(c["end"] > c["start"] and c["value"] in "ABCDEFGHX" for c in cues)


@pytest.fixture(scope="module")
def siwis_wav(tmp_path_factory) -> tuple[Path, float]:
    out = tmp_path_factory.mktemp("tts") / "line.wav"
    dur = T.synthesize_line("Sur Vénus, un jour dure plus longtemps qu'une année.", SIWIS, out)
    return out, dur


# ---------------------------------------------------------------- tts
def test_synthesize_piper(siwis_wav):
    wav, dur = siwis_wav
    assert dur > 1.0
    info = sf.info(str(wav))
    assert info.channels == 1 and info.subtype == "PCM_16" and info.samplerate == 22050
    audio, _ = sf.read(str(wav))
    assert abs(20 * np.log10(np.max(np.abs(audio))) - T.PEAK_TARGET_DB) < 0.2


def test_trim_and_normalize_pure():
    sr = 16000
    sig = np.concatenate([np.zeros(sr), 0.3 * np.sin(np.linspace(0, 2000, sr)), np.zeros(sr // 2)])
    out = T.trim_silence(sig.astype(np.float32), sr)
    assert abs(len(out) / sr - (1.0 + 2 * T.TRIM_KEEP_S)) < 0.02
    assert abs(np.max(np.abs(T.normalize_peak(out, -1.0))) - 10 ** (-1 / 20)) < 1e-4


def test_chatterbox_not_implemented(tmp_path):
    with pytest.raises(NotImplementedError, match="chatterbox"):
        T.synthesize_line("Bonjour", {"engine": "chatterbox"}, tmp_path / "x.wav")


# ---------------------------------------------------------------- lipsync
def test_mouth_cues_contiguous(siwis_wav, tmp_path):
    wav, dur = siwis_wav
    cues = L.mouth_cues(wav, tmp_path / "cues.json")
    _contiguous(cues, dur)
    data = json.loads((tmp_path / "cues.json").read_text(encoding="utf-8"))
    assert data["mouthCues"] == cues


def test_rms_fallback_contiguous(siwis_wav):
    wav, dur = siwis_wav
    audio, sr = sf.read(str(wav), dtype="float32")
    cues = L.rms_cues(audio, sr)
    _contiguous(cues, dur)
    assert {"B", "C", "D"} <= {c["value"] for c in cues}


def test_rms_fallback_silences():
    sr = 16000
    t = np.arange(sr) / sr
    tone = (0.5 * np.sin(2 * np.pi * 200 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)
    sig = np.concatenate([np.zeros(sr // 2), tone, np.zeros(sr // 5), tone, np.zeros(sr)]).astype(np.float32)
    cues = L.rms_cues(sig, sr)
    _contiguous(cues, len(sig) / sr)
    vals = [c["value"] for c in cues]
    assert vals[0] == "X" and vals[-1] == "X"
    assert "A" in vals            # pause interne de 0,2 s → lèvres closes


def test_sanitize_cues_fills_gaps():
    cues = L.sanitize_cues([{"start": 0.1, "end": 0.3, "value": "B"},
                            {"start": 0.25, "end": 0.5, "value": "B"},
                            {"start": 0.7, "end": 9.0, "value": "Z"}], 1.0)
    assert [c["value"] for c in cues] == ["X", "B", "X"]
    _contiguous(cues, 1.0)


# ---------------------------------------------------------------- words
SAY = "Sur Vénus, un jour dure deux cent vingt-cinq jours terrestres. Vraiment ?"
TEXT = "Sur Vénus, 1 jour dure 225 jours terrestres. Vraiment ?"


def _check_words(words, text, duration):
    assert [w["text"] for w in words] == W.display_words(text)
    prev = 0.0
    for w in words:
        assert prev - 1e-9 <= w["start"] < w["end"] <= duration + 1e-3      # les temps sont arrondis à la milliseconde
        prev = w["end"]


def test_display_words_punctuation():
    assert W.display_words("Vraiment ? « Oui » l'année") == ["Vraiment ?", "« Oui »", "l'année"]
    assert W.norm_subtokens("Vingt-cinq, l'Œuvre") == ["vingt", "cinq", "l", "oeuvre"]


def test_align_225_with_digits():
    # Whisper écrit souvent les nombres en chiffres : « 225 » pour « deux cent vingt-cinq »
    rec = [("Sur", 0.0, 0.26), ("Vénus,", 0.26, 0.78), ("un", 0.9, 1.02), ("jour", 1.02, 1.2),
           ("dure", 1.2, 1.48), ("225", 1.48, 2.26), ("jours", 2.26, 2.36),
           ("terrestres.", 2.36, 3.04), ("Vraiment", 3.5, 3.9), ("?", 3.9, 3.95)]
    words = W.align_words([{"word": w, "start": s, "end": e} for w, s, e in rec], SAY, TEXT, 4.0)
    _check_words(words, TEXT, 4.0)
    d = {w["text"]: w for w in words}
    assert d["225"]["start"] == pytest.approx(1.48) and d["225"]["end"] == pytest.approx(2.26)
    assert d["1"]["start"] == pytest.approx(0.9)
    assert d["Vraiment ?"]["end"] == pytest.approx(3.9)


def test_align_225_spelled_out_and_missing_word():
    # Whisper écrit les nombres en lettres et oublie « jours » : interpolation du trou
    rec = [("Sur", 0.0, 0.26), ("Vénus", 0.26, 0.78), ("un", 0.9, 1.02), ("jour", 1.02, 1.2),
           ("dure", 1.2, 1.48), ("deux", 1.48, 1.68), ("cent", 1.68, 1.84),
           ("vingt-cinq", 1.84, 2.26), ("terrestres", 2.5, 3.04), ("vraiment", 3.5, 3.9)]
    words = W.align_words([{"word": w, "start": s, "end": e} for w, s, e in rec], SAY, TEXT, 4.0)
    _check_words(words, TEXT, 4.0)
    d = {w["text"]: w for w in words}
    assert d["225"]["start"] == pytest.approx(1.48) and d["225"]["end"] == pytest.approx(2.26)
    assert d["jours"]["start"] >= 2.26 - 1e-6 and d["jours"]["end"] <= 2.5 + 1e-6


def test_proportional_fallback_uses_say():
    words = W.proportional_words(TEXT, 4.0, SAY)
    _check_words(words, TEXT, 4.0)
    d = {w["text"]: w for w in words}
    assert d["225"]["end"] - d["225"]["start"] > 4 * (d["1"]["end"] - d["1"]["start"])
    assert words[-1]["end"] == pytest.approx(4.0)


@pytest.mark.slow
def test_word_times_whisper(siwis_wav):
    wav, dur = siwis_wav
    text = "Sur Vénus, 1 jour dure plus longtemps qu'1 année."
    words = W.word_times(wav, "Sur Vénus, un jour dure plus longtemps qu'une année.", text)
    _check_words(words, text, dur)
    assert W.LAST_STATS.get("match", 0) > 0.6


# ---------------------------------------------------------------- subs
def _fake_timeline(tmp: Path, wav: Path | None = None, dur: float = 4.0) -> dict:
    words = W.proportional_words(TEXT, 3.5, SAY)
    return {
        "video_id": "t", "fps": 30, "resolution": [1080, 1920], "duration": dur, "total_frames": round(dur * 30),
        "music": None, "captions": {"style": "tiktok_bold", "words_per_screen": 3},
        "shots": [{"id": "s1", "start": 0.0, "end": dur, "overlay": {"text": "1 JOUR > 1 AN ?! {x} \\n", "style": "hook"},
                   "sfx": [{"id": "missing", "file": "assets/sfx/nope.wav", "time": 0.0}]}],
        "lines": [{"index": 0, "text": TEXT, "say": SAY, "emphasis": ["1 jour"], "start": 0.2,
                   "end": 3.7, "duration": 3.5, "wav": str(wav) if wav else None, "words": words}],
    }


def test_write_ass_valid(tmp_path):
    out = tmp_path / "subs.ass"
    S.write_ass(_fake_timeline(tmp_path), out)
    txt = out.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in txt and "PlayResY: 1920" in txt
    assert "Style: tiktok_bold,Montserrat ExtraBold," in txt
    dlg = [l for l in txt.splitlines() if l.startswith("Dialogue:")]
    caps = [l for l in dlg if ",tiktok_bold," in l]
    assert len(caps) == len(W.display_words(TEXT))          # un évènement par mot actif
    assert any(",hook," in l for l in dlg)
    # temps croissants, sans chevauchement
    def cs(t): h, m, s = t.split(":"); return round((int(h) * 3600 + int(m) * 60 + float(s)) * 100)
    spans = [(cs(l.split(",")[1]), cs(l.split(",")[2])) for l in caps]
    assert all(e > s for s, e in spans) and all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    acc = S.ass_color(S.ACCENT)
    # « 1 jour » gardé dans le même groupe (Sur Vénus, 1 jour) ; accent seulement si inactif
    assert S.ass_color(S.ACTIVE) in caps[0] and caps[0].count(acc) == 2
    assert caps[2].count(acc) == 1 and caps[4].count(acc) == 0
    assert r"\t(0,80,\fscx100\fscy100)" in caps[0] and r"\t(" not in caps[1]
    hook = next(l for l in dlg if ",hook," in l)
    assert r"\{x\}" in hook and "\\⁠n" in hook          # accolades et antislash échappés


def test_ass_helpers():
    assert S.ass_time(S.to_cs(3725.456)) == "1:02:05.46"
    assert S.rgb_hex_to_ass("#FFD400") == S.ACTIVE
    assert S.rgb_hex_to_ass("#FF4FA3") == S.ACCENT
    words = [S.Word(t, i * 0.3, i * 0.3 + 0.25) for i, t in enumerate("Un deux. Trois quatre cinq six".split())]
    assert [len(g.words) for g in S.group_words(words, 3)] == [2, 3, 1]


# ---------------------------------------------------------------- mix
def test_duck_gain_pure():
    sr = 8000
    voice = np.zeros(sr * 2, dtype=np.float32)
    voice[sr // 2: sr] = 0.5
    g = M.duck_gain(voice, sr)
    assert g[0] == pytest.approx(1.0)
    assert 20 * np.log10(g[int(0.95 * sr)]) == pytest.approx(M.DUCK_DB, abs=0.3)
    assert g[-1] > 0.95


@needs_ffmpeg
def test_mix_audio_duration(siwis_wav, tmp_path):
    wav, dur = siwis_wav
    tl = _fake_timeline(tmp_path, wav, dur=dur + 1.0)
    out = tmp_path / "mix.wav"
    M.mix_audio(tl, out)
    info = sf.info(str(out))
    assert info.samplerate == 48000 and info.channels == 2 and info.subtype == "PCM_16"
    assert info.duration == pytest.approx(dur + 1.0, abs=0.01)


# ---------------------------------------------------------------- assemble
@pytest.mark.slow
@needs_ffmpeg
def test_assemble_small(siwis_wav, tmp_path):
    wav, dur = siwis_wav
    vdir = tmp_path / "vid"
    (vdir / "frames").mkdir(parents=True)
    n = int(round(dur * 30))
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x4060a0:s=270x480:r=30:d={n / 30}",
                    "-frames:v", str(n), str(vdir / "frames" / "%04d.png")], check=True)
    tl = _fake_timeline(tmp_path, wav, dur=n / 30)
    tl["resolution"] = [270, 480]
    S.write_ass(tl, vdir / "subs.ass")
    M.mix_audio(tl, vdir / "mix.wav")
    AS.assemble(vdir, 30, vdir / "final.mp4")
    info = AS.probe(vdir / "final.mp4")
    assert (info["width"], info["height"]) == (270, 480) and info["has_audio"]
    assert info["duration"] == pytest.approx(n / 30, abs=0.1)


def test_relative_fontsdir():
    rel = AS.relative_fontsdir(ROOT / "assets" / "fonts", ROOT / "out" / "proto")
    assert rel == "../../assets/fonts"
    cmd = AS.build_ffmpeg_cmd(30, "frames/%04d.png", Path("x.mp4"), "subs.ass", rel, "mix.wav")
    assert "ass=subs.ass:fontsdir=../../assets/fonts" in cmd
    assert re.search(r"libx264", " ".join(cmd)) and "+faststart" in cmd


# ---------------------------------------------------------------- replis via l'API publique
def test_mouth_cues_fallback_without_rhubarb(siwis_wav, tmp_path, monkeypatch):
    wav, dur = siwis_wav
    monkeypatch.setattr(L, "RHUBARB", tmp_path / "absent.exe")
    cues = L.mouth_cues(wav, tmp_path / "cues.json")
    _contiguous(cues, dur)
    data = json.loads((tmp_path / "cues.json").read_text(encoding="utf-8"))
    assert data["metadata"]["source"] == "rms"


def test_word_times_fallback_on_error(siwis_wav, monkeypatch):
    wav, dur = siwis_wav
    def boom(*a, **k):
        raise RuntimeError("whisper en panne")
    monkeypatch.setattr(W, "transcribe_words", boom)
    words = W.word_times(wav, SAY, TEXT)
    _check_words(words, TEXT, dur)
    assert words[0]["start"] == 0.0 and words[-1]["end"] == pytest.approx(dur, abs=1e-3)


def test_word_times_fallback_on_garbage(siwis_wav, monkeypatch):
    wav, dur = siwis_wav
    garbage = [{"word": " Zha", "start": 0.0, "end": 0.5}, {"word": " zha", "start": 0.5, "end": 1.0}]
    monkeypatch.setattr(W, "transcribe_words", lambda *a, **k: garbage)
    words = W.word_times(wav, SAY, TEXT)
    _check_words(words, TEXT, dur)
    assert W.LAST_STATS["match"] < 0.3
    assert words[-1]["end"] == pytest.approx(dur, abs=1e-3)
