"""Local Mandarin narration. Cache each line so an edit only touches one recording."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import sherpa_onnx as so
from scipy import signal
from scipy.io import wavfile

base = Path(__file__).resolve().parent
work = Path(os.environ["W"])
m = work / "vits-melo-tts-zh_en"
vits = so.OfflineTtsVitsModelConfig(
    model=str(m / "model.onnx"),
    lexicon=str(m / "lexicon.txt"),
    tokens=str(m / "tokens.txt"),
    noise_scale=0.47,
    noise_scale_w=0.56,
)
cfg = so.OfflineTtsConfig(
    model=so.OfflineTtsModelConfig(vits=vits, num_threads=3),
    rule_fsts=str(m / "new_heteronym.fst"),
)
synth = so.OfflineTts(cfg)
for name, words, pause, speed in json.loads((base / "story.json").read_text())["lines"]:
    if sys.argv[1:] and name not in sys.argv[1:]:
        continue
    f = work / (name + ".wav")
    if f.exists() and not sys.argv[1:]:
        continue
    # This voice defaults to zhǎng for 长. Keep the script and captions intact.
    spoken = words.replace("长", "常")
    if name == "feet":
        spoken = spoken.replace("朝下，", "朝下。")
    if name == "ending":
        spoken = spoken.replace("所以，", "所以")
    wav = synth.generate(spoken, sid=0, speed=speed)
    sr = wav.sample_rate
    x = np.asarray(wav.samples, dtype=np.float64)
    x = signal.sosfilt(signal.butter(2, 78, btype="highpass", fs=sr, output="sos"), x)
    ids = np.flatnonzero(abs(x) > 0.005)
    x = x[max(0, ids[0] - int(sr * 0.07)) : ids[-1] + int(sr * 0.135)]
    x = signal.resample_poly(x, 48000, sr)
    x *= 0.137 / np.sqrt((x * x).mean())
    x = 0.89 * np.tanh(x / 0.89)
    x[:420] *= np.linspace(0, 1, 420)
    x[-620:] *= np.linspace(1, 0, 620)
    wavfile.write(f, 48000, (x * 32767).astype("int16"))
    print(
        name,
        round(len(x) / 48000, 2),
        round(len(words) * 48000 / len(x), 1),
        words,
        flush=True,
    )
