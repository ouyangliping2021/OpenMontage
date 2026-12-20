# Auto 原创视频的视觉验收

## 从一条错误的通过记录说起

[《坠入黑洞》旧版](https://github.com/ouyangliping2021/OpenMontage/tree/d5774f72f8c68a32d534d54a5b4263473cd8021c/films/freefall) 的制作包里有 `src/plan.yaml`、`src/criteria.json` 与 `review.json`。三个文件一起看，能复现问题。

- 计划从脚本走到配音，再直接合成。没有一项输入说明哪些内容由光照、机位或人的动作来表现。
- 33 至 61 秒先后讲两种黑洞，却持续复用左侧标题和右侧人物。62 至 72 秒的视角变化也主要靠文字交代。85 秒之后计时器与主体争夺注意力。
- 验收覆盖了物理、字幕、声音和画面运动。能正确复述内容、没有明显技术故障就有机会通过。审查者未被要求为美术、摄影、图形分别指出画面依据。

上一版的验收只能说明已测项目通过。项目内的独立角色可以使用同一种模型，共享审美盲点。真正判断受众反应时仍然值得做真人试映。

## 新项目怎么用

在计划里写下三项可看见的选择。下面的例子针对叙事型科学动画。

```yaml
visual_direction:
  art: 同一束光要在面罩、织物和灯罩上呈现不同质感。检查最弱的暗场。
  camera: 从灯的特写换到黑洞前的远景，再回到同一盏灯。切换后仍能认出人物。
  graphics: 只在比较信号间隔时出现时间标记。缩到手机宽度，读数不遮挡信号。
```

新建的 standard 和 pro 级 Auto 项目只要使用视觉创作类技能，就会获得默认检查。写入上述字段可定制检查，也可让其他 Auto 或 Direct 项目主动启用。既有项目按原冻结记录复验。单纯修剪素材的 Direct 任务和固定流水线保持原流程。

1. 立项时用 `python -m lib.production status 项目名` 查看 `visual_tests`。对高风险动作先试做一个短片段，另看最空、最密的两帧。把试片暴露的问题与修改结论作为声明的输入传给合成。可用的技能有 `taste`、`cinematography`、`type`、`feasibility_test`。
2. 系统在合成时把三项测试与项目独有的标准一起冻结。观众仅接收匿名媒体和受众描述，不能看到创作目标与测试。
3. 独立审查者查看实际文件，在 `checks` 中分别提交 `visual_art`、`visual_camera` 和 `visual_graphics`。每个通过项都要给出 `evidence` 和 `samples`，后者为含有 `output_path`、`at_seconds`、`observation` 的数组。美术和镜头各至少给每个版本两个不同时刻，图形至少一个。定位到原始输出路径并使用片内秒数。
4. 如果只有读得清楚、没有黑帧之类的证据，不能据此断言镜头设计成立。确实失败填 `fail`，缺证据填 `unknown`，并按已有规则退回。程序约束证据是否齐全，具体审美与叙事效果由审查者判断。

回归用例见 `tests/lib/test_adaptive_production.py` 中的 `test_dispatch_and_actual_export` 与 `test_direction_handoff_and_legacy_plans`。
