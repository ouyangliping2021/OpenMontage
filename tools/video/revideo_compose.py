"""Local animation rendering on sealed OpenMontage projects."""

from pathlib import Path
import subprocess

from tools.base_tool import BaseTool, DependencyError, ToolResult


class RevideoCompose(BaseTool):
    name = "revideo_compose"
    capability = "video_post"
    provider = "revideo"
    dependencies = ["cmd:node", "cmd:ffmpeg", "cmd:ffprobe"]
    install_instructions = "Install Chromium and run make install-animation"
    input_schema = {
        "type": "object",
        "required": ["project_dir", "mode"],
        "properties": {
            "project_dir": {"type": "string"},
            "mode": {"enum": ["stills", "preview", "master", "final"]},
            "profile": {"enum": ["h264", "prores422", "prores4444"]},
            "supersample": {"enum": [1, 2, 3]},
            "fps": {"type": "integer", "minimum": 12, "maximum": 60},
        },
    }
    output_schema = {
        "type": "object",
        "properties": {
            "runtime": {"type": "string"},
            "shading": {"type": "string"},
            "state": {"type": "string"},
            "video": {"type": "string"},
            "master": {"type": "boolean"},
            "keyframes": {"type": "object"},
            "inspection": {"type": "array"},
            "profile": {"type": "string"},
            "supersample": {"type": "integer"},
            "sound_cues": {"type": "array"},
            "cache": {"type": "object"},
            "motion_check": {"type": "object"},
        },
    }

    def check_dependencies(self):
        from lib.animation_render import installed, browser

        super().check_dependencies()
        if not browser() or not installed(self.provider):
            raise DependencyError(self.install_instructions)

    def execute(self, inputs):
        from lib.animation_render import render

        try:
            if not isinstance(inputs.get("fps", 30), int):
                raise ValueError("Use integer fps")
            from lib.production_plan import load_plan

            project = Path(inputs["project_dir"]).resolve()
            if load_plan(project).runtime != self.provider:
                raise ValueError(f"Expected runtime {self.provider}")
            data = render(
                project,
                inputs["mode"],
                inputs.get("fps", 30),
                inputs.get("profile", "h264"),
                inputs.get("supersample", 1),
            )
            return ToolResult(success=True, data=data)
        except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
            return ToolResult(success=False, error=str(exc))


class PixiJSCompose(RevideoCompose):
    """Render the same approved animation tracks through PixiJS and @pixi/3d."""

    name = "pixijs_compose"
    provider = "pixijs"
