# 如果你掉进黑洞，会发生什么？

[下载 1080p 动画](./fall-1080p.mp4) · [中文字幕](./horizon.zh-CN.srt) · [验收记录](./review.json)

[![一名宇航员在黑洞前漂浮，胸口的信号灯亮着。](./cover.jpg)](./fall-1080p.mp4)

76 秒 · 普通话合成旁白 · 简体中文字幕已压入画面 · 1920 × 1080 · 24 fps · H.264 / AAC 立体声

一盏灯每秒闪一次。坠落的人看自己的表，远处的朋友数收到的闪光。两人的答案为什么越来越不一样？

| 时间 | 看什么 |
| --- | --- |
| 00:00 | 宇航员的胸灯和看不见的事件视界 |
| 00:18 | 飞船收到的闪光逐渐稀疏，颜色变红，亮度减弱 |
| 00:34 | 宇航员的腕表继续走，穿过视界时也没有停 |
| 00:43 | 越界之后朝外发出的光会去哪里 |
| 00:48 | 脚和头的受力差，以及身体被拉长和挤窄的原因 |
| 01:01 | 两种质量的黑洞，两个不同的遇险时刻 |
| 01:06 | 飞船的舷窗和最后消失的信号 |

## 两个值得回看的细节

**为什么光在宇航员的左边？** 00:43 处的示意图把黑洞深处画在右边。盯住同一道青色光弧上的亮点，你会发现它也在向右移动。光相对宇航员向外传播，但在视界内，连这束光所处的半径也在缩小。

**为什么小黑洞反而可能更早撕碎人？** 比较的是各自视界附近、同一个人头脚之间的引力差。质量越大的黑洞，视界半径越大。在不旋转的理想模型里，视界处的潮汐拉伸强度与黑洞质量的平方成反比。质量扩大十倍，视界处的潮汐拉伸就只有原来的百分之一。落向超大质量黑洞的人可能先越过视界，继续深入才会被撕碎。

短片采用经典广义相对论下理想化的无自转黑洞，忽略周围热气体和辐射对人体的伤害。亮环表现引力弯曲光路后看到的发光气体，事件视界在剖面图中单独标出。红移包含引力和坠落运动的影响。提示音用来表现收发节奏。光线、距离、时间和人体形变均为科普示意，视界内的画面来自理论推演。

参考 NASA 的[黑洞结构](https://science.nasa.gov/universe/black-holes/anatomy/)与[穿越事件视界的可视化说明](https://science.nasa.gov/universe/black-holes/new-nasa-black-hole-visualization-takes-viewers-beyond-the-brink/)。[旁白和科学依据](./story.json)列出了对应章节。

## OpenMontage Auto 制作

项目从 `refactor/adaptive-production` 的 `4cf2ce3` 创建。[创作意图](./intake.yaml)面向没有相对论基础的中文观众。[Auto 计划](./plan.yaml)选用三个步骤，围绕同一盏灯安排脚本，按录音时长编排声轨，最后逐帧绘制、合成并检查成片。使用代码可以让信号图、腕表和提示音共用[时间轴](./timing.json)。全片采用本地渲染和配音，未调用付费生成服务。

在配置好 OpenMontage 的仓库根目录下运行 `python -m lib.production check films/horizon/plan.yaml` 可查看各步骤的角色、工具和验收范围。[验收标准](./criteria.json)在提交成片前已冻结。

## 从源码重建

在 Linux 上使用 Python 3.11、FFmpeg 7.1（含 libx264）、`fonts-noto-cjk` 和 `fonts-dejavu-core`。字体路径见 [film.py](./film.py)。以下命令使用已校音的无损旁白 [dialogue.flac](./dialogue.flac)，无需下载语音模型。临时文件和新成片都写到新目录。

```bash
cd films/horizon
export W="$(mktemp -d)"
python3 -m venv "$W/venv"
. "$W/venv/bin/activate"
python -m pip install numpy==2.4.6 scipy==1.17.1 skia-python==144.1 Pillow==13.0.0
python space.py
python score.py
ffmpeg -v error -i "$W/premix.wav" -af "loudnorm=I=-16:LRA=8:TP=-2" -ar 48000 "$W/mix.wav"
python film.py "$W/fall-1080p.mp4"
echo "$W/fall-1080p.mp4"
```

[space.py](./space.py) 生成星空与黑洞光层，[score.py](./score.py) 合成配乐、信号音和环境音，[film.py](./film.py) 驱动宇航员关节、相机、图解和字幕。可用以下命令分别核对音视频流。重新封装可能改变整个 MP4 的文件校验值。

```bash
ffmpeg -v error -i "$W/fall-1080p.mp4" -map 0 -c copy -f streamhash -hash sha256 -
```

如需另配旁白，[voice.py](./voice.py) 使用 MyShell.ai 的 [MeloTTS](https://github.com/myshell-ai/MeloTTS) 和 `sherpa-onnx==2.0.4`。将[语音模型](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2)解压在 `$W` 下，运行 `python voice.py`，再运行 `python score.py --takes`。后者会按新录音重写时间轴和 SRT。新录音的读音、时长可能变化，需要重新检查多音字、镜头切点和片尾渐隐。
