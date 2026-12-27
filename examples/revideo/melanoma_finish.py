"""Finish the eight WebGL renders with a supplied Mandarin voice track per chapter."""

import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from examples.revideo.melanoma import DURATION, FPS

# Fractional cue times within each recorded line, independent of final reading speed.
CUES = [
    [(0, "术后，T 细胞怎样找到残留的黑色素瘤细胞？"), (0.65, "又怎样保持攻击能力？")],
    [
        (0, "每个人的肿瘤突变可能不同。"),
        (0.32, "某些突变产生的蛋白片段，"),
        (0.62, "能成为免疫系统识别的新抗原。"),
    ],
    [(0, "Moderna 的个性化治疗性疫苗"), (0.37, "用 mRNA 携带编码多种候选新抗原的信息。")],
    [
        (0, "抗原呈递细胞利用这些信息合成蛋白，"),
        (0.39, "再把片段展示在表面。"),
        (0.69, "匹配的 T 细胞由此得到激活。"),
    ],
    [(0, "这些 T 细胞增殖后，"), (0.34, "能在体内寻找展示相同标记的肿瘤细胞。")],
    [(0, "但有些肿瘤细胞表面的 PD-L1"), (0.39, "能结合 T 细胞上的 PD-1，"), (0.70, "给免疫反应踩下刹车。")],
    [
        (0, "而默沙东的帕博利珠单抗会占据 PD-1，"),
        (0.47, "阻止这种结合，"),
        (0.65, "帮助 T 细胞恢复攻击能力。"),
    ],
    [
        (0, "疫苗帮助识别目标，抗体减弱抑制。"),
        (0.41, "研究人员正在评估，"),
        (0.64, "两者联用能否降低术后复发风险。"),
    ],
]
TEAL = "60F0D5"
ROSE = "FF879E"
GOLD = "FFCB60"
LILAC = "C2ABFF"
TITLES = [
    ("黑色素瘤的联合免疫治疗", "个性化 mRNA 疫苗   ×   帕博利珠单抗"),
    ("肿瘤细胞的独特标记", "新抗原的来源"),
    ("个性化 mRNA 疫苗", "Moderna    /    V940（mRNA-4157）"),
    ("把标记展示给 T 细胞", "抗原呈递与识别"),
    ("识别目标的 T 细胞增多", "特异性 T 细胞扩增"),
    ("免疫反应怎样被抑制？", "免疫检查点    /    PD-1 与 PD-L1"),
    ("帕博利珠单抗", "默沙东    /    抗 PD-1 抗体"),
    ("识别目标，减弱抑制", "术后辅助治疗研究    /    KEYNOTE-942  ·  INTerpath-001"),
]
# On-screen identifiers keep the focus on the interface between the two cells.
LABELS = [
    [(1, 6.8, 435, TEAL, "T 细胞"), (1.5, 6.8, 1440, ROSE, "黑色素瘤细胞")],
    [(3.6, 8.32, 960, GOLD, "新抗原片段")],
    [(0.9, 4.2, 960, GOLD, "mRNA 单链"), (5, 8.8, 960, GOLD, "编码的候选新抗原（示意）")],
    [(0.6, 9.7, 394, LILAC, "抗原呈递细胞"), (4.6, 9.7, 1498, TEAL, "T 细胞")],
    [(2.3, 6.8, 960, TEAL, "能识别同一标记的 T 细胞")],
    [
        (0.5, 8.75, 482, TEAL, "T 细胞  /  PD-1"),
        (0.5, 8.75, 1438, ROSE, "PD-L1  /  肿瘤细胞"),
        (5.1, 8.75, 960, "FFFFFF", "抑制信号"),
    ],
    [
        (0.4, 8.8, 482, TEAL, "T 细胞  /  PD-1"),
        (0.4, 8.8, 1438, ROSE, "PD-L1  /  肿瘤细胞"),
        (1.15, 4.25, 960, GOLD, "抗 PD-1 抗体"),
        (4.37, 8.8, 960, GOLD, "抗体占位"),
    ],
    [
        (1, 5.7, 526, TEAL, "T 细胞"),
        (1, 5.7, 1394, ROSE, "黑色素瘤细胞"),
        (5.72, 7.68, 960, TEAL, "T 细胞释放杀伤颗粒"),
        (7.73, 9.85, 960, "B7D7E9", "免疫应答因人而异"),
    ],
]


def stamp(t, ass=True):
    scale = 100 if ass else 1000
    seconds, f = divmod(round(t * scale), scale)
    return (
        f"0:{seconds // 60:02d}:{seconds % 60:02d}.{f:02d}"
        if ass
        else f"00:{seconds // 60:02d}:{seconds % 60:02d},{f:03d}"
    )


def captions(dest):
    ass = [
        r"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Text,Noto Sans CJK SC,66,&H00FFFFFF,&H00FFFFFF,&H7807101D,&HB0030918,0,0,0,0,100,100,1,0,1,1,2,5,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"""
    ]
    srt = []

    def title(low, high, position, size, color, text, style=""):
        flags = rf"{position}\fs{size}\1c&H{color[4:] + color[2:4] + color[:2]}&{style}"
        ass.append(f"Dialogue: 1,{stamp(low)},{stamp(high)},Text,,0,0,0,,{{{flags}}}{text}")

    begin = 0
    for index, d in enumerate(DURATION):
        h, caption = TITLES[index]
        end = begin + d
        stop = end - 0.12 if index in (0, 7) else begin + min(5.4, d - 0.4)
        accent = GOLD if index in (1, 2, 6) else TEAL
        title(begin, stop, r"\an7\move(85,44,85,32,0,560)", 77, "FFFFFF", h, r"\b1\fad(300,480)")
        title(begin + 0.18, stop, r"\an7\pos(88,125)", 46, accent, caption, r"\fad(330,480)")
        title(
            begin + 0.08,
            end - 0.03,
            r"\an9\pos(1836,55)",
            39,
            "CDE0EC",
            "机制示意  ·  非等比例",
            r"\fad(160,190)",
        )
        for t0, t1, x, color, text in LABELS[index]:
            title(
                begin + t0,
                begin + t1,
                rf"\move({x},861,{x},845,0,400)",
                54,
                color,
                text,
                r"\b1\fad(250,230)\bord2",
            )
        line = CUES[index]
        for (t, text), (until, _) in zip(line, line[1:] + [(1, "")]):
            a = begin + 0.19 + t * (d - 0.53)
            b = begin + 0.19 + until * (d - 0.53)
            title(a, b, r"\pos(960,971)", 68, "FFFFFF", text, r"\fad(65,80)\bord2")
            srt.append(f"{len(srt) + 1}\n{stamp(a, False)} --> {stamp(b, False)}\n{text}\n")
        begin = end
    (dest / "captions.ass").write_text("\n".join(ass) + "\n")
    (dest / "captions.srt").write_text("\n".join(srt))


def sound(dest):
    """Quiet, non-musical contact sounds and transitions, fixed to scene actions."""
    rate = 48000
    row = np.zeros((sum(round(t * rate) for t in DURATION), 2))
    rng = np.random.default_rng(657)

    def pulse(at, seconds, gain, pan, lowpass, thump=False):
        start = round(at * rate)
        t = np.arange(round(rate * seconds)) / rate
        noise = rng.normal(size=len(t))
        weight = np.hanning(lowpass)
        signal = np.convolve(noise, weight / np.linalg.norm(weight), "same")
        signal *= np.sin(t * np.pi / seconds) ** 2
        if thump:
            signal += 1.9 * np.exp(-7 * t / seconds) * np.sin(2 * np.pi * (133 * t - 76 * t * t))
        row[start : start + len(t)] += gain * signal[:, None] * np.sqrt([1 - pan, pan])

    for i, d in enumerate(DURATION):
        base = sum(DURATION[:i])
        pulse(base + 0.24 * d, 0.39 * d, 0.009, 0.55, 355)
        if i:
            pulse(base - 0.45, 0.84, 0.012, 0.46, 169)
        if i in (3, 4, 5, 6, 7):
            pulse(base + d * (0.95 if i == 3 else 0.54), 0.42, 0.035, 0.48, 59, True)
        if i in (2, 7):
            for k in range(15):
                pulse(base + d * 0.56 + k * 0.095, 0.21, 0.012, 0.25 + k * 0.035, 32, True)
    with wave.open(str(dest / "contacts.wav"), "wb") as f:
        f.setparams((2, 2, rate, 0, "NONE", ""))
        f.writeframes((row * 32767).clip(-32767, 32767).astype("<i2").tobytes())


def generate_voice(dest, folder):
    """Optional local Mandarin speech synthesis with sherpa-onnx and a supplied VITS voice."""
    import sherpa_onnx as onnx

    speech = onnx.OfflineTtsVitsModelConfig(
        model=str(folder / "vits-zh-hf-fanchen-C.onnx"),
        tokens=str(folder / "tokens.txt"),
        lexicon=str(folder / "lexicon.txt"),
        noise_scale=0.45,
        noise_scale_w=0.53,
    )
    cfg = onnx.OfflineTtsConfig(model=onnx.OfflineTtsModelConfig(vits=speech, num_threads=3))
    voice = onnx.OfflineTts(cfg)
    readings = {
        "Moderna 的": "莫德纳的",
        "用 mRNA 携带": "用信使核糖核酸，携带",
        "PD-L1": "批低艾尔一",
        "PD-1": "批低一",
        "T 细胞": "踢细胞",
        "默沙东": "墨沙东",
        "单抗会": "单抗，会",
    }
    for i, lines in enumerate(CUES):
        line = "".join(text for _, text in lines)
        for spelling, pronunciation in readings.items():
            line = line.replace(spelling, pronunciation)
        audio = voice.generate(line.replace(" ", ""), sid=0, speed=1.09)
        data = np.array(audio.samples)
        with wave.open(str(dest / f"{i}.wav"), "wb") as w:
            w.setparams((1, 2, audio.sample_rate, 0, "NONE", ""))
            w.writeframes(np.int16(data * 26000 / max(0.15, np.max(abs(data)))).tobytes())


def mix(dest):
    sound(dest)
    inputs = []
    filters = []
    for i, d in enumerate(DURATION):
        with wave.open(str(dest / f"{i}.wav"), "rb") as f:
            speed = f.getnframes() / f.getframerate() / (d - 0.53)
        if not 0.5 <= speed <= 2:
            raise ValueError(f"Voice track {i} is too far from the chapter duration")
        inputs.extend(["-i", f"{i}.wav"])
        filters.append(
            f"[{i}:a]aresample=48000,atempo={speed},asetpts=N/SR/TB,adelay=230:all=1,apad,atrim=end_sample={round(48000 * d)},asetpts=N/SR/TB[a{i}]"
        )
    n = len(DURATION)
    filters.extend(
        [
            "".join(f"[a{i}]" for i in range(n))
            + f"concat=n={n}:v=0:a=1,highpass=f=68,loudnorm=I=-16:TP=-2:LRA=6,aresample=48000,pan=stereo|c0=0.707*c0|c1=0.707*c0[narration]",
            f"[narration][{n}:a]amix=inputs=2:normalize=0:duration=first,alimiter=limit=.94:level=0:latency=1[audio]",
        ]
    )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            *inputs,
            "-i",
            "contacts.wav",
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[audio]",
            "-ar",
            "48000",
            "mix.wav",
        ],
        cwd=dest,
        check=True,
    )


def finish(dest, output):
    captions(dest)
    mix(dest)
    names = []
    chapters = [";FFMETADATA1"]
    for i, d in enumerate(DURATION):
        folder = dest / str(i) / "master"
        proof = json.loads((folder / "review.json").read_text())
        if not proof["motion_check"]["samples"] or not (folder / "movie.mp4").is_file():
            raise ValueError(f"Render chapter {i} and inspect its proof before finishing")
        names.append(f"file '{i}/master/movie.mp4'")
        at = round(sum(DURATION[:i]) * 1000)
        chapters.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={at}",
                f"END={at + round(1000 * d)}",
                f"title={TITLES[i][0]}",
            ]
        )
    (dest / "chapters.txt").write_text("\n".join(chapters) + "\n")
    (dest / "cuts.txt").write_text("\n".join(names) + "\n")
    filters = [
        "color=s=1920x1080:r=24:d=0.04,format=rgba,geq=r=3:g=11:b=26:a='max(175*clip(1-Y/255,0,1),234*clip((Y-693)/310,0,1))'[shade]",
        "[0:v]scale=1920:1080:flags=lanczos,setsar=1[base]",
        "[base][shade]overlay=eof_action=repeat,ass=captions.ass,fade=out:st=70.57:d=0.43[video]",
    ]
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-i",
            "cuts.txt",
            "-i",
            "mix.wav",
            "-f",
            "ffmetadata",
            "-i",
            "chapters.txt",
            "-map_chapters",
            "2",
            "-filter_complex_threads",
            "2",
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[video]",
            "-map",
            "1:a",
            "-r",
            str(FPS),
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-crf",
            "16",
            "-preset",
            "fast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            "-metadata:s:a:0",
            "language=zho",
            "-metadata",
            "title=黑色素瘤的联合免疫治疗 | V940 与帕博利珠单抗",
            "-t",
            str(sum(DURATION)),
            str(output.resolve()),
        ],
        check=True,
        cwd=dest,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--voice", type=Path, help="Optional vits-zh-hf-fanchen-C directory, replaces narration WAVs"
    )
    args = parser.parse_args()
    if args.voice:
        generate_voice(args.project, args.voice)
    finish(args.project, args.output)
