"""Compatibility imports for projects using the original Revideo driver."""

from lib.animation_render import (
    ENGINE,
    TIMELINE,
    browser,
    render,
    run_stage,
    runtime_id,
    still_input,
    verify_entry,
    verify_receipt,
    _paint,
)

__all__ = [
    "ENGINE",
    "TIMELINE",
    "browser",
    "render",
    "run_stage",
    "runtime_id",
    "still_input",
    "verify_entry",
    "verify_receipt",
    "_paint",
]
