"""Build the edit clock from the recordings and synthesize stereo music and signal cues."""

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import gaussian_filter1d

base = Path(__file__).resolve().parent
work = Path(os.environ["W"])
sr = 48000
rng = np.random.default_rng(72)
if "--takes" in sys.argv:
    cues = {}
    subs = []
    clock = 0.68
    samples = []
    for name, words, pause, speed in json.loads((base / "story.json").read_text())[
        "lines"
    ]:
        rate, pcm = wavfile.read(work / (name + ".wav"))
        assert rate == sr
        x = pcm.astype("float32") / 32768
        samples.append((round(clock * sr), x))
        d = len(x) / sr
        cues[name] = {"t": round(clock, 4), "speech": round(d, 4), "pause": pause}
        print(name, round(clock, 2), round(d, 2))
        pieces = [words]
        if len(words) > 17:
            mid = min(
                [m.end() for m in re.finditer("[。？，]", words[:-1])],
                key=lambda i: abs(i - len(words) * 0.5),
            )
            guess = round(d * 100 * mid / len(words))
            power = (x[: len(x) // 480 * 480].reshape(-1, 480) ** 2).mean(1)
            power = gaussian_filter1d(power, 2)
            idx = np.arange(len(power))
            split = np.argmin(power + ((idx - guess) / 38) ** 2 * 0.003) / 100
            pieces = [words[:mid], words[mid:]]
        times = (
            [clock - 0.035]
            + ([clock + split] if len(pieces) > 1 else [])
            + [clock + d + min(0.16, pause * 0.55)]
        )
        for j, s in enumerate(pieces):
            subs.append([round(times[j], 3), round(times[j + 1], 3), s.rstrip("，。")])
        clock += d + pause
    length = math.ceil(clock)
    T = {k: v["t"] for k, v in cues.items()}
    T["end"] = length

    def stamp(t):
        mm, ms = divmod(round(t * 1000), 60000)
        return f"00:{mm:02d}:{ms // 1000:02d},{ms % 1000:03d}"

    (base / "horizon.zh-CN.srt").write_text(
        "".join(
            f"{i}\n{stamp(a)} --> {stamp(b)}\n{txt}\n\n"
            for i, (a, b, txt) in enumerate(subs, 1)
        ).rstrip()
        + "\n"
    )
    tx = np.arange(T["lamp"] + 0.35, T["line"], 1).tolist()
    rx = [T["remote"] + o for o in (0.48, 1.5, 2.8, 4.68, 7.18, 10.95)]
    local = np.arange(T["watch"] + 0.22, T["inside"], 1).tolist()
    timeline = {
        "length": length,
        "cues": cues,
        "subtitles": subs,
        "transmit": tx,
        "receive": rx,
        "local": local,
    }
    (base / "timing.json").write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2)
    )
    N = length * sr
    voice = np.zeros(N, np.float32)
    for i, x in samples:
        voice[i : i + len(x)] = x
else:
    timeline = json.loads((base / "timing.json").read_text())
    length = timeline["length"]
    T = {k: v["t"] for k, v in timeline["cues"].items()}
    T["end"] = length
    tx, rx, local = (timeline[k] for k in ("transmit", "receive", "local"))
    N = length * sr
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(base / "dialogue.flac"),
            "-ac",
            "1",
            "-ar",
            str(sr),
            "-f",
            "s16le",
            "-",
        ]
    )
    voice = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
    if len(voice) != N:
        raise ValueError("Narration and timing.json have different lengths")
bg = np.zeros((N, 2), np.float32)
fx = np.zeros_like(bg)


def play(target, sec, x, vol, pan=0):
    a = round(sec * sr)
    end = min(a + len(x), N)
    if a >= N:
        return
    sig = x[: end - a] * vol
    for ch, pos in enumerate([-1, 1]):
        target[a:end, ch] += sig * math.sqrt(1 + pos * pan)


def axis(seconds):
    return np.arange(round(sr * seconds), dtype=np.float64) / sr


def freq(note):
    return 440 * 2 ** ((note - 69) / 12)


tau = math.tau


def bell(t0, hz, level, pan=0, dur=1.8):
    t = axis(dur)
    y = (
        np.sin(tau * hz * t)
        + 0.22 * np.sin(tau * hz * 2.006 * t) * np.exp(-t * 6)
        + 0.09 * np.sin(tau * hz * 3.98 * t) * np.exp(-t * 14)
    )
    y *= np.exp(-t * 6 / dur) * (1 - np.exp(-260 * t))
    play(fx, t0, y, level, pan)
    play(fx, t0 + 0.29, y, level * 0.16, -pan - 0.12)


for i, t0 in enumerate(rx):
    bell(t0, 940 * 2 ** (-i * 0.32), 0.052 * 0.86**i, 0.18, 0.9 + i * 0.26)
for t0 in tx + local:
    bell(t0, 934, 0.035, -0.16, 0.65)
# E minor, Cmaj9, G6 and suspended D. Long detuned string swells, bowed low notes.
chords = [
    [28, 40, 47, 54, 55, 62],
    [24, 36, 43, 52, 59, 62],
    [31, 38, 47, 54, 59, 64],
    [26, 38, 45, 52, 57, 62],
]
for k, begin in enumerate(np.arange(0, length, 6.4)):
    chord = chords[k % 4]
    for j, note in enumerate(chord):
        t = axis(9.5)
        hz = freq(note)
        pan = rng.uniform(-0.64, 0.64)
        phase = tau * hz * t
        y = (
            0.6 * np.sin(phase)
            + 0.4 * np.sin(phase * 1.0021 + 0.5)
            + 0.15 * np.sin(2 * phase + 0.2 * np.sin(t * 2))
        )
        y *= np.clip(t / (2.5 if k else 0.7), 0, 1) * np.clip((9.5 - t) / 3.1, 0, 1)
        play(
            bg,
            begin,
            y,
            [0.044, 0.043, 0.025, 0.014, 0.011, 0.009][j],
            0 if j < 2 else pan,
        )
    for j in range(8):
        if k in [4, 5, 9] and j % 2:
            continue
        note = chord[[2, 4, 3, 5, 2, 3, 4, 3][j]] + 12
        t = axis(3)
        h = freq(note)
        phrase = np.sin(tau * h * t + 0.3 * np.sin(t * 3)) + 0.16 * np.sin(
            tau * 2 * h * t
        )
        phrase *= np.exp(-t * 2.5) * (1 - np.exp(-t * 34))
        for e in range(3):
            play(
                bg,
                begin + j * 0.8 + e * 0.6,
                phrase,
                0.018 * 0.45**e,
                (-1) ** (e + j) * 0.5,
            )
for name in (
    "title",
    "fall",
    "line",
    "remote",
    "watch",
    "cross",
    "inside",
    "feet",
    "pasta",
    "small",
    "ending",
):
    start = max(0, T[name] - 0.74)
    t = axis(2.7)
    noise = signal.sosfilt(
        signal.butter(2, [70, 690], btype="bandpass", fs=sr, output="sos"),
        rng.standard_normal(len(t)),
    )
    play(fx, start, noise * np.exp(-(((t - 0.62) / 0.34) ** 2)), 0.095, 0.24)
    t = axis(3.3)
    play(
        fx,
        start + 0.57,
        np.sin(tau * (40 * t + 6 * (1 - np.exp(-t * 6))))
        * np.exp(-t * 1.75)
        * (1 - np.exp(-60 * t)),
        0.081,
    )
for t0, note in [(0, 76), (1.3, 71), (T["echo"] + 0.02, 71), (T["echo"] + 1.24, 76)]:
    bell(t0, freq(note), 0.043, -0.18, 3.8)
t = np.arange(N) / sr
env = gaussian_filter1d(np.abs(voice.reshape(-1, 480)).mean(1), 10)
duck = np.interp(t, np.arange(len(env)) / 100, np.clip(1 - env * 7, 0.38, 1))
bed = (
    bg
    * (
        duck
        * np.interp(
            t,
            [
                0,
                T["lost"] + 1.2,
                T["lost"] + 3.4,
                T["watch"],
                T["watch"] + 0.9,
                T["ending"],
                T["echo"],
                length - 2,
                length - 0.15,
            ],
            [0.68, 0.72, 0.1, 0.08, 0.67, 0.87, 1, 1, 0],
        )
    )[:, None]
)
mix = (voice[:, None] + bed + fx) * np.clip((length - 0.09 - t[:, None]) / 1.35, 0, 1)
wavfile.write(work / "premix.wav", sr, np.int16(np.tanh(mix * 1.3) * 30000))
print(length, "seconds")
