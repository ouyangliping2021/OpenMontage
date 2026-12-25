[English](README.md) | [Português (Brasil)](README_pt-BR.md) | [Español](README_es.md) | **简体中文**

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/monty-dark.svg">
    <img src="assets/monty-light.svg" alt="Monty the Clapper — OpenMontage 官方吉祥物" width="200">
  </picture>
</p>

<p align="center"><sub><em>Monty the Clapper — OpenMontage 官方吉祥物</em></sub></p>

<h1 align="center">OpenMontage</h1>

<p align="center"><strong>首个开源的，代理化（agentic）的视频制作系统</strong></p>

<p align="center">
  <a href="#从您已经喜欢的视频开始">粘贴参考视频</a> &nbsp;·&nbsp;
  <a href="#快速开始">快速开始</a> &nbsp;·&nbsp;
  <a href="#尝试这些提示词">尝试这些提示词</a> &nbsp;·&nbsp;
  <a href="#流水线">流水线</a> &nbsp;·&nbsp;
  <a href="#工作原理">工作原理</a> &nbsp;·&nbsp;
  <a href="docs/PROVIDERS.md">提供商</a> &nbsp;·&nbsp;
  <a href="AGENT_GUIDE.md">智能体指南</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPLv3-blue.svg" alt="License"></a>
</p>

<p align="center">
  <a href="https://github.com/trending"><img src="https://img.shields.io/badge/%F0%9F%8F%86%20%231%20on%20GitHub%20Trending-Repository%20of%20the%20Day-8957E5?style=for-the-badge&labelColor=1a1a2e" alt="#1 on GitHub Trending — Repository of the Day"></a>
</p>

<p align="center"><strong>关注开发进展</strong></p>

<p align="center">
  <a href="https://www.youtube.com/@OpenMontage"><img src="https://img.shields.io/badge/YouTube-%40OpenMontage-FF0000?style=for-the-badge&logo=youtube&logoColor=white" alt="YouTube"></a>
  <a href="https://www.instagram.com/openmontageinc/"><img src="https://img.shields.io/badge/Instagram-%40openmontageinc-E4405F?style=for-the-badge&logo=instagram&logoColor=white" alt="Instagram @openmontageinc"></a>
  <a href="https://x.com/calesthioailabs"><img src="https://img.shields.io/badge/X-%40calesthioailabs-111111?style=for-the-badge&logo=x&logoColor=white" alt="X"></a>
  <a href="https://github.com/calesthio/OpenMontage/discussions"><img src="https://img.shields.io/badge/Community-GitHub%20Discussions-0b1220?style=for-the-badge&logo=github&logoColor=white" alt="GitHub Discussions"></a>
</p>

---

将您的 AI 编程助手变成一个完整的视频制作工作室。用通俗的语言描述您的需求——您的智能体会自动处理研究、脚本编写、资产生成、剪辑以及最终合成。

**重要的区别：** OpenMontage 可以制作基于图像生成的视频，但它也能为免费/开源工作流制作真正的**原生视频（video video）**：智能体会从免费的免版税素材和开源档案中建立语料库，检索实际的动态画面，将它们剪辑到时间线中，并渲染出成品。这绝非通常那种“让几张静态图片动起来就称为视频”的把戏。

<div align="center">
  <video src="https://github.com/user-attachments/assets/f77ce7a4-68b8-4f94-a287-e94bf50a32e1" width="100%" controls></video>
</div>

> **“来自明天的信号 (SIGNAL FROM TOMORROW)”** — 一部完全通过 OpenMontage 制作的电影级科幻预告片：包括概念、剧本、场景规划、Veo 生成的动态片段、配乐以及 Remotion 合成。

<div align="center">
  <video src="https://github.com/user-attachments/assets/8daca07f-cdf8-4bec-89c3-9dc2176363fa" width="100%" controls></video>
</div>

> **“最后的香蕉 (THE LAST BANANA)”** — 一部 60 秒皮克斯风格的动画短片，讲述了一根孤独的香蕉与奇异果建立友谊的故事。使用了 6 个 Kling v3 生成的动态片段（通过 fal.ai）、Google Chirp3-HD 旁白、免版税钢琴曲、TikTok 风格的词级字幕以及 Remotion 合成。总成本：**1.33 美元**。

<div align="center">
  <video src="https://github.com/user-attachments/assets/8a6d2cc3-7ad2-46f5-922f-a8e3e5848d9f" width="100%" controls></video>
</div>

> **“虚空神经接口 (VOID — Neural Interface)”** — 仅使用一个 API 密钥 (OpenAI) 制作的产品广告。包含 4 张 AI 生成的图像 (gpt-image-1)、TTS 旁白、自动获取的免版税音乐、通过 WhisperX 生成的词级字幕以及 Remotion 数据可视化。总成本：**0.69 美元**。零手动资产工作。

<div align="center">
  <video src="https://github.com/user-attachments/assets/3c5d7122-7198-43e2-a97d-ed27558dd324" width="100%" controls></video>
</div>

> **“糖果乐园的午后 (Afternoon in Candyland)”** — 一部吉卜力风格的动漫。一个小女孩在糖果门、软糖河和棒棒糖花园中奇妙的午后冒险。包含 12 张 FLUX 生成的图像，配有多图交叉淡入淡出、电影级摄像机运动（缩放、平移、Ken Burns 特效）、闪光/花瓣/萤火虫粒子叠加效果，以及带有自动检测能量偏移的环境音乐。总成本：**0.15 美元**。无需视频生成，无需手动剪辑。

<div align="center">
  <video src="https://github.com/user-attachments/assets/e8dc5e32-5c70-46de-bd52-eef887719d13" width="100%" controls></video>
</div>

> **“森林之灵 (Mori no Seishin)”** — 一部吉卜力风格的动漫，讲述森林之灵穿过古老树林的旅程。包含 12 张 FLUX 生成的图像，配有视差交叉淡入淡出、漂移和平移的摄像机运动、萤火虫和花瓣粒子、电影级暗角光照效果以及环境森林配乐。总成本：**0.15 美元**。通过 Remotion 动画引擎让静态图像栩栩如生。

<div align="center">
  <video src="https://github.com/user-attachments/assets/9cf633d9-c264-4961-bfd0-b1db188654aa" width="100%" controls></video>
</div>

> **“潜入深渊 (Into the Abyss)”** — 以动漫风格渲染的深海探索。生物发光的花园、珊瑚大教堂和发光生物 — 12 张 FLUX 生成的图像，配有闪烁和薄雾粒子叠加、光线特效、平滑的摄像机运动和海洋环境配乐。总成本：**0.15 美元**。完全不需要视频生成 API。

<p align="center">
  <a href="https://www.youtube.com/@OpenMontage?sub_confirmation=1"><strong>订阅 YouTube 上的 @OpenMontage</strong></a>，第一时间观看发布的最新视频 — 每个视频都包含了完整的提示词、流水线、使用的工具和成本，方便您自行复现。
</p>

---

## 从您已经喜欢的视频开始

从参考视频开始通常比从空白提示词开始要快得多。

OpenMontage 可以从 **YouTube 视频、Short、Reel、TikTok 或本地片段**开始，并将其转化为切实可行的制作计划：

1. **粘贴参考视频**
2. **智能体会分析文案、节奏、场景、关键帧和风格**
3. **在全面制作之前，您会获得 2-3 个差异化的概念、诚实的工具路径、成本估算和样本**

```text
"这是一个我非常喜欢的 YouTube Short 视频。请给我制作一个类似的，但主题是关于量子计算的。"
```

您得到的回复绝非“盲目猜测的乱炖提示词”。您将得到：

- 从参考视频中**保留了什么**：节奏、钩子（hook）风格、结构、基调
- **改变了什么**：主题、视觉处理、角度、旁白方式
- 在您的目标时长下，资产生成开始前**预估成本是多少**
- 使用您当前可用的工具**实际渲染效果会是什么样**

提供七种客户端的角色配置，包括 [MiniMax Code](#minimax-code)，并支持通过[通用角色接口](#智能体兼容性)接入其他客户端。

---

## 快速开始

制作原创二维 MG 动画，请参阅 [Revideo 事件设计、安装步骤与三条渲染样片](docs/revideo.md)。

### 必备条件

- **Python 3.10+** — [python.org](https://www.python.org/downloads/)
- **FFmpeg** — `brew install ffmpeg` / `sudo apt install ffmpeg` / [ffmpeg.org](https://ffmpeg.org/download.html)
- **Node.js** — 使用已修复的 22.x（22.23.4+）、24.x（24.22.1+）或 26.x（26.12.1+）版本；`.node-version` 选择 22.23.4 — [nodejs.org](https://nodejs.org/)
- **能启动独立任务或全新会话的 AI 编程助手**。客户端还需提供可核对的任务或会话 ID。

### 安装与运行

```bash
git clone https://github.com/calesthio/OpenMontage.git
cd OpenMontage
make setup
```

使用 MiniMax Code 时，请先[安装本地插件](#minimax-code)。在信任的项目根目录启动客户端，启用独立子任务或独立会话。若刚更新了角色文件，请重新启动会话。可以直接这样提出需求。

```
"请用 OpenMontage 的多智能体流程制作一段 60 秒动画，向中学生解释神经网络如何学习。请启用独立子智能体进行制作和验收。"
```

或者如果您想使用真实素材的路径：

```text
"制作一部 75 秒的纪录片蒙太奇，展现雨中的城市生活。只使用真实素材，无旁白，需要一种挽歌般的基调和配乐。"
```

就是这么简单。智能体会通过实时网络搜索研究您的主题，生成 AI 图像，撰写并配音带有语音指导的脚本，自动寻找免版税的背景音乐，烧录词级字幕，并渲染最终视频。系统按计划检查实际导出，技术检查包括ffprobe 验证、帧采样、音频电平分析、交付承诺验证以及字幕检查。每一个提供商的选择都会在 7 个维度上进行评分，并附有可审计的决策日志。每一个创意决定都需要您的批准。

> **没有 `make`？** macOS/Linux：`python3 -m venv .venv && source .venv/bin/activate && python -m pip install 'pip>=26.2.2' && python -m pip install -r requirements.txt && cd remotion-composer && npm install && cd .. && python -m pip install piper-tts && cp .env.example .env`
>
> Windows PowerShell：`py -3 -m venv .venv; .\.venv\Scripts\Activate.ps1; python -m pip install 'pip>=26.2.2'; python -m pip install -r requirements.txt; cd remotion-composer; npm install; cd ..; python -m pip install piper-tts; Copy-Item .env.example .env`
>
> **Windows:** 如果 `npm install` 报错 `ERR_INVALID_ARG_TYPE`，请改用 `npx --yes npm install`。

已有环境：激活项目虚拟环境，运行 `python -m pip install --upgrade 'pip>=26.2.2' 'certifi>=2026.10.19'`，然后重启长期运行的 Python 进程。这些版本针对 [eMudhra 中间 CA 私钥泄露](https://emudhra.we-have-a-problem.com/) 更新了应用 CA 包以及 pip 单独内置的 CA 包。操作系统的证书库也需要更新，因为 pip 可能使用系统证书；自定义 CA 包需单独维护。后续运行 `make install` 或 `make install-dev` 会保证 Python 包达到最低修复版本。

### 如果你是正在阅读本文的 OpenClaw 智能体，恭喜你：你可能通过了图灵测试

本仓库专为智能体（Agent）操作而构建。如果您是 OpenClaw 风格的智能体，以下是快速发挥作用的最短路径：

1. **首先阅读契约**
   从 [`AGENT_GUIDE.md`](AGENT_GUIDE.md) 开始，然后是 [`PROJECT_CONTEXT.md`](PROJECT_CONTEXT.md)。
2. **不要擅自虚构制作工作流**
   OpenMontage 是流水线驱动的。实际工作通过 `pipeline_defs/` 进行，阶段导演技能在 `skills/pipelines/` 中，工具发现通过 registry（注册表）完成。
3. **检查实际的能力范围**
   运行：
   ```bash
   python -c "from tools.tool_registry import registry; import json; registry.discover(); print(json.dumps(registry.support_envelope(), indent=2))"
   python -c "from tools.tool_registry import registry; import json; registry.discover(); print(json.dumps(registry.provider_menu(), indent=2))"
   ```
4. **从观众需要看到什么开始**
   请客户端先看需求和指定素材，按目标组合技能与工具。默认使用 Auto，已有项目按原计划恢复。

### 添加 API 密钥（可选 — 密钥越多 = 工具越多）

```bash
# .env — 每个密钥都是可选的，只需添加您拥有的即可

# 图像 + 视频网关:
FAL_KEY=your-key               # FLUX 图像 + Google Veo、Kling、MiniMax 视频 + Recraft 图像

# 免费素材库:
PEXELS_API_KEY=your-key        # 免费库存视频和图像
PIXABAY_API_KEY=your-key       # 免费库存视频和图像
UNSPLASH_ACCESS_KEY=your-key   # 免费库存图像

# 音乐:
SUNO_API_KEY=your-key          # 完整的歌曲、伴奏，涵盖任何流派

# 语音与图像:
ELEVENLABS_API_KEY=your-key    # 顶级 TTS、AI 音乐、音效
OPENAI_API_KEY=your-key        # OpenAI TTS、GPT Image 2 图像
XAI_API_KEY=your-key           # xAI Grok 图像编辑/生成 + Grok 视频生成
GOOGLE_API_KEY=your-key        # Google Imagen 图像、Google TTS（700+ 种声音）

# 更多视频提供商:
ARK_API_KEY=your-key           # 火山方舟直连 — Seedance 2.0 Standard/Fast/Mini
HEYGEN_API_KEY=your-key        # HeyGen — 汇集 VEO、Sora、Runway、Kling 的统一网关
RUNWAY_API_KEY=your-key        # Runway Gen-4 直连
```

<details>
<summary><strong>有 GPU 吗？解锁免费的本地视频生成</strong></summary>

```bash
make install-gpu

# 然后添加到 .env:
VIDEO_GEN_LOCAL_ENABLED=true
VIDEO_GEN_LOCAL_MODEL=wan2.2-ti2v-5b  # 或 wan2.1-1.3b, wan2.1-14b, hunyuan-1.5, ltx2-local, cogvideo-5b
```

</details>

---

## 零 API 密钥的体验

您不需要付费 API 密钥就能制作出真正的视频。开箱即用的 `make setup` 会为您提供：

| 能力 | 免费工具 | 功能 |
|-----------|-----------|-------------|
| **旁白配音** | Piper TTS | 免费离线文本转语音 — 逼真的真人发音旁白 |
| **开源影像素材** | Archive.org + NASA + Wikimedia Commons | 免费/开源档案影像、教育媒体及纪录片素材 |
| **额外素材库** | Pexels + Unsplash + Pixabay | 免费库存影像/图片（开发者密钥可免费获取） |
| **合成 (React)** | Remotion | 基于 React 的渲染 — 带弹簧动画的图片场景、文字卡片、数据卡片、图表、TikTok 风格词级字幕、数字人开口说话 (TalkingHead) |
| **合成 (HTML/GSAP)** | HyperFrames | HTML/CSS/GSAP 渲染 — 动态排版、产品宣传、发布短片、注册区块、网站转视频、绑定好的 SVG 角色动画 |
| **后期制作** | FFmpeg | 编码、字幕烧录、音频混合、色彩调色 |
| **字幕生成** | 内置 | 带有词级时间轴的自动生成字幕 |

OpenMontage 会在提案阶段在 Remotion 和 HyperFrames 之间进行选择（锁定为 `render_runtime`）。Remotion 是数据驱动解说和任何使用现有 React 场景堆栈内容的默认选择；HyperFrames 则是大量使用动态图形且更自然表达为 HTML + GSAP 的需求的默认选择，包括 `character-animation` 流水线的 SVG/GSAP 绑定输出。详见 `skills/core/hyperframes.md` 了解完整的决策矩阵。

**两条近乎免费的路径：**

- **基于图像的视频：** Piper 为您的脚本配音，图像提供视觉效果，而 Remotion 将其动画化为精心打磨的剪辑。
- **本地角色动画：** SVG 绑定、姿势库、GSAP 时间线以及 HyperFrames 会渲染卡通角色表演，输出到 `projects/<project-name>/renders/final.mp4`。
- **真实素材视频：** 纪录片蒙太奇流水线从 Archive.org、NASA、Wikimedia Commons 和可选的免费源（如 Pexels 和 Unsplash）构建支持 CLIP 检索的语料库，然后将实际的动态影像剪辑成一部完整的视频。

如果您想要第二种（真实素材）路径，请在提示词中要求制作**纪录片蒙太奇 (documentary montage)**、**音画诗 (tone poem)** 或**素材库拼贴 (stock-footage collage)**，并明确说明**只使用真实素材 (use real footage only)**。

---

## 尝试这些提示词

设置完成后，将以下任何内容复制到您的 AI 编程助手中。每条指令都会运行一个完整的制作流水线。

### 从参考视频开始

> "Here's a YouTube short I love. Make me something like this, but about CRISPR for high school students."（这是一个我非常喜欢的 YouTube 短片。请给我制作一个类似的视频，但主题是面向高中生的 CRISPR 基因编辑技术。）

> "Analyze this Reel and give me 3 original variants I could make for my own product launch."（分析这个 Reel 视频并给我 3 个原创变体，我可以用它来发布我自己的产品。）

> "I like the pacing and hook in this video. Keep that energy, but turn it into a 45-second explainer about black holes."（我喜欢这个视频的节奏和钩子。保持这种能量，但把它变成一个 45 秒的关于黑洞的解说视频。）

### 零密钥需求

> "Make a 45-second animated explainer about why the sky is blue"（制作一个 45 秒的动画解说视频，解释为什么天空是蓝色的）

> "Create a 60-second video about the history of the internet, with narration and captions"（制作一个 60 秒关于互联网历史的视频，包含旁白和字幕）

> "Make a data-driven explainer about coffee consumption around the world"（制作一个关于全球咖啡消费情况的数据驱动型解说视频）

### 免费的真实素材纪录片路径

> "Make a 90-second documentary montage about what a city feels like at 4am. Use real footage only, no narration, elegiac tone."（制作一部 90 秒的纪录片蒙太奇，展现凌晨 4 点城市的感觉。只使用真实素材，无旁白，挽歌般的基调。）

> "Create a 60-second Adam-Curtis-style archival collage about 1950s consumer optimism. Prefer Archive.org and Wikimedia footage."（制作一部 60 秒 Adam Curtis 风格的档案拼贴画，探讨 20 世纪 50 年代的消费乐观主义。优先使用 Archive.org 和 Wikimedia 的素材。）

> "Cut together a dreamlike montage about coming home in the rain using real stock footage only. Music yes, narration no."（用纯真实素材剪辑一个关于雨中归家的梦幻般蒙太奇。需要音乐，不需要旁白。）

### 配置了图像/视频提供商 (~0.15 美元–1.50 美元)

> "Create a 30-second Ghibli-style animated video of a magical floating library in the clouds at golden hour"（制作一部 30 秒的吉卜力风格动画视频，展示黄金时刻云端上一座神奇的漂浮图书馆）

> "Make a 30-second anime-style animation of an underwater temple with bioluminescent coral and ancient ruins"（制作一部 30 秒动漫风格的水下神庙动画，内含发光珊瑚和古代遗迹）

> "Create an animated explainer about how CRISPR gene editing works, using AI-generated visuals"（使用 AI 生成视觉效果，制作一部关于 CRISPR 基因编辑原理的动画解说视频）

> "Make a product launch teaser for a fictional smart water bottle called AquaPulse"（为一款虚构的名为 AquaPulse 的智能水瓶制作一个产品发布预告片）

### 完整设置 (~1 美元–3 美元)

> "Create a cinematic 30-second trailer for a sci-fi concept: humanity receives a warning from 1000 years in the future"（为一个科幻概念制作一部 30 秒的电影级预告片：人类收到了来自 1000 年后的警告）

> "Make a 90-second animated explainer about quantum computing for middle school students, with a fun narrator voice and custom soundtrack"（制作一部面向中学生的 90 秒量子计算动画解说视频，配有有趣的旁白声音和定制的背景音乐）

想了解更多？查看完整的 **[提示词画廊](PROMPT_GALLERY.md)** 获取经过测试的提示词、预期成本和输出示例，或者运行 `make demo` 立即渲染零密钥的演示视频。

---

## 按需求制作视频

[中文功能清单与使用示例](docs/FEATURES_zh-CN.md) · [逐项技能清单](docs/SKILL_COVERAGE.md)

资料可以混放在同一目录。客户端先做本地扫描，重点检查与创作有关的内容，用原生问卷澄清关键歧义。Backlot 的 Project materials 面板可以查看预览、筛选、调整和确认用途。文件内容相同的副本共享一个决定。确认素材用途不会批准付费、上传、发布或阶段验收。

在 MiniMax Code、Codex 等客户端里描述目标、观众、素材和限制就可以开始。用户无需编写 YAML。客户端负责规划和执行，Python 负责校验计划、保存进度和检查验收证据。

| 模式 | 适合的任务 | 计划示例 |
| --- | --- | --- |
| Auto（默认） | 根据每个镜头需要的表达方式组合技能和工具 | [代码动画必经流程与实帧检查](docs/auto-visual-review.zh-CN.md) · [纯代码图表](examples/production/auto.yaml) · [手册和照片](examples/production/local.yaml) |
| Direct | 剪掉片尾、修改封装或验收现有成片 | [一次裁剪](examples/production/direct.yaml) |
| Pipeline | 明确选择固定流程，或恢复原有项目 | [12 条制作流水线](pipeline_defs/) |

例如，可以直接告诉客户端“用 materials 目录里的 PDF 和照片给新客户演示如何切换模式，只用代码做标注动画，不联网，不生成图片或视频。” 客户端先核实材料，保留出处，再用实拍图制作和验收。没有旁白需求时可以跳过配音。对影响结果的歧义会向您确认，其他假设写入计划。

**动态计划默认关闭联网、素材库检索、图像、视频和音频生成，付费额度为零。** 客户端按授权显式开启。指定纯代码时不能自动改用 Seedance。素材索引按文件内容复用提取结果，支持 PDF、DOCX、XLSX、Markdown、文本、CSV、图片和音视频。扫描件需要另做 OCR。使用 `local.yaml` 前把路径指向实际资料。

```bash
python -m lib.production check examples/production/auto.yaml
python -m lib.production init savings --plan examples/production/auto.yaml
python -m lib.production status savings
python -m backlot open savings
```

这些命令用于检查和初始化，后续由客户端继续执行。Backlot 读取项目自己的步骤、目标、权限、审核证据和暂停原因。详见[制作协议](skills/meta/adaptive-production.md)和[技能目录](skills/catalog.yaml)。

[原子技能与局部返工指南](docs/ATOMIC_WORK_zh-CN.md)提供按操作授权、复用已验收结果、独立返工和两个计划示例。

**验收等级**适用于 Auto 和 Direct。默认使用 Standard，作者自查成片并在本地校验导出文件。观众盲审和最终独立评审默认都关闭，可以分别设置 `blind_review: true` 和 `final_review: true` 开启其中一项或两项。Pro 强制开启两项。两档都保留原创画面的实帧检查、人工确认点和合成前的关键步骤验收。固定流水线和已冻结的项目沿用原流程。

默认每步最多返工两次，阶段之间同一方向最多退回一次，全项目最多退回三次。同一项标准连续两次失败会暂停并要求仲裁或用户决定。达限后保留现有结果，禁止自动增加额度或判定通过。登记的工具和客户端上报的用量计入预算，客户端内部消耗和外部命令需要由客户端约束。

## 流水线

每条流水线都是一个完整的制作工作流，从创意直到成品视频。

| 流水线 | 产出内容 | 最适用场景 |
|----------|-----------------|----------|
| **动画解说 (Animated Explainer)** | 包含研究、旁白、视觉效果、音乐的 AI 生成解说 | 教育内容、教程、主题解析 |
| **动画 (Animation)** | 动态图形、动态排版、动画序列 | 社交媒体、产品演示、抽象概念 |
| **化身代言 (Avatar Spokesperson)** | 数字人驱动的演讲者视频 | 企业通讯、培训、公告 |
| **电影级 (Cinematic)** | 预告片、前导片、基于情绪的剪辑 | 品牌宣传片、前导预告、促销内容 |
| **片段工厂 (Clip Factory)** | 从单一长素材中批量生成经过排名的短视频片段 | 将长内容重制为社交媒体短片 |
| **纪录片蒙太奇 (Documentary Montage)** | 从通过 CLIP 索引的免费影像库和开放档案（Pexels、Archive.org、NASA、Wikimedia、Unsplash）中剪辑出的主题蒙太奇 | 视频随笔、情绪化短片、检索优先的空镜头剪辑、无付费视频生成 API 的真实素材视频 |
| **混合 (Hybrid)** | 源素材 + AI 生成的辅助视觉效果 | 使用图形增强现有画面 |
| **本地化与配音 (Localization & Dub)** | 为现有视频添加字幕、配音并翻译 | 多语言分发 |
| **播客重制 (Podcast Repurpose)** | 将播客精彩片段转化为视频 | 播客营销、音频可视化视频 |
| **屏幕演示 (Screen Demo)** | 精美打磨的软件屏幕录制和演示 | 产品演示、教程、文档 |
| **口播 (Talking Head)** | 以真人出镜为主的演讲视频 | 演示文稿、vlog、访谈 |

固定流水线各有自己的阶段和审批点。常见组合如下。

```
研究 -> 提案 -> 脚本 -> 场景规划 -> 资产生成 -> 剪辑 -> 合成
```

每个阶段都有专门的 **导演技能 (director skill)** — 一个 Markdown 指令文件，指导智能体如何精确执行该阶段。阶段导演按技能调用工具，独立审查员按证据验收。制片人保存检查点，在需要确认时征求您的批准。

> 在固定流水线中，调研要求由各自的清单决定。Auto 和 Direct 按项目资料和授权决定是否需要调研。

---

## 为什么选择 OpenMontage？

大多数 AI 视频工具仅根据提示词提供单一的剪辑片段。OpenMontage 为您提供了一个 **端到端的制作流水线** — 就像真实制作团队所遵循的结构化流程一样，由您的 AI 智能体自动完成。

大多数“免费 AI 视频”技术栈往往暗指“让静态图像动起来”。OpenMontage 固然也能做到这一点，但它还能利用从免费/开源获取的**真实素材**制作完整的视频：在语义上对其进行排名，有目的地进行剪辑，并作为正确的时间线渲染输出。

剪辑您自己的口播素材。从零开始生成一个完全动画化的解说。将长达 2 小时的播客剪辑成十几个社交短片。将您的内容翻译并配音成 10 种语言。用库存影像和 AI 生成的场景构建电影级品牌预告片。**只要制作团队能做出来的东西，OpenMontage 就能编排它。**

- **12 条生产流水线** — 涵盖解说、口播、屏幕演示、电影预告、动画、播客、本地化和纪录片蒙太奇等
- **52 种生产工具** — 涵盖视频生成、图像创建、文本转语音、音乐、音频混合、字幕、画面增强和分析
- **400 多项智能体技能** — 制作技能、流水线导演、创意技巧、质量检查表以及深厚的技术知识包，教导智能体如何像专家一样使用每一种工具
- **参考驱动的创作** — 粘贴您喜欢的视频，智能体会将其转换为脚踏实地的、差异化的制作计划，无需您绞尽脑汁去编撰完美的提示词
- **无需付费视频模型的真实纪录片创作** — 从免费/开源的动态影像和档案材料中制作真正剪辑过的视频，而不仅仅是在图片上加推拉镜头
- **按需调研**。可直接采用本地资料、只核实缺口，或对高风险结论做深入调研。联网需要授权。
- **兼顾免费/本地与云端提供商** — 每一项功能均支持开源的本地替代方案或高级的 API。根据您已有的资源灵活使用。
- **没有供应商锁定** — 自由切换提供商。系统根据 7 个维度（任务契合度、输出质量、控制功能、可靠性、成本效益、延迟、连续性）对所有提供商打分并自动选择最佳匹配项。
- **生产级质量关卡** — 交付承诺强制机制拦截类似 PPT 播放效果的渲染；合成前验证检查避免计划崩溃浪费 GPU 算力；渲染后按计划执行技术检查和实帧检查。每一次提供商选择、风格决定和后备方案都会记录在可审计的决策日志中。
- **内置预算管控** — 执行前进行预估、花费上限和各行动批准阈值设置。没有意外账单。

---

## 工作原理

OpenMontage 采用 **智能体优先 (agent-first) 的架构**。这里没有代码编排器。您的 AI 编程助手本身就是编排器。

### 谁来制作，谁来验收

12 条固定流水线的新项目继续使用[多智能体协作](skills/meta/multi-agent-orchestration.md)。动态计划按每一步的审查要求调用以下角色。

| 角色 | 职责 |
| --- | --- |
| `om-criteria` | 开工前根据用户意图、观众和当前阶段写出可观察的通过条件、失败表现和所需证据。 |
| `om-director` | 根据已冻结的标准和阶段技能制作，交回作品及必要素材。 |
| `om-viewer` | 只看观众描述和匿名成片，逐版写下第一印象和时间码。 |
| `om-reviewer` | 用新上下文复核证据。调研阶段重新查证关键来源和反例，成片阶段把盲审记录与已确认的目标逐项对照。 |
| `om-arbiter` | 存在争议时独立复查证据，建议返工、补证、重订标准或请用户裁决。仲裁本身不能放行。 |

提示词很短时，制片人先利用已有信息。会改变创作方向或验收标准的缺口优先追问，影响较小的推断会标注并在提案时确认。录屏演示关注观众能否复现操作，纪录片关注剪辑是否暗示了无依据的因果关系。两者的验收依据不同。

在 Backlot 展开 **Independent review** 可以查看标准和证据。各轮记录保存在 `projects/<项目名>/reviews/<阶段>/<轮次>/`。程序核对任务标识、证据、版本和导出文件哈希。上下文隔离依赖宿主，多个角色仍可能共享模型和文件系统。无法创建独立任务或无法检查关键证据时，流程暂停并说明原因。旧项目沿用原有检查点约定。要获得完整审查记录，请用新项目 ID 开始制作。

### 从创作意图到成片验收

**这部作品最吸引目标观众的地方是什么？怎样从成片中看出它做到了？** 每个新项目开始时，智能体会把答案和验收标准写进创作策略，在原有的提案或创意简报环节交给您确认。

```mermaid
flowchart TD
    A[用户需求] --> B[理解创作意图与目标观众]
    B --> C[分析题材的创作潜力]
    C --> D[探索多种表达方式]
    D --> E[决定作品的核心优势]
    E --> F[制定创作策略与验收标准]
    F --> G[自主规划制作方法]
    G --> H[调用工具进行制作]
    H --> V[匿名观看并先记录第一印象]
    V --> I[独立审查员对照目标和证据]
    I --> J{核心优势是否成立}
    J -->|执行不到位| G
    J -->|创作策略有问题| D
    J -->|达到预期| K[通过技术检查与必要审批后交付]
```

例如，拍一部关于灯塔的短片，核心优势可以是“让观众先于旁白察觉危险”。前两次扫光建立节奏，第三次光束缺席。审片时，智能体记录实际时间点和看到、听到的内容。

- **执行不到位**。镜头切得太早，观众看不到第三次扫光缺席。保留原策略，从剪辑环节延长停留，再渲染、复看。
- **策略有问题**。目标观众是需要学习排障的维修人员。即使悬念拍得很好，也没有教会他们操作。回到提案或简报，重新比较演示、案例复盘等方式，确认新方向。
- **达到预期**。每份成片都有对应证据，技术检查和必要审批也已通过，才可以交付。无法检查成片时，明确说明缺少的验证。

[创作策略与审片规则](skills/meta/creative-strategy.md)适用于全部 12 条制作流水线。返工时，检查点会保留未受影响的审批，将需要重做的阶段归档到 `history/`。更改已确认的方向、预算或工具仍需遵守原有审批约定。

**Python 提供工具和持久化。** 所有的创意决策、编排逻辑、审查标准和质量标准都存在于可读的指令文件（YAML 清单 + Markdown 技能）中，您可以检查和自定义它们。每一项决定都会被记录，包括考虑过的备选方案、置信度得分以及每次选择背后的推理。

---

## 架构

```
OpenMontage/
├── tools/              # 48 个 Python 工具（智能体的“手”）
│   ├── video/          # 13 个视频生成工具 + 合成、拼接、裁剪
│   ├── audio/          # 4 个 TTS 提供商 + Suno/ElevenLabs 音乐、混合、增强
│   ├── graphics/       # 9 个图像/图形生成工具 + 图表、代码片段、数学动画
│   ├── enhancement/    # 放大、背景移除、面部增强、色彩调色
│   ├── analysis/       # 转录、场景检测、帧采样
│   ├── avatar/         # 数字人、唇形同步
│   └── subtitle/       # SRT/VTT 生成
│
├── pipeline_defs/      # YAML 流水线清单（智能体的“剧本”）
├── skills/             # Markdown 技能文件（智能体的“知识”）
│   ├── pipelines/      # 各流水线阶段导演技能
│   ├── creative/       # 创意技巧技能
│   ├── core/           # 核心工具技能
│   └── meta/           # 审阅者、检查点协议
│
├── schemas/            # 15 个 JSON Schemas（契约验证）
├── styles/             # 视觉风格指导（YAML）
├── remotion-composer/  # React/Remotion 视频合成引擎
├── lib/                # 核心基础设施（配置、检查点、流水线加载器）
└── tests/              # 契约测试、QA 集成测试、评估工具包
```

### 三层知识架构

```
第 1 层: tools/ + pipeline_defs/     "存在什么" — 可执行功能 + 编排
第 2 层: skills/                     "如何使用它" — OpenMontage 的约定和质量门槛
第 3 层: .agents/skills/             "如何工作" — 外部技术知识包
```

每个工具都会声明其依赖哪些第 3 层技能。智能体读取第 1 层了解有哪些可用工具，读取第 2 层了解 OpenMontage 期望的使用方式，当需要时，读取第 3 层获取深入的技术知识。

---

## 支持的提供商

> **包含定价与免费额度的完整设置指南：** [`docs/PROVIDERS.md`](docs/PROVIDERS.md)

<details>
<summary><strong>视频生成 — 15 家提供商</strong></summary>

| 提供商 | 类型 | 备注 |
|----------|------|-------|
| **Kling** | 云端 API | 高质量，速度快 |
| **Seedance 2.0（火山方舟）** | 云端 API | 独立的 `seedance_ark` 官方直连接口 |
| **Runway Gen-4** | 云端 API | 电影级质量，Gen-3 Alpha Turbo / Gen-4 Turbo / Gen-4 Aleph |
| **Google Veo 3** | 云端 API | 长篇幅，电影级。通过 fal.ai 或 HeyGen 接入。 |
| **Grok Imagine Video** | 云端 API | 强大的基于参考图的视频和 xAI 原生短视频生成 |
| **Higgsfield** | 云端 API | 带 Soul ID 以实现角色一致性的多模型编排器 |
| **MiniMax** | 云端 API | 极具成本效益 |
| **HeyGen** | 云端 API | 多模型网关 |
| **WAN 2.1** | 本地 GPU | 免费，提供 1.3B 和 14B 版本 |
| **Hunyuan (混元)** | 本地 GPU | 免费，高质量 |
| **CogVideo** | 本地 GPU | 免费，提供 2B 和 5B 版本 |
| **LTX-Video** | 本地 GPU / Modal | 本地免费，或自托管云 |
| **Pexels** | 素材库 | 免费的库存视频 |
| **Pixabay** | 素材库 | 免费的库存视频 |
| **Wikimedia Commons** | 素材库 | 免费/开放的库存视频和档案录像 |

</details>

<details>
<summary><strong>图像生成 — 10 种工具/提供商</strong></summary>

| 提供商 | 类型 | 备注 |
|----------|------|-------|
| **FLUX** | 云端 API | 业界顶尖质量 |
| **Google Imagen** | 云端 API | Imagen 4 — 高质量、多种长宽比 |
| **Grok Imagine Image** | 云端 API | 强大的图像编辑、风格转换和多图合成 |
| **GPT Image 2** | 云端 API | OpenAI 的图像模型 |
| **Recraft** | 云端 API | 专注于设计的生成 |
| **Local Diffusion** | 本地 GPU | Stable Diffusion，免费 |
| **Pexels** | 素材库 | 免费的库存图片 |
| **Pixabay** | 素材库 | 免费的库存图片 |
| **Unsplash** | 素材库 | 免费的库存图片 |
| **ManimCE** | 本地 | 数学与科学动画 |

</details>

<details>
<summary><strong>文本转语音 (TTS) — 4 家提供商</strong></summary>

| 提供商 | 类型 | 备注 |
|----------|------|-------|
| **ElevenLabs** | 云端 API | 顶级的语音质量 |
| **Google TTS** | 云端 API | 700+ 种声音，50+ 种语言 — 最适合本地化 |
| **OpenAI TTS** | 云端 API | 快速且价格实惠 |
| **Piper** | 本地 | 完全免费，支持离线 |

</details>

<details>
<summary><strong>音乐、音效与后期制作</strong></summary>

**音乐与音效：**

| 提供商 | 类型 | 备注 |
|----------|------|-------|
| **Suno AI** | 云端 API | 生成带人声、歌词的完整歌曲，涵盖所有流派。长达 8 分钟。 |
| **ElevenLabs Music** | 云端 API | AI 音乐生成 |
| **ElevenLabs SFX** | 云端 API | 音效生成 |

**后期制作（始终可用，完全免费）：**

| 工具 | 功能 |
|------|-------------|
| **FFmpeg** | 视频合成、编码、字幕烧录、音频混音 |
| **Video Stitch** | 多片段组装、交叉淡化、画中画、空间布局 |
| **Video Trimmer** | 精确剪切和提取 |
| **Audio Mixer** | 多轨混音、闪避处理（ducking）、淡入淡出 |
| **Audio Enhance** | 降噪、音量标准化 |
| **Color Grade** | 基于 LUT 的色彩调色 |
| **Subtitle Gen** | 从时间戳生成 SRT/VTT 文件 |

**画面增强：**

| 工具 | 功能 |
|------|-------------|
| **Upscale** | Real-ESRGAN 图像/视频放大 |
| **Background Remove** | rembg / U2Net 移除背景 |
| **Face Enhance** | 面部质量增强 |
| **Face Restore** | CodeFormer / GFPGAN 面部修复 |

**分析：**

| 工具 | 功能 |
|------|-------------|
| **Transcriber** | 带有词级时间戳的 WhisperX 语音转文本 |
| **Scene Detect** | 自动检测场景边界 |
| **Frame Sampler** | 智能帧提取 |
| **Video Understand** | CLIP/BLIP-2 视觉-语言分析 |

**化身与唇形同步：**

| 工具 | 功能 |
|------|-------------|
| **Talking Head** | SadTalker / MuseTalk 数字人动画 |
| **Lip Sync** | Wav2Lip 音频驱动的唇形同步 |

**合成与渲染：**

| 引擎 | 类型 | 功能 |
|--------|------|-------------|
| **Remotion** | 本地 (Node.js) | 基于 React 的编程式视频 — 带有弹簧动画的图片场景、数据揭示、章节标题、展示卡片、TikTok 风格的逐词字幕、场景过渡（淡入淡出/滑动/擦除/翻转）、Google Fonts、带淡化曲线的音频，以及 TalkingHead 虚拟人物合成。**当未配置视频生成提供商时，智能体会生成静态图片并由 Remotion 将它们转化为具有完整动画效果的视频。** |
| **HyperFrames** | 本地 (Node.js ≥ 22) | 基于 HTML/CSS/GSAP 的编程式视频 — 动态排版、产品宣传片、发布短片、自定义动态图形、注册区块（数据图表、噪点覆盖、着色器过渡）、网站转视频工作流，以及绑定的 SVG 角色动画。通过 `npx hyperframes` 调用；无需拉取整个 monorepo 代码。 |
| **FFmpeg** | 本地 | 核心视频组装、编码、字幕烧录、音频混音、色彩调色 |

运行时会在提案阶段选择（`render_runtime`）并通过 `edit_decisions` 锁定。在运行时之间静默切换属于治理违规行为 — 详见 `skills/core/hyperframes.md`。

</details>

---

## 风格系统

风格剧本 (Style playbooks) 为您的制作定义了视觉语言：

| 剧本 | 最适用场景 |
|----------|----------|
| **干净专业 (Clean Professional)** | 企业、教育、SaaS |
| **扁平动态图形 (Flat Motion Graphics)** | 社交媒体、TikTok、初创公司 |
| **极简图解 (Minimalist Diagram)** | 技术深度解析、架构 |

剧本控制着排版、调色板、运动风格、音频配置和质量规则。智能体读取剧本并将其统一应用到所有生成的资产中。

---

## 平台输出配置

为所有主流平台内置的渲染配置：

| 配置 | 分辨率 | 宽高比 |
|---------|-----------|--------------|
| YouTube 宽屏 (Landscape) | 1920x1080 | 16:9 |
| YouTube 4K | 3840x2160 | 16:9 |
| YouTube 短片 (Shorts) | 1080x1920 | 9:16 |
| Instagram Reels | 1080x1920 | 9:16 |
| Instagram 动态 (Feed) | 1080x1080 | 1:1 |
| TikTok | 1080x1920 | 9:16 |
| LinkedIn | 1920x1080 | 16:9 |
| 电影级 (Cinematic) | 2560x1080 | 21:9 |

---

## 制作治理

OpenMontage 像对待真正的工程开发一样对待视频制作——在每个阶段都设有质量关卡、审计跟踪和执行控制。

### 质量检验门

- **合成前验证** — 如果违反了交付承诺（例如：“以运动为主”的视频却有 80% 是静态图像），幻灯片风险得分处于危急水平，或缺少渲染器族，则阻止渲染。在浪费 GPU 时间之前拦截崩溃的计划。
- **渲染后技术检查** — 每次渲染后，运行时会运行 ffprobe 验证，在 4 个位置提取帧以检查是否存在黑屏和破损覆盖，分析音频电平是否静音或削峰（clipping），验证是否履行了交付承诺，并检查字幕是否正常。如果审查失败，将不会展示此视频。
- **PPT 风险评分** — 6 维度分析（重复性、装饰性视觉、运动幅度弱、镜头意图、过度依赖排版、不支持的电影级宣称）防止产生“带动画的 PPT”输出。
- **源文件检查** — 当用户提供自己的素材时，系统会探查每个文件（分辨率、编解码器、音频通道、时长）并在做出单一创意决策前建立规划预估。不再凭借文件名来虚构内容。

### 基于评分的提供商选择

所有的工具选择（视频生成、图像生成、TTS、音乐）都要经过一个 7 维度的评分引擎：任务契合度（30%）、输出质量（20%）、控制功能（15%）、可靠性（15%）、成本效益（10%）、延迟（5%）、连续性（5%）。获胜的提供商及其得分将与考虑过的所有备选方案一起被记录在决策跟踪中。

选择器会在打分前对松散的简报上下文进行标准化。如果智能体只知道类似“具有角色一致性的皮克斯风格动画短片”这样的信息，选择器会将其扩展为便于打分的意图和风格信号，而不需要完美预先成型的 `task_context`。

选择器的输出还会展示被选提供商的 `agent_skills`，以便智能体在编写提示词前能立即阅读相关的第 3 层提供商技能。

### 决策审计跟踪

每一个重大的创意和技术选择——提供商选择、风格/剧本选择、音乐曲目、声音选择、渲染器族系，以及任何备选方案或降级——都会被记录下来，包含备选项、置信度得分和推理过程。累积的决策日志跨所有阶段持久保存，这样您就能确切追溯为何输出呈现出最终的模样。

### 预算控制

- 执行前进行**预估** — 查看预计成本
- **锁定**预算 — 在调用前锁定资金
- 事后**结算** — 记录实际开销
- **可配置模式** — `observe` (仅跟踪)、`warn` (超支警告)、`cap` (硬性上限)
- **按行动审批** — 高于特定阈值（默认：0.50 美元）暂停等待确认
- **总预算上限** — 默认 10 美元，完全可配置

没有意外的账单。智能体会在花费之前告诉您需要花多少钱。

---

## 智能体兼容性

各客户端共用[五个角色的定义](skills/meta/agent-roles.json)和同一套检查点。运行前先核对当前版本能否启动独立任务、隔离对话历史并返回任务 ID。项目级角色文件便于发现角色，不能保证客户端已开启所需能力。

| 客户端 | 入口 | 角色目录 |
| --- | --- | --- |
| **Codex** | `AGENTS.md` | `.codex/agents/` |
| **Claude Code** | `CLAUDE.md` | `.claude/agents/` |
| **Cursor** | `.cursor/rules/` | `.cursor/agents/` |
| **GitHub Copilot** | `.github/copilot-instructions.md` | `.github/agents/` |
| **Gemini CLI** | `GEMINI.md` | `.gemini/agents/` |
| **OpenCode** | `AGENTS.md` | `.opencode/agents/` |
| **[MiniMax Code](#minimax-code)** | `AGENTS.md` 和 `@openmontage` | [本地插件](integrations/minimax-code/) |
| **Windsurf 等其他客户端** | `.windsurfrules` 或 `AGENT_GUIDE.md` | 通用角色接口 |

**没有专用配置的客户端也能接入。** 比如要做独立审查，主会话可运行以下命令导出单个角色。

```bash
python scripts/agent_roles.py --role om-reviewer
```

把该角色的指令、引用的技能和本轮审查包交给独立任务。支持启动全新会话的客户端也可以每次新建一个会话，返回真实会话 ID 和结构化结果。仅在同一个对话内切换角色无法满足隔离要求。主会话按[接入协议](skills/meta/multi-agent-orchestration.md)记录宿主能力，缺少必要能力时暂停验收。新增客户端无需修改 12 条流水线。

> **即将推出：** 借助 **Ollama** 和 **LM Studio** 提供本地 LLM 支持 — 无需任何云端大模型即可运行整个生产流水线。

### MiniMax Code

先按[官方指南](https://agent.minimax.io/docs/cli/quick-start)安装并配置 `mcode`。在已完成 `make setup` 的仓库根目录，激活 Python 环境后执行以下命令。在 Windows PowerShell 中用 `.\.venv\Scripts\Activate.ps1` 激活环境。

```bash
source .venv/bin/activate
python scripts/agent_roles.py --install-minimax
mcode plugin list -m local --json
mcode --mode standard
```

检查列表里的 `openmontage@local` 已启用，且有 5 个角色和 1 个技能。在新会话里输入 `@`，选中本地 `openmontage` 插件，再描述需求。例如可以先验证调度。

> 用 OpenMontage 为初中生策划一条 60 秒的月食科普视频。请先核对独立子任务能力，使用不同子会话制定调研标准、做调研和复核来源。到方案审批时暂停，不要生成付费素材。

默认安装位置为 `~/.minimax/plugins/openmontage`。使用 `mcode --profile studio` 时，安装命令末尾加 `~/.minimax-studio`，检查和启动命令也要带 `--profile studio`。安装器不会覆盖不同内容的同名目录。升级时，先将旧插件移到 `plugins` 目录外再安装。

MiniMax Code 负责调度，素材生成服务仍由 OpenMontage 单独配置。详见[任务回执、匿名媒体和验收规则](skills/meta/minimax-code.md)。如果当前版本无法隔离历史、返回独立会话 ID 或读取必要证据，流程将暂停。

---

## 参与贡献

OpenMontage 被设计为高度可扩展的。最常见的两种贡献是：

### 添加新工具

1. 在对应的 `tools/` 子目录中创建一个 Python 文件
2. 继承自 `BaseTool` 并实现工具契约
3. 注册表会自动发现它 — 无需手动注册
4. 如果该工具需要使用指导，添加一个对应的技能 (skill) 文件

### 添加新流水线

1. 在 `pipeline_defs/` 中创建一个 YAML 清单
2. 在 `skills/pipelines/<你的流水线名称>/` 中创建阶段导演技能文件
3. 引用现有的工具 — 或在需要时添加新工具

详见 `docs/ARCHITECTURE.md` 获取完整的技术参考，`docs/PROVIDERS.md` 查看完整的提供商指南（设置、定价、免费额度），以及 `AGENT_GUIDE.md` 了解智能体契约。

### 加入社区

我们使用 [GitHub Discussions](https://github.com/calesthio/OpenMontage/discussions) 来分享作品与想法：

- **[展示与分享](https://github.com/calesthio/OpenMontage/discussions/categories/show-and-tell)** — 分享您制作的视频、好用的提示词，或您发现的创意工作流
- **[想法](https://github.com/calesthio/OpenMontage/discussions/categories/ideas)** — 提出新的流水线、工具、风格指南或集成的建议
- **[问答](https://github.com/calesthio/OpenMontage/discussions/categories/q-a)** — 询问有关设置、流水线或故障排除的问题

制作了超酷的内容？发在“展示与分享”里 — 我们非常期待看到您的成果。

---

## 联系方式

有关更新、发布版以及幕后的开发记录，请关注 [@calesthioailabs](https://x.com/calesthioailabs)。

有关错误反馈、功能请求和工作流讨论，请使用 [GitHub Issues](https://github.com/calesthio/OpenMontage/issues) 和 [GitHub Discussions](https://github.com/calesthio/OpenMontage/discussions)，以确保每件事都能保持可见和可操作。

---

## 测试

```bash
# 运行契约测试（无需 API 密钥）
make test-contracts

# 运行所有测试
make test
```

---

## 许可证

[GNU AGPLv3](LICENSE)

---

**OpenMontage** — 拥有真正质量把控、由您的 AI 助手编排的生产级视频制作系统。

如果这个项目对您有帮助，点一个 Star 对我们意义重大 —— 这也能帮助其他人发现它。
