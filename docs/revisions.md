# 成片局部修改

项目显示 `finished` 后，仍能在**同一个项目**中修改画面。例如，直接告诉 Agent “把第二场第 9 到 12 帧右下角的价格改为 99 元，其他画面和声音全部保留，先给我看预览”。

Agent 先核对成片版本、场景和帧号，再生成有独立路径的预览。确认后切换当前交付版本。原始成片、方案、场景源文件、审核记录和检查点都保留。全过程无需重启制作或新建项目。

## 选择修改范围

在仓库根目录激活 Python 环境。下文用示例项目 `wheel` 和场景 `relay`，实际使用时换成自己的项目和场景 ID。

```bash
python -m lib.production revise wheel status
```

查看 `current`、`video`、`fps` 和 `scenes`。每场的 `first` 和 `last` 是该场在全片中的首尾帧号，`frames` 是帧数。有多个导出时，每条命令都要在操作名后指定 `--output 1` 等序号。

**这里的帧号从 1 开始，区间包含首尾。** `--frames` 按场景内的帧号填写。假设第二场的 `first` 为 73，则第二场第 1 帧是全片第 73 帧，第 9 帧是全片第 81 帧。不要把原始渲染器从 0 开始的帧索引直接填进来。

| 要改的内容 | 范围参数 |
| --- | --- |
| 指定一整场 | `--scene relay --whole-scene` |
| 场内第 12 帧 | `--scene relay --frames 12` |
| 场内第 9 到 12 帧 | `--scene relay --frames 9-12` |
| 场内第 1、6、11 到 13 和 72 帧 | `--scene relay --frames 1,6,11-13,72` |
| 这些帧内的一个矩形 | 在帧选择之后追加 `--box 320 194 128 48` |

矩形参数依次为左上角的横坐标、纵坐标、宽度和高度，单位为像素，左上角原点是 (0, 0)。在常见的 YUV 4:2:0 成片上四项都要为偶数，避免改到邻近像素共享的色度。区域越界或未对齐会拒绝执行。省略矩形时，选中帧的整幅画面都允许变化。只改一块字幕或图标时，请明确框选区域。

一次只修改一场。未指定范围、重复帧、越界、未知场景均会报错。跨场需求分开预览和确认，后续操作会读取刚确认的版本。

## 选一种修改方式

### 从原设计局部更新

Direct、Director、Director Promo 可以用 `--patch` 修改指定场景的设计。渲染器只绘制所选帧，并沿用原镜头时间和场景上下文。导演项目继续使用原有美术设定、配色和因果约束。

例如在 [relay 示例](../examples/pixijs/relay.py)里，将轮子上白色标记的位置移近圆心。把下面的内容保存为 `wheel-change.yaml`。

```yaml
art:
  nodes:
    wheel:
      parts:
        "1":
          position: [40, 30]
```

这里的 `"1"` 是设计数组的第二个元素。补丁合并对象字段，数组使用从 0 开始的索引指定元素，直接给出列表则替换该列表。

```bash
python -m lib.production revise wheel preview --scene relay --frames 1,6,11-13,72 --patch wheel-change.yaml --reason "把轮子上的标记移近圆心"
```

需要改整场时，把 `--frames ...` 换成 `--whole-scene`。可以对同一场多次打补丁。若之前仅改过部分帧，同一条新补丁会分别应用到各帧最近一次确认的设计，避免抹掉已经确认的差异。

也可以用 `--design path/to/design.json` 提供同一场景的完整新设计。它会替换选中帧的设计，适用于明确要重做这些帧的情况。成片的时长、声音和帧率固定。修改矩形或替换素材后，这些帧不再完全对应一个设计。再次修改这些帧时使用完整设计或基于当前画面的替换素材。

### 抽帧并替换图片或片段

四种模式都可以使用本地替换素材。普通 Auto 项目会优先读取已保存的分场表。没有分场表时，使用 `--scene video` 和全片帧号，Agent 不会猜测切点。

```bash
python -m lib.production revise wheel extract --scene relay --frames 9-12
```

命令从当前版本导出原分辨率 PNG。将编辑好的图片放入项目的 `assets/fixed/` 目录，保留文件名 `frame-00000009.png` 到 `frame-00000012.png`，再运行以下命令。

```bash
python -m lib.production revise wheel preview --scene relay --frames 9-12 --replace assets/fixed --box 320 194 128 48
```

`--replace` 使用项目相对路径并遵守原有素材权限。单帧可直接指定一张 PNG。多帧可指定图片目录或等长的 MP4/MOV。图片必须保持原分辨率，矩形在合入时生效。文件夹只读取选中的场内帧号。视频的画幅、帧率、帧数必须匹配，按帧号升序依次使用画面，忽略替换视频的声音。工具不会自动补帧、拉伸或移动后面的场景。

## 审看、采用与撤销

`preview` 的 `video.path` 指向可播放的候选成片。`revision` 是本次预览的唯一编号。检查 `frames`、`absolute_frames`、`changed`、`rendered_frames` 和 `verified_unchanged`，分别对应选择的场内帧、全片帧、实际改变的场内帧、重新绘制的帧数和确认未变的全片帧数。播放改动前后及相邻切点，检查文字、动作、声音和衔接。只有真正审看后才能采用。

以下命令中的 `REV` 替换为预览编号。按需选择操作。

```bash
python -m lib.production revise wheel accept REV --observation "填写实际审看到的帧号和画面变化"
python -m lib.production revise wheel discard REV
python -m lib.production revise wheel undo REV
python -m lib.production revise wheel history
python -m lib.production status wheel --brief
```

- `accept` 把审看的预览设为当前版本，`status` 的 `delivery` 会指向新文件。始终交付该路径，原始 `renders/final.mp4` 保持原样。
- `discard` 放弃一份未采用的预览。`undo` 只可撤销当前版本并恢复其上一个版本。每次操作都保留历史和文件。
- 同时试做多个方案后，采用其中一个会使其余旧预览失效。撤销也会使旧预览失效。文件被篡改、预览过期或原项目未通过完整性检查时，不允许采用。
- `checks` 列出本次审看要求。原项目有人审时，获得用户对本次成片的真实确认后才能传 `--human-approved`。宣传片需要新的独立初看。配置了独立初看或终审的项目，必须用 `--evidence FILE` 附上新版本对应的实际记录。旧版批准不会自动沿用。
- 独立记录为 JSON 或 YAML，包含 `revision`、`sha256`（取 `video.sha256`）、`creator`（创作者任务 ID）和 `accepted`（布尔值）。按 `checks` 提供 `viewer` 或 `reviewer` 对象，两者分别包含 `task_id` 与 `observation`。各角色必须相互独立。记录由宿主 Agent 提供，程序校验版本和字段，无法代替真实观众或验证审片者身份。

## 保真范围与开销

每次生成候选片都使用本地 FFmpeg。原场景外的设计和其他制作步骤不重新执行。为避免帧间压缩改变附近画面，程序需要读取整条成片并无损编码新文件。这会消耗时间和磁盘空间，文件大小可能明显增加。普通 MP4 使用无损 H.264，MOV 和含透明通道的高位深素材使用 FFV1/MOV，部分播放器需要额外解码支持。

程序以原生像素格式逐帧比对解码后的 SHA-256。未选帧必须与上一版相同，指定矩形时仅合入选区内的样本。音频按原始数据包复制并核对内容和时间戳。画面尺寸、总帧数、时间轴或音轨校验不通过时，当前版本保持不变。

目前支持从零起始、恒定帧率的单视频轨成片，可含多条音轨。暂不支持变帧率、旋转元数据、额外字幕轨、修改时长或重新混音。抽帧和预览沿用项目调用预算。无需调用云端生成服务，也不扩大原有权限。
