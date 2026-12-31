"""Static tool discovery and per-operation contracts. Never probe a provider here."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import jsonschema

from schemas.validation import validate as validate_schema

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
    "mistral_stt": "output segments language duration_seconds",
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
    "silence_segments": "integer", "valid": "boolean", "needs_loop": "boolean",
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
    "music_library": {"run", "scan"},
    "video_analyzer": {"assemble"},
    "clip_search": {"stats", "get"},
    "export_bundle": {"run"},
    **{name: {"rank"} for name in SELECTORS},
}
_DISPATCH = {
    "pixijs_compose": "mode",
    "silence_cutter": "mode", "video_understand": "mode",
    "video_analyzer": "analysis_depth", "video_downloader": "format",
}
# Only parameters that are unconditionally required by the operation belong here.
_REQUIRED = {
    "threejs_asset_catalog": {"inspect": "catalog_id output_path", "install": "catalog_id output_path"},
    "video_trimmer": {"cut": "input_path", "speed": "input_path speed_factor", "concat": "segments"},
    "video_compose": {"compose": "edit_decisions", "burn_subtitles": "input_path subtitle_path", "overlay": "input_path overlays",
                      "encode": "input_path", "render": "edit_decisions"},
    "audio_mixer": {"extract": "input_path", "mix": "tracks", "full_mix": "tracks",
                    "segmented_music": "video_path music_path segments"},
    "direct_clip_search": {"download": "output_dir"},
    "clip_search": {"get": "clip_id", "diversify": "candidate_ids", "rank_for_slot": "query_text", "find_similar_set": "seed_clip_id"},
    "seedance_ark": {"query": "task_id", "cancel": "task_id", "text_to_video": "prompt"},
    "threejs_world": {"build": "output_path"},
    "blender_world": dict.fromkeys(("build", "render_still", "render_animation"), "world_spec"),
    "video_analyzer": {"assemble": "scenes"},
    "fal_3d": {"text_to_3d": "prompt"},
    "grok_tts": {"generate": "text"},
    "heygen_tts": {"generate": "text voice_id"},
    "heygen_catalog_tts": {"generate": "text voice_id engine"},
    "kling_lip_sync": {"advanced_lip_sync": "session_id"},
    "heygen_avatar": {"inspect_look": "avatar_id", "resume": "resume_job", "generate": "avatar_id"},
    "hyperframes_compose": {
        **dict.fromkeys(("lint", "validate", "inspect", "check", "render_existing"), "workspace_path"),
        "scaffold_workspace": "workspace_path edit_decisions", "render": "workspace_path edit_decisions",
        "add_block": "workspace_path block_name",
    },
}
# Adapters accepting alternative representations must keep those routes open, including resume.
_INPUT_OPTIONS = {
    ("bfl_image", "generate"): ("prompt", "resume_job"),
    ("bfl_image", "edit"): ("prompt", "resume_job"),
    ("bria_image", "generate"): ("prompt", "structured_prompt"),
    ("bria_image", "edit"): ("prompt", "instruction", "structured_instruction"),
    ("minicut_music_fit", "run"): ("cuts", "duration_seconds", "song"),
    ("character_spec_generator", "run"): ("characters", "brief"),
    ("character_animation_reviewer", "run"): ("rig_plan", "pose_library", "action_timeline", "preview_path"),
    ("audio_mixer", "duck"): ("tracks", "primary_audio secondary_audio"),
    ("gemini_tts", "generate"): ("text", "turns"),
    ("kling_lip_sync", "identify_face"): ("video_url", "video_id"),
    ("kling_lip_sync", "full_lip_sync"): ("video_url", "video_id"),
    ("kling_lip_sync", "advanced_lip_sync"): ("face_id", "face_choose"),
    ("video_compose", "remotion_render"): ("edit_decisions", "composition_data"),
    ("fal_3d", "image_to_3d"): ("image_url", "image_path"),
    ("fal_3d", "reconstruct_objects"): ("image_url", "image_path"),
}
_RESULT = {
    "web_search": {"run": "backend results"},
    "web_fetch": {"run": "url text"},
    "browser_use": {"run": "url text links"},
    "pixijs_compose": {
        "stills": "keyframes inspection", "preview": "video master",
        "master": "video master", "final": "video master",
    },
    "threejs_asset_catalog": {"list": "catalogs", "install": "models", "inspect": "models"},
    "audio_probe": {"run": "file duration_seconds stream_count"},
    "audio_energy": {"run": "energy_profile analysis"},
    "music_library": dict.fromkeys(("run", "scan"), "library_dir tracks track_count"),
    "clip_search": {"stats": "rows corpus_size", "get": "found", "rank_for_slot": "results",
                    "find_similar_set": "results", "diversify": "kept_ids kept_count"},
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
    "video_analyzer": {**dict.fromkeys(("standard", "deep", "assemble"), "source structure_analysis _analysis_meta"),
                       "transcript_only": "source narration_transcript _analysis_meta"},
    "video_downloader": {"video": "video_path", "audio_only": "audio_path",
                         "metadata_only": "metadata", "subtitles_only": "subtitle_path"},
    "video_stitch": {"validate": "compatible clip_count mismatches"},
    "hyperframes_compose": {
        **dict.fromkeys(("lint", "validate", "inspect", "check"), "exit_code"),
        "doctor": "runtime_check", "scaffold_workspace": "workspace cut_count",
        "add_block": "workspace block_name exit_code",
    },
    "seedance_ark": {"create": "task_id status", "query": "task", "cancel": "task_id status"},
    "kling_lip_sync": {"identify_face": "session_id faces"},
    "threejs_world": {"validate": "world_spec report", "build": "workspace entry report"},
    "blender_world": {"doctor": "blender_path version_line", "build": "blend_path"},
    "cap_recorder": {"detect": "installed running", "status": "installed running",
                     "find_recordings": "recordings", "setup_guide": "installed message", "pick_latest": "output_path"},
    "screen_capture_selector": {"recommend": "recommended_provider options", "pick_latest": "output_path",
                                "record": "output_path"},
    "character_rig_renderer": {"run": "preview_path composition_path asset_manifest edit_decisions"},
    "bgm_montage_lite": {"run": "output_path timeline_path audiomap_path"},
    "green_screen_processor": {"run": "output_path frame_count"},
    "screen_recorder": {"run": "output_path duration_seconds"},
    "transcriber": {"run": "segments language"},
    "transcript_fetcher": {"run": "transcript full_text"},
    "azure_stt": {"run": "segments"},
    "dashscope_asr": {"run": "transcripts"},
    "video_understand": dict.fromkeys(("describe", "quality", "qa", "classify"), "frames summary"),
    "silence_cutter": {"mark": "silence_segments silences"},
    "seedream_image": {"run": "outputs"},
    "elevenlabs_soundtrack": {"run": "outputs"},
    "fal_3d": dict.fromkeys(("text_to_3d", "image_to_3d", "reconstruct_objects"), "outputs"),
    "ideogram_image": {"quote": "price_quote"},
    "frame_sampler": {"run": "frames frame_count"},
    **{name: {"run": "measurements"} for name in (
        "shot_analyzer", "motion_analyzer", "composition_analyzer", "palette_analyzer", "revision_compare",
    )},
    "scene_detect": {"run": "scenes scene_count"},
    "subtitle_gen": {"run": "output cue_count"},
    **{name: {"rank": "rankings"} for name in SELECTORS},
}


# Result fields that belong to a single operation, not to every use of an adapter.
_RESULT_TYPES = {
    **_TYPES,
    **dict.fromkeys(("clip_count", "kept_count", "exit_code", "cut_count", "frame_count"), "integer"),
    **dict.fromkeys("compatible found validation_passed running installed would_execute".split(), "boolean"),
    **dict.fromkeys("outputs results kept_ids recordings faces transcript transcripts mismatches silences".split(),
                    "array"),
    **dict.fromkeys("video_path audio_path subtitle_path export_path workspace entry task_id status preview_path "
                    "timeline_path audiomap_path blend_path blender_path composition_path".split(), "string"),
    **dict.fromkeys("task metadata source narration_transcript world_spec".split(), "object"),
}
_ALTERNATIVE_RESULTS = {
    ("heygen_avatar", "list_looks"): ("looks", "avatars", "items", "results"),
    ("heygen_avatar", "inspect_look"): ("avatar_id", "id", "look_id", "supported_api_engines"),
    **{("image_selector", op): ("output", "outputs") for op in ("generate", "edit", "precise_edit")},
}


def _require_result(out, key):
    prop = out.setdefault("properties", {}).setdefault(key, {})
    if key in _RESULT_TYPES:
        prop.setdefault("type", _RESULT_TYPES[key])
    # False, zero and empty search results are legitimate evidence. A null,
    # blank path or empty report can never satisfy a required result.
    prop.update({"not": {"enum": [None, "", {}]}, "pattern": r"\S"})
    if key == "outputs":
        prop.update(minItems=1, items={"type": "string", "pattern": r"\S"})


def _result_schema(tool, op, dispatch):
    out = data_schema(tool)
    required = _RESULT.get(tool.name, {}).get(op)
    alternatives = _ALTERNATIVE_RESULTS.get((tool.name, op), ())
    if dispatch.get("acquisition") == "search":
        required = "candidates"
    elif op == "list_voices":
        required = "voices"
    elif dispatch.get("dry_run") and tool.name == "video_stitch":
        required = "clip_count would_execute"
    elif not required and not alternatives:
        # File-producing adapters return the actual file, never just billing metadata.
        if "output" not in out["properties"]:
            raise ValueError(f"No result contract for {tool.name}.{op}")
        required = "output"
    out["required"] = sorted(set(out.get("required", [])) | set((required or "").split()))
    for key in out["required"]:
        _require_result(out, key)
    if alternatives:
        out["anyOf"] = []
        for key in alternatives:
            branch = {"required": [key]}
            _require_result(branch, key)
            out["anyOf"].append(branch)
            out["properties"].setdefault(key, {})
    if (tool.name, op) == ("clip_search", "get"):
        out["if"] = {"properties": {"found": {"const": True}}}
        out["then"] = {"required": ["record"], "properties": {"record": {"type": "object", "required": ["clip_id"]}}}
    if tool.name == "video_analyzer":
        out["properties"]["_analysis_meta"].update(
            required=["depth", "steps_completed"],
            properties={"depth": {"const": op}, "steps_completed": {"type": "array", "minItems": 1}},
        )
        if op == "transcript_only":
            out["properties"]["narration_transcript"].update(
                required=["segments"], properties={"segments": {"type": "array", "minItems": 1}},
            )
    return out


def local_only(name, operations):
    return bool(operations) and set(operations) <= _LOCAL.get(name, set())


def operation_map(tool):
    """Public operation name -> exact dispatch parameters, including lifecycle actions."""
    field = _DISPATCH.get(tool.name, "operation")
    if "acquisition" in tool.input_schema.get("properties", {}):
        field = "acquisition"
    choices = tool.input_schema.get("properties", {}).get(field, {}).get("enum", [])
    modes = tool.input_schema.get("properties", {}).get("generation_mode", {}).get("enum", [])
    if modes and (not choices or tool.name == "image_selector"):
        if tool.name == "ideogram_image":
            return {**{m: {"generation_mode": m, "dry_run": False} for m in modes}, "quote": {"dry_run": True}}
        if tool.name == "image_selector":
            return {**{m: {"operation": "generate", "generation_mode": m} for m in modes},
                    "rank": {"operation": "rank"}}
        return {m: {"generation_mode": m} for m in modes}
    if tool.name == "video_stitch":
        return {("plan_" if preview else "") + op: {field: op, "dry_run": preview}
                for op in choices for preview in (False, True)}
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
    defaults = {"dry_run": False}
    if tool.name == "music_library":
        defaults["operation"] = "run"
    for op, params in operation_map(tool).items():
        if op in allowed and all(inputs.get(k, defaults.get(k)) == v for k, v in params.items()):
            if ("operation" in params and "generation_mode" in tool.input_schema["properties"]
                    and tool.name not in ("image_selector", "kling_official_image")):
                if inputs.get("generation_mode") and inputs["generation_mode"] != op:
                    raise ValueError(f"Conflicting operation alias for {tool.name}")
            job = inputs.get("resume_job")
            if isinstance(job, dict) and job.get("operation") and job["operation"] != op and op != "resume":
                raise ValueError(f"Conflicting resume operation for {tool.name}")
            return op
    raise ValueError(f"Undeclared or missing operation for {tool.name}")


def _media_requirements(tool, op, schema):
    """Constrain the source kind before upload, preserving native aliases and job resumes."""
    props = schema["properties"]

    def one_of(names):
        fields = sorted((set(names.split()) | {"resume_job"}) & props.keys())
        if not fields:
            return
        schema.setdefault("allOf", []).append({"anyOf": [{"required": [key]} for key in fields]})
        for key in fields:
            props[key].update(minItems=1, minLength=1, minProperties=1)

    if tool.name == "kling_lip_sync" and op in {"advanced_lip_sync", "full_lip_sync"}:
        one_of("audio_id sound_file sound_file_path sound_file_url audio_path face_choose")
    if tool.capability not in {"image_generation", "video_generation"}:
        return
    images = ("image_path image_paths image_url image_urls image_list images image image_uri image_input "
              "reference_image_url reference_image_path reference_image_paths reference_image_urls")
    if op in {"generate", "text_to_image", "text_to_video"}:
        if "prompt" not in schema["required"] and not schema.get("anyOf"):
            one_of("prompt")
    if op in {"edit", "precise_edit", "decompose", "image_to_image"}:
        one_of(images)
    if op in {"image_to_video", "first_last_frame_to_video", "first_last_frame"}:
        one_of(images + " first_frame_image start_image_url first_frame_url first_frame_path")
    if op in {"first_last_frame_to_video", "first_last_frame"}:
        one_of("last_frame_image end_image_url last_frame_url end_image_path last_image_url last_image_path")
    if op == "reference_to_video":
        one_of(images + " reference_video_url reference_video_urls video_url video_path elements refers "
                        "reference_images subject_reference subjects")
    if op in {"video_to_video_edit", "video_to_video_reference", "video_edit", "video_to_video", "edit_video"}:
        one_of("video_url video_path reference_video_url reference_video_path input_video source_video_path")
    if op == "audio_to_video":
        one_of("audio_uri audio_url audio_path")
    if op == "generate" and "generation_mode" in props:
        # Some adapters automatically select edit whenever a source is present.
        for key in images.split() + ["mask_path", "mask_url"]:
            if key in props:
                props[key] = False


def contract(tool, op):
    dispatch = operation_map(tool).get(op)
    if dispatch is None:
        raise ValueError(f"Unknown operation {tool.name}.{op}")
    schema = deepcopy(tool.input_schema)
    for k, v in dispatch.items():
        schema["properties"][k] = {**schema["properties"][k], "const": v}
    extra = _REQUIRED.get(tool.name, {}).get(op, "").split()
    dispatch_keys = {k for k, v in dispatch.items() if v is not False}
    if (tool.name, op) == ("music_library", "run"):
        dispatch_keys.discard("operation")
    if tool.name == "video_stitch":
        extra.append("clips")
    if (tool.name, op) == ("silence_cutter", "mark"):
        schema["properties"]["silences"] = False
    if tool.name == "video_analyzer" and op != "assemble":
        schema["properties"]["frames"] = False
    schema["required"] = sorted(set(schema.get("required", [])) | set(extra) | dispatch_keys)
    alternatives = _INPUT_OPTIONS.get((tool.name, op))
    if alternatives:
        schema["anyOf"] = [{"required": option.split()} for option in alternatives]
    if (tool.name, op) == ("video_compose", "remotion_render"):
        schema["properties"]["composition_data"] = {"type": "object", "minProperties": 1}
    _media_requirements(tool, op, schema)
    if tool.name == "video_analyzer" and op == "assemble":
        schema["properties"]["scenes"]["minItems"] = 1
        schema["properties"] = {key: schema["properties"][key]
                                for key in ("analysis_depth", "source", "scenes", "frames", "transcript")}
        schema["properties"]["project_dir"] = {"type": "string"}
        schema["additionalProperties"] = False
    for key in set(schema["required"]) | {k for group in alternatives or () for k in group.split()}:
        prop = schema["properties"][key]
        if prop.get("type") == "string":
            prop.setdefault("pattern", r"\S")
        elif prop.get("type") == "array":
            prop.setdefault("minItems", 1)
    out = _result_schema(tool, op, dispatch)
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
    if tool.name == "music_library":
        schema["required"] = sorted(set(schema["required"]) | {"library_dir"})
    if (tool.name, op) == ("silence_cutter", "mark"):
        effects = ["write silence timecodes when silence is found"]
        verify = ["Listen across both edges of each marked gap. Keep quiet speech and intentional pauses."]
    if (tool.name, op) in {("seedance_ark", "create"), ("seedance_ark", "query"), ("seedance_ark", "cancel")}:
        effects = [dict(create="submit a billable generation task", query="read remote task status",
                        cancel="request cancellation of the named remote task")[op]]
        verify = [dict(create="Record the submission ID. Query it before any resubmission.",
                       query="Match the task ID and terminal status. A pending task is not a completed video.",
                       cancel="Confirm cancellation with a separate status query before closing the task.")[op]]
    if op == "list_voices":
        effects = ["request a provider voice catalog"]
        verify = ["Check language, rights and the selected voice ID before speech generation."]
    if tool.name == "video_stitch" and op == "validate":
        effects = ["read stream metadata from local clips"]
        verify = ["Check compatibility and list each mismatched format before stitching."]
    if dispatch.get("dry_run"):
        effects = ["request an unbilled price quote"] if op == "quote" else ["probe source clips"]
        verify = ["Confirm the preview covers the requested inputs. Do not treat it as rendered media."]
    if tool.name == "video_analyzer" and op == "assemble":
        verify = ["Match the supplied cut list and transcripts to the source and check frame-to-scene assignments."]
    if tool.name == "export_bundle":
        schema["required"] = sorted(set(schema["required"]) | {"export_dir"})
    return {"tool": tool.name, "operation": op, "dispatch": dispatch, "inputs": schema,
            "data": out, "verify": verify, "effects": effects,
            "network": not local and (tool.runtime == "api" or tool.resource_profile.network_required),
            "cost": "local" if local else "estimate before execution and reserve against the project limit",
            "revise": (f"Repeat only {tool.name}.{op} with corrected inputs. Reuse accepted dependencies."
                       + ("" if local or not effects else " Check existing jobs and artifacts before resubmitting.")),
            "idempotency_fields": tool._identity_fields(), "guides": tool.agent_skills}


def validate(schema, value):
    try:
        validate_schema(value, schema)
    except jsonschema.exceptions.ValidationError as exc:
        raise ValueError(f"{exc.json_path}: {exc.message}") from exc


def validate_result(spec, data, artifacts):
    if not isinstance(data, dict) or not (data or artifacts):
        raise ValueError("No tool output to review")
    validate(spec["data"], data)
    for key, count in (("tracks", "track_count"), ("scenes", "scene_count"), ("frames", "frame_count"),
                       ("silences", "silence_segments"), ("kept_ids", "kept_count"), ("models", "model_count")):
        if isinstance(data.get(key), list) and count in data and len(data[key]) != data[count]:
            raise ValueError(f"Inconsistent {key} and {count}")
    paths = set(artifacts)
    # A declared delivery path must be real even if the adapter forgot to
    # register it, or attached only a sidecar instead of the rendered file.
    fields = set(spec["data"].get("required", []))
    for option in spec["data"].get("anyOf", []):
        fields.update(option.get("required", []))
    for key in fields & {"output", "output_path", "video_path", "audio_path", "subtitle_path", "preview_path"}:
        if key in data:
            paths.add(data[key])
    if "outputs" in fields and isinstance(data.get("outputs"), list):
        paths.update(data["outputs"])
    for path in paths:
        file = Path(path)
        if not file.exists() or (file.is_file() and not file.stat().st_size):
            raise ValueError(f"Missing or empty tool artifact: {file}")
    return sorted(str(path) for path in paths if Path(path).is_file())
