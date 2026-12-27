"""Offline PixiJS 3D acceptance film. Run with python -m examples.pixijs.melanoma FOLDER."""

import argparse
import json
from pathlib import Path

from pydantic import TypeAdapter

from examples.pixijs.cells import build
from examples.pixijs.studies import Study, backend_inputs, shot
from lib.animation_render import _paint
from lib.preproduction import assemble, contract
from lib.production_plan import Plan
from lib.animation_media import media_files, resolve
from lib.animation_scene import compile_scene, resolve_cues

DURATION = [8, 8.5, 9, 10, 7.5, 9, 9, 10]
STORY = [
    (
        "search",
        "寻找残留的黑色素瘤细胞",
        "T 细胞靠近肿瘤细胞",
        "视角转至两者之间的接触面",
        "scout",
        "tumour",
    ),
    (
        "signature",
        "肿瘤的独特标记",
        "膜上呈递一段异常蛋白片段",
        "放大呈递复合物上的新抗原",
        "tumour",
        "complex",
    ),
    (
        "message",
        "个性化 mRNA 疫苗",
        "展开编码信息的单链示意",
        "多段不同的候选新抗原对应同一条信息链",
        "rna",
        "code",
    ),
    (
        "present",
        "抗原呈递",
        "抗原片段在呈递细胞表面出现",
        "与其匹配的 T 细胞靠近并识别它",
        "signal",
        "scout",
    ),
    ("expand", "特异性 T 细胞扩增", "激活的 T 细胞分裂", "子细胞分开并向目标移动", "original", "copy"),
    (
        "brake",
        "免疫检查点",
        "肿瘤细胞的 PD-L1 接近 PD-1",
        "受体结合后 T 细胞侧信号减弱",
        "ligand",
        "receptor",
    ),
    ("block", "帕博利珠单抗", "抗体的结合臂占据 PD-1", "PD-L1 无法接近结合位点", "antibody", "ligand"),
    (
        "attack",
        "联合治疗的思路",
        "T 细胞识别同样的新抗原",
        "T 细胞释放细胞毒性颗粒，肿瘤细胞收缩",
        "scout",
        "tumour",
    ),
]
COLORS = {
    "melanoma": "#D13B61",
    "presenter": "#8468E9",
    "lymphocyte": "#21C7BF",
    "antibody": "#FFF2CD",
    "peptide": "#FFBD34",
    "strand": "#FF9B26",
    "mhc": "#B092FF",
    "pd1": "#53F7DF",
    "ligand": "#FA7095",
}
FPS = 24
OFFSET = (520, 300)


def study(index):
    name, title, process, reaction, a, b = STORY[index]
    duration = DURATION[index]
    beats = [
        (t * duration, a if i < 3 else b, process if i < 3 else reaction)
        for i, t in enumerate([0, 0.23, 0.41, 0.55, 0.81, 0.99])
    ]
    s = Study(name, title, process, reaction, "示意图中的颜色和尺度只用于区分结构。", beats)
    s.plan.update(duration_seconds=duration, audience="希望了解黑色素瘤术后辅助治疗研究的公众")
    s.plan["success_test"] = "观众能解释这一段可见的变化及其原因。细胞、分子和相对尺度均为示意。"
    for beat in s.staging["beats"]:
        beat["cue"] = "沿画面追踪" + beat["focus"] + "的变化"

    s.shape_language = "朱红色肿瘤，青色免疫细胞，金色新抗原"
    s.layout.update(camera="追踪识别与阻断发生的接触面", clearances="下方留给中文解说", placements={})
    s.sets.update(objects={}, world="微观组织环境")
    s.motion.update(world=[2200, 1300], depth_range=[-1600, 700], nodes={}, shots=[])
    materials = {k: {"fill": v} for k, v in COLORS.items()}
    materials["peptide"]["pbr"] = {"toon": {"bands": 4, "rim_intensity": 0.6}}
    materials["strand"]["pbr"] = {
        "shader": {
            "color": "rgb + vec3(1.0,0.46,0.04)*pow(max(0.0,cos(p.x*0.036-t*2.8)),12.0)",
            "displacement": "1.5*sin(t*2.0+p.x*0.06)",
        }
    }
    materials["field"] = {
        "fill": "#08152E",
        "gradient": {
            "kind": "radial",
            "start": [-50, -60],
            "end": [0, 0],
            "radius": 730,
            "stops": [
                {"offset": 0, "color": "#184461"},
                {"offset": 0.68, "color": "#081934"},
                {"offset": 1, "color": "#040D21"},
            ],
        },
    }
    materials["speck"] = {"fill": "#235675"}
    s.motion["style"] = {
        "background": "#071329",
        "materials": materials,
        "vignette": 0.26,
        "lighting": {
            "environment": "none",
            "exposure": 1.02,
            "lights": [
                {
                    "position": [-3, -4, 4],
                    "color": "#FFF3EC",
                    "intensity": 3,
                    "keys": [
                        {
                            "event": "reply",
                            "at": 0,
                            "position": [1, -4, 4],
                            "intensity": 2.65,
                            "color": "#FFF5E1",
                        },
                        {"at": duration, "position": [3, -3, 4], "intensity": 3.1, "color": "#FFFDF1"},
                    ],
                },
                {"position": [-2, 1, 1], "intensity": 1.45, "color": "#7EC8FF"},
                {"position": [1, -1, -1], "intensity": 5.2, "color": "#80E8FF"},
                {"position": [1, 2, 0], "intensity": 1.1, "color": "#F49CC6"},
            ],
        },
    }
    s.add(
        "field",
        [0, 0, 2000, 1140],
        -10,
        "微观景深背景",
        [{"kind": "rect", "size": [2000, 1140], "position": [1000, 570], "material": "field"}],
        layer="far",
    )

    def actor(id, asset, x, y, scale, z=0, rz=0, ry=0, opacity=1, **extra):
        cell = asset in ("melanoma", "lymphocyte", "presenter")
        size = scale * (200 if cell else 125 if asset == "antibody" else 48 if asset == "peptide" else 80)
        channels = []
        if cell:
            for part in ("membrane", "receptors", "vesicles"):
                channels.append(
                    {
                        "node": part,
                        "property": "weights",
                        "keys": [
                            {"at": t * duration, "value": [v]}
                            for t, v in [(0, 0), (0.28, 0.72), (0.5, 0.1), (0.8, 0.94), (1, 0.18)]
                        ],
                    }
                )
        if asset == "strand":
            for part in ("backbone", "base0", "base1", "base2"):
                channels.append(
                    {
                        "node": part,
                        "property": "rotation",
                        "ease": "linear",
                        "keys": [{"at": 0, "value": [0, -22, 0]}, {"at": duration, "value": [212, 21, -7]}],
                    }
                )
        model = dict(
            asset="assets/" + asset + ".glb",
            rotation=[0, ry, rz],
            channels=channels,
            units=scale,
            override_material=asset == "peptide",
            **extra,
        )
        s.add(
            id,
            [x + OFFSET[0] - size / 2, y + OFFSET[1] - size / 2, size, size],
            len(s.motion["nodes"]),
            asset,
            [{"kind": "rect", "position": [size / 2, size / 2], "thickness": size, "material": asset}],
            depth=z,
            model3d=model,
            opacity=opacity,
        )

    def move(id, i=0, j=5, **kwargs):
        label = f"motion{len(s.events['steps'])}"
        s.step(label, id, "secondary", i, j, s.sets["objects"][id]["job"], kwargs, reference="field")

    def cause(**kw):
        s.step("cause", a, "process", 0, 3, process, kw, [(0.5, 0.5, "gold")], reference=b)

    def reply(**kw):
        s.step(
            "reply", b, "reaction", 3, 5, reaction, kw, [(0.5, 0.5, "gold")], after=["cause"], reference=a
        )

    def view(start, x, y, zoom, finish, yaw, pitch, focus=None, ao=False):
        options = {}
        if focus:
            options["dof"] = {"focus": focus, "range": 140, "falloff": 280, "blur": 6}
        if ao:
            options["ssao"] = {"samples": 6, "intensity": 0.85, "radius": 17, "bias": 0.7}
        s.motion["shots"].append(
            shot(
                start,
                center=[x + OFFSET[0], y + OFFSET[1]],
                pitch=pitch,
                yaw=yaw,
                zoom=zoom,
                end_zoom=finish,
                distance=1350,
                match_cut=False,
                blend=1.15 if start else 0,
                **options,
            )
        )

        s.motion["shots"][-1].update(
            framing=("俯视" if pitch > 0 else "仰视") + ("局部反应" if start else "事件起始位置"),
            purpose=reaction if start else process,
        )

    # A diffuse, three-dimensional field of small vesicles. Keep it behind the subject.
    s.add(
        "fluid",
        [999, 569, 2, 2],
        0,
        "组织液中的微粒",
        [{"kind": "rect", "material": "speck", "position": [1, 1], "thickness": 1}],
        depth=-395,
        opacity=0,
    )
    move(
        "fluid",
        gpu_particles={
            "count": 3200,
            "seed": 381 + index,
            "continuous": True,
            "space": "local",
            "lifetime": 9,
            "extent": [960, 600, 470],
            "velocity": [-14, -4, 4],
            "spread": [10, 12, 22],
            "size": 5.6,
            "alpha": 0.24,
            "colors": ["#61BDDB", "#3987AC", "#C4EFFF"],
            "turbulence": 15,
        },
    )
    if index == 0:
        actor(a, "lymphocyte", 90, 338, 1.13, 95)
        actor(b, "melanoma", 727, 206, 1.76, -42)
        actor("clone", "lymphocyte", 405, 67, 0.8, -442)
        actor("nest", "melanoma", 925, 330, 1.72, -330)
        move("clone", delta=[115, 37], turn=76)
        move("nest", delta=[-40, -18], turn=-20)
        cause(delta=[292, -105], via=[156, -128], turn=67, depth_delta=-82)
        reply(delta=[-48, 22], turn=-15)
        view(0, 466, 256, 0.84, 1.05, -9, 13, a)
        view(2, 531, 237, 1.05, 1.23, 15, -7, b)
    elif index == 1:
        actor(a, "melanoma", 475, 531, 2.53)
        actor("complex", "mhc", 475, 265, 1.18)
        actor("marker", "peptide", 475, 189, 1.07, 0)
        for i, x in enumerate([289, 662]):
            actor("other" + str(i), "mhc", x, 350, 0.95, -66, 38 - i * 76)
        cause(turn=7, delta=[0, -14])
        move("complex", 0, 3, delta=[0, -14])
        move("marker", 0, 3, delta=[0, -14])
        reply(delta=[0, -8], scale=1.2)
        move("marker", 3, 5, delta=[0, -23], scale=1.2)
        view(0, 478, 279, 0.92, 1.35, 18, 13, "marker")
        view(2, 475, 186, 1.52, 3.05, -14, -9, "marker", True)
    elif index == 2:
        actor(a, "strand", 418, 277, 1.44, 0)
        actor("code", "peptide", 482, 253, 1.15, 18, opacity=0.035)
        for i, x in enumerate([265, 700]):
            actor(f"epitope{i}", "peptide", x, 265, 0.92, 6, rz=12 - i * 19, opacity=0)
            move(f"epitope{i}", 3, 5, fade=1, delta=[0, -97], scale=1.5, turn=(-26 if i else 21))
        cause(delta=[60, 35], turn=9, depth_delta=27)
        reply(delta=[0, -94], via=[38, -71], scale=1.6, turn=-11, fade=0.965)
        view(0, 455, 273, 1.65, 1.12, -12, -17, a)
        view(2, 487, 258, 1.1, 1, 8, 8)
    elif index == 3:
        actor("apc", "presenter", 112, 247, 1.97)
        actor("display", "mhc", 300, 246, 1.54, 0, rz=-90)
        actor(a, "peptide", 306, 246, 1.65, rz=90)
        actor(b, "lymphocyte", 862, 244, 1.55)
        actor("reader", "mhc", 718, 246, 1.16, 0, rz=90)
        cause(delta=[95, 0], turn=8, scale=1.08)
        reply(delta=[-234, 0], turn=-26, depth_delta=1)
        move("reader", 3, 5, delta=[-234, 0])
        view(0, 354, 248, 1.35, 1.62, 11, 4, a)
        view(2, 442, 245, 1.08, 1.41, -13, -7, a, True)
    elif index == 4:
        actor(a, "lymphocyte", 472, 241, 1.43)
        actor(b, "lymphocyte", 467, 241, 1.24, -132)
        cause(delta=[-103, -12], turn=-50, scale=0.85)
        move(b, 0, 3, delta=[130, 26], depth_delta=134, turn=32)
        reply(delta=[122, -84], turn=46, depth_delta=103, scale=0.88)
        move(a, 3, 5, delta=[245, 56], depth_delta=-136, turn=50)
        for i in range(3):
            actor(
                "sister" + str(i),
                "lymphocyte",
                70 + i * 138,
                90 + 144 * (i % 2),
                0.8,
                -560 - i * 72,
                opacity=0.1,
            )
            move("sister" + str(i), 2, 5, fade=0.9, delta=[200, 72], turn=51, depth_delta=170)
        view(0, 480, 250, 1.18, 1.02, -11, 10, a)
        view(2, 535, 246, 1.03, 0.88, 12, -15, b)
    elif index in (5, 6):
        actor("left", "lymphocyte", 54, 251, 2.83)
        actor("receptor", "pd1", 323, 251, 1.64, rz=-90)
        actor("right", "melanoma", 962, 251, 2.91)
        actor("ligand", "ligand", 695, 251, 1.64, rz=90)
        if index == 5:
            cause(delta=[-112, 0], via=[-105, -5])
            move("right", 0, 3, delta=[-112, 0])
            reply(delta=[-13, 0], turn=-4)
            move("ligand", 3, 5, delta=[-13, 5], turn=4)
            move("left", 3, 5, delta=[-13, 0])
            move("right", 3, 5, delta=[-13, 0])
            move(
                "receptor",
                0,
                3,
                gpu_particles={
                    "count": 2800,
                    "colors": ["#44FBE0", "#2FC1FF"],
                    "duration": 2.2,
                    "offset": [0, 0, 0],
                    "velocity": [-118, 0, 0],
                    "spread": [48, 74, 50],
                    "size": 6,
                    "alpha": 0.62,
                    "lifetime": 2.15,
                },
            )
            view(0, 494, 263, 1.32, 1.52, 8, 8, "receptor")
            view(2, 464, 251, 1.75, 1.57, -9, -4, "ligand", True)
        else:
            actor("antibody", "antibody", 580, 65, 1.18, 30, rz=-90)
            cause(
                delta=[-60, 133],
                turn=-1,
                via=[-95, 75],
                depth_delta=-30,
                performance={"clip": "float", "speed": 0.54, "loop": True},
            )
            move("antibody", 3, 5, performance={"clip": "dock", "speed": 0.63, "blend": 0.47})
            reply(delta=[30, 0], via=[-109, 10], turn=-4)
            move("right", 3, 5, delta=[30, 0], via=[-109, 10])
            view(0, 499, 213, 1.21, 1.43, 13, -10, "antibody")
            view(2, 492, 250, 1.62, 1.36, -11, 6, "receptor", True)
    else:
        actor(a, "lymphocyte", 209, 234, 1.59)
        actor(b, "melanoma", 703, 246, 1.72)
        actor("marker", "peptide", 508, 239, 0.98, rz=87)
        actor("display", "mhc", 548, 239, 0.63, rz=90)
        actor("antibody", "antibody", 410, 291, 0.56, rz=-90)
        actor("receptor", "pd1", 316, 320, 0.85, rz=-90)
        cause(delta=[118, 0], turn=22)
        for n in ("antibody", "receptor"):
            move(n, 0, 3, delta=[118, 0])
        reply(delta=[56, 4], scale=0.56, turn=-24)
        for n in ("marker", "display"):
            move(n, 3, 5, delta=[125, 3], scale=0.56)
        move(
            a,
            3,
            5,
            gpu_particles={
                "count": 125,
                "blend": "normal",
                "colors": ["#5AFFEA", "#FFDD78"],
                "velocity": [158, -8, 0],
                "spread": [20, 84, 78],
                "duration": 1.45,
                "offset": [144, -7, 48],
                "size": 9.5,
                "alpha": 0.96,
                "lifetime": 1.37,
            },
        )
        view(0, 480, 269, 0.99, 1.17, -11, 8, "marker")
        view(2, 548, 254, 1.13, 0.87, 12, -11, "marker")
    return s


def drafts(index):
    s = study(index)
    data = backend_inputs(s, "pixijs")
    data["direction"].update(
        materials="细胞膜采用有起伏的网格，新抗原用分级明暗突出。",
        lighting="冷色轮廓光分离细胞边缘，主光方向随识别或结合时刻变化。",
    )
    data["direction"]["palette"].extend(
        stop["color"] for stop in s.motion["style"]["materials"]["field"]["gradient"]["stops"]
    )
    for action in data["choreography"][s.name].values():
        if len(action["read"]) < 4:
            action["read"] = "追踪部件 " + action["read"]
    # The WebGL pass verifies the rendered silhouette, including partial occlusion.
    data["blocking"][s.name]["marks"] = {}
    return validate_drafts(data)


def validate_drafts(data):
    for phase in ("direction", "events", "sets", "art", "layout", "staging", "choreography", "blocking"):
        if phase == "staging":
            data[phase] = resolve_cues(data[phase], data["events"], [])
        adapter = TypeAdapter(contract(phase))
        data[phase] = adapter.dump_python(adapter.validate_python(data[phase], strict=True))
    return data


def compile_study(project, index, data=None):
    data = drafts(index) if data is None else data
    k = STORY[index][0]
    data["motion"] = assemble(data)

    data["staging"][k]["carry"] = []
    scene = compile_scene(k, data["scenes"]["scenes"][0], data, [960, 540], None)
    plan = Plan.model_validate(data["plan"])
    scene["media"] = media_files(project, plan, scene)
    resolve(project, plan, [scene])
    return scene


def run(project, index, mode, reuse_design=False):
    dest = project / str(index) / mode
    dest.parent.mkdir(exist_ok=True, parents=True)
    design = dest.parent / "design.json"
    if reuse_design:
        data = validate_drafts(json.loads(design.read_text()))
    else:
        data = drafts(index)
        design.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    if mode == "design":
        return
    dest.mkdir(exist_ok=True)
    scene = compile_study(project, index, data)
    for key in ("timing", "model_inventory", "shot_list"):
        (dest / (key + ".json")).write_text(json.dumps(scene[key], indent=2, ensure_ascii=False))
    result = _paint(dest, [scene], FPS, mode, None, runtime="pixijs")
    (dest / "review.json").write_text(json.dumps(result, indent=2))
    print(index, mode, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("mode", choices=["assets", "design", "stills", "master"])
    parser.add_argument("indices", type=int, nargs="*")
    parser.add_argument("--reuse-design", action="store_true", help="Render the edited chapter design.json")
    args = parser.parse_args()
    if args.mode == "assets":
        build(args.project / "assets")
    else:
        for i in args.indices or range(len(STORY)):
            run(args.project.resolve(), i, args.mode, args.reuse_design)
