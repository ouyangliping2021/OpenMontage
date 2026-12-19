"""Static tool discovery and per-operation contracts. Never probe a provider here."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import jsonschema

# Successful ToolResult.data fields. The envelope (artifacts, cost_usd, error,
# from_cache) is separate. Keep provider extensions and original schema constraints.
_FAMILY = {
    "video_generation": "output output_path provider model task_id status video_url",
    "image_generation": "output outputs provider model",
    "tts": "output provider model format",
    "music_generation": "output provider duration_seconds",
    "audio_processing": "output input",
    "realtime_audio": "output",
    "sound_effects": "output output_path provider",
    "voice_conversion": "output provider",
    "music_search": "output license provider",
    "avatar": "output output_path model",
    "enhancement": "output input",
    "graphics": "output output_path",
    "subtitle": "output output_path",
    "video_post": "output input",
    "3d_asset_generation": "output outputs provider model",
    "3d_world_rendering": "output blend_path report blender_path",
}
_FIELDS = {
    "audio_probe": "file duration_seconds stream_count size_bytes audio format_name",
    "audio_energy": "file audio_duration_seconds analysis recommended_offset_seconds needs_loop energy_profile",
    "composition_validator": "valid errors warnings info error_count warning_count",
    "video_analyzer": "source version content_analysis structure_analysis narration_transcript _analysis_meta",
    "scene_detect": "output scenes scene_count method",
    "face_tracker": "output faces_detected frames_sampled",
    "frame_sampler": "frames frame_count output_dir strategy",
    "visual_qa": "operation input frames frame_count validation_passed levels",
    "dashscope_asr": "output segments language duration_seconds",
    "mistral_stt": "segments language duration_seconds",
    "character_animation_reviewer": "character_qa_report",
    "svg_rig_builder": "rig_plan", "pose_library_builder": "pose_library",
    "action_timeline_compiler": "action_timeline",
    "direct_clip_search": "clips output_dir total_clips errors",
    "corpus_builder": "corpus_dir added_ids total_corpus_size errors",
    "clip_search": "operation corpus_dir corpus_size rows per_kind per_source record found",
    "threejs_asset_catalog": "catalogs catalog_id models model_count archive_sha256",
    "hyperframes_compose": "output workspace exit_code report steps runtime_check",
    "video_compose": "operation output final_review final_review_status has_mixed_audio",
    "video_trimmer": "operation input output start_seconds end_seconds speed_factor segments duration_seconds",
    "video_stitch": "operation output valid",
    "audio_mixer": "operation input output",
    "auto_reframe": "output input method crop_resolution target_aspect",
    "silence_cutter": "output input speech_segments silence_segments mode",
    "green_screen_processor": "output_path duration fps frame_count",
    "kling_lip_sync": "faces faces_artifact_path session_id output",
    "heygen_avatar": "output output_path provider model resume_job",
    "subtitle_gen": "output cue_count format",
    "image_selector": "output selected_tool selection_reason rankings explanation",
    "video_selector": "output selected_tool selection_reason rankings explanation",
    "tts_selector": "output selected_tool selection_reason rankings explanation",
}
_TYPES = {
    **dict.fromkeys("operation input file output output_path output_dir library_dir corpus_dir".split(), "string"),
    **dict.fromkeys("rows stream_count track_count frame_count corpus_size cue_count scene_count".split(), "integer"),
    **dict.fromkeys("frames tracks rankings scenes energy_profile".split(), "array"),
    **dict.fromkeys("candidates levels models clips tracks cues files_written".split(), "array"),
    **dict.fromkeys("duration_seconds start_seconds end_seconds speed_factor".split(), ["number", "null"]),
    **dict.fromkeys("structure_analysis content_analysis _analysis_meta publish_log".split(), "object"),
    "valid": "boolean", "needs_loop": "boolean",
}


def data_schema(tool):
    schema = deepcopy(tool.output_schema or {"type": "object"})
    fields = _FIELDS.get(tool.name, "" if schema.get("properties") else _FAMILY.get(tool.capability, ""))
    for key in fields.split():
        schema.setdefault("properties", {}).setdefault(key, {"type": _TYPES[key]} if key in _TYPES else {})
    if "acquisition" in tool.input_schema.get("properties", {}):
        schema["properties"]["candidates"] = {"type": "array"}
    return schema


# Only an explicitly scoped step can use a local subset of a broader capability.
SELECTORS = {"image_selector", "video_selector", "tts_selector"}
_LOCAL = {
    "threejs_asset_catalog": {"list", "inspect"},
    "music_library": {"run"},
    "clip_search": {"stats", "get"},
    "export_bundle": {"run"},
    **{name: {"rank"} for name in SELECTORS},
}
_DISPATCH = {
    "silence_cutter": "mode", "video_understand": "mode",
    "video_analyzer": "analysis_depth", "video_downloader": "format",
}
# Only parameters that are unconditionally required by the operation belong here.
_REQUIRED = {
    "threejs_asset_catalog": {"inspect": "catalog_id output_path", "install": "catalog_id output_path"},
    "video_trimmer": {"cut": "input_path", "speed": "input_path speed_factor", "concat": "segments"},
    "video_compose": {"burn_subtitles": "input_path subtitle_path", "overlay": "input_path overlays",
                      "encode": "input_path", "render": "edit_decisions"},
    "audio_mixer": {"extract": "input_path", "mix": "tracks", "duck": "primary_audio secondary_audio"},
    "direct_clip_search": {"download": "output_dir"},
    "clip_search": {"get": "clip_id", "rank_for_slot": "query_text", "find_similar_set": "seed_clip_id"},
    "seedance_ark": {"query": "task_id", "cancel": "task_id"},
}
_RESULT = {
    "threejs_asset_catalog": {"list": "catalogs", "install": "models", "inspect": "models"},
    "audio_probe": {"run": "file duration_seconds stream_count"},
    "audio_energy": {"run": "energy_profile analysis"},
    "music_library": {"run": "library_dir tracks track_count"},
    "clip_search": {"stats": "rows corpus_size", "get": "found"},
    "export_bundle": {"run": "files_written publish_log export_path"},
    "visual_qa": {"probe": "validation_passed", "audio_levels": "levels", "review": "frames"},
    "audio_mixer": dict.fromkeys(["extract", "mix", "duck", "full_mix", "segmented_music"], "output"),
    "character_spec_generator": {"run": "character_design"},
    "action_timeline_compiler": {"run": "action_timeline"},
    "character_animation_reviewer": {"run": "character_qa_report"},
    "svg_rig_builder": {"run": "rig_plan"},
    "pose_library_builder": {"run": "pose_library"},
    "composition_validator": {"run": "valid errors warnings"},
    "corpus_builder": {"run": "corpus_dir added_ids"},
    "direct_clip_search": {"download": "clips"},
    "video_trimmer": {"cut": "output", "speed": "output speed_factor segments duration_seconds", "concat": "output"},
    "video_compose": dict.fromkeys(["burn_subtitles", "encode", "overlay"], "output"),
    "video_analyzer": dict.fromkeys(["standard", "deep", "transcript_only"], "source structure_analysis"),
    "frame_sampler": {"run": "frames frame_count"},
    "scene_detect": {"run": "scenes scene_count"},
    "subtitle_gen": {"run": "output cue_count"},
    **{name: {"rank": "rankings"} for name in SELECTORS},
}


def local_only(name, operations):
    return bool(operations) and set(operations) <= _LOCAL.get(name, set())


def operation_map(tool):
    """Public operation name -> exact dispatch parameters, including lifecycle actions."""
    field = _DISPATCH.get(tool.name, "operation")
    if "acquisition" in tool.input_schema.get("properties", {}):
        field = "acquisition"
    choices = tool.input_schema.get("properties", {}).get(field, {}).get("enum", [])
    if tool.name == "seedance_ark":
        return {**{op: {"task_action": "generate", field: op} for op in choices},
                **{op: {"task_action": op} for op in ("create", "query", "cancel")}}
    if choices:
        return {op: {field: op} for op in choices}
    # Some adapters use a different operation set for each supported model.
    if "operation" in tool.input_schema.get("properties", {}):
        models = getattr(tool, "routes", None) or getattr(tool, "models", {})
        return {op: {"operation": op} for op in sorted({k for routes in models.values() for k in routes})}
    return {"run": {}}


def operation(tool, inputs, allowed):
    for op, params in operation_map(tool).items():
        if op in allowed and all(inputs.get(k) == v for k, v in params.items()):
            if "operation" in params and "generation_mode" in tool.input_schema["properties"]:
                if inputs.get("generation_mode") and inputs["generation_mode"] != op:
                    raise ValueError(f"Conflicting operation alias for {tool.name}")
            job = inputs.get("resume_job")
            if isinstance(job, dict) and job.get("operation") and "operation" in params and job["operation"] != op:
                raise ValueError(f"Conflicting resume operation for {tool.name}")
            return op
    raise ValueError(f"Undeclared or missing operation for {tool.name}")


def contract(tool, op):
    dispatch = operation_map(tool).get(op)
    if dispatch is None:
        raise ValueError(f"Unknown operation {tool.name}.{op}")
    schema = deepcopy(tool.input_schema)
    for k, v in dispatch.items():
        schema["properties"][k] = {**schema["properties"][k], "const": v}
    extra = _REQUIRED.get(tool.name, {}).get(op, "").split()
    schema["required"] = sorted(set(schema.get("required", [])) | set(extra) | set(dispatch))
    out = data_schema(tool)
    required = _RESULT.get(tool.name, {}).get(op, "").split()
    if dispatch.get("acquisition") == "search":
        required = ["candidates"]
    if dispatch.get("acquisition") == "download" and tool.name != "direct_clip_search":
        required = ["output"]
    if required:
        out["required"] = sorted(set(out.get("required", [])) | set(required))
    verify = tool.user_visible_verification or [f"Inspect the {tool.capability} result against the requested input"]
    local = local_only(tool.name, [op])
    effects = tool.side_effects
    if dispatch.get("acquisition") == "search":
        effects = ["query the authorized provider for candidate metadata"]
        verify = ["Check candidate relevance, provenance and reuse rights before downloading"]
    if op in {"doctor", "lint", "validate", "inspect", "check", "mark", "stats"}:
        verify = [f"Check the {op} findings and identify unresolved issues before further processing"]
    if local:
        verify = ["Verify returned metadata and scope against the request"] if tool.name != "export_bundle" else verify
        effects = ["write local delivery files"] if tool.name == "export_bundle" else []
    if op == "run" and tool.name == "music_library":
        schema["required"] = ["library_dir"]
    if tool.name == "export_bundle":
        schema["required"] = sorted(set(schema["required"]) | {"export_dir"})
    return {"tool": tool.name, "operation": op, "dispatch": dispatch, "inputs": schema,
            "data": out, "verify": verify, "effects": effects,
            "network": not local and (tool.runtime == "api" or tool.resource_profile.network_required),
            "cost": "local" if local else "estimate before execution and reserve against the project limit",
            "revise": "Check job status before resubmitting. Reuse approved parents and change only failed inputs.",
            "idempotency_fields": tool.idempotency_key_fields, "guides": tool.agent_skills}


def validate(schema, value):
    try:
        jsonschema.validate(value, schema)
    except jsonschema.exceptions.ValidationError as exc:
        raise ValueError(f"{exc.json_path}: {exc.message}") from exc


def validate_result(spec, data, artifacts):
    if not isinstance(data, dict) or not (data or artifacts):
        raise ValueError("No tool output to review")
    validate(spec["data"], data)
    for path in artifacts:
        file = Path(path)
        if not file.exists() or (file.is_file() and not file.stat().st_size):
            raise ValueError(f"Missing or empty tool artifact: {file}")
