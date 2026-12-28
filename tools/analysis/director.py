"""Read-only adapters for the same measurements used by the Direct workflow."""

import subprocess
from pathlib import Path

from lib.director.analysis import revision_compare, shot_analyzer
from tools.base_tool import BaseTool, ToolResult


class ShotAnalyzer(BaseTool):
    name = "shot_analyzer"
    capability = "analysis"
    provider = "opencv"
    capabilities = ["cut_timing", "shot_lengths"]
    fields = ("shot_analysis", "pacing")
    dependencies = ["cmd:ffmpeg", "cmd:ffprobe", "python:cv2"]
    install_instructions = "Install FFmpeg and requirements.txt"
    user_visible_verification = [
        "Check timestamps against the source. Inspect weak features and missed cuts."
    ]
    input_schema = {
        "type": "object",
        "required": ["input_path"],
        "properties": {"input_path": {"type": "string", "minLength": 1}},
    }
    output_schema = {
        "type": "object",
        "properties": {"measurements": {"type": "object", "minProperties": 1}},
    }

    def measure(self, files):
        report = shot_analyzer(files["input_path"])
        return {k: report[k] for k in self.fields}

    def execute(self, inputs):
        try:
            files = {k: Path(inputs[k]).resolve(strict=True) for k in self.input_schema["required"]}
            if inputs.get("project_dir"):
                root = Path(inputs["project_dir"]).resolve()
                if not all(f.is_relative_to(root) for f in files.values()):
                    raise ValueError("Use files inside this project")
            return ToolResult(success=True, data={"measurements": self.measure(files)})
        except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
            return ToolResult(success=False, error=str(exc))


class MotionAnalyzer(ShotAnalyzer):
    name = "motion_analyzer"
    capabilities = ["sparse_flow", "affine_image_motion"]
    fields = ("motion_analysis",)


class CompositionAnalyzer(ShotAnalyzer):
    name = "composition_analyzer"
    capabilities = ["contrast_centroid", "sharpness", "luma"]
    fields = ("composition_analysis",)


class PaletteAnalyzer(ShotAnalyzer):
    name = "palette_analyzer"
    capabilities = ["dominant_swatches", "relative_area"]
    fields = ("color_analysis",)


class RevisionCompare(ShotAnalyzer):
    name = "revision_compare"
    provider = "pillow"
    capabilities = ["image_difference"]
    dependencies = ["python:PIL"]
    input_schema = {
        "type": "object",
        "required": ["input_path", "after_path"],
        "properties": {
            "input_path": {"type": "string", "minLength": 1},
            "after_path": {"type": "string", "minLength": 1},
        },
    }
    user_visible_verification = ["Compare the same frame or sheet at the same size and composition."]

    def measure(self, files):
        return revision_compare(files["input_path"], files["after_path"])
