"""One replaceable project-local entry per stage, quality and scene."""

import json
import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from lib import direct as d
from lib.animation_media import media_files
from lib.artwork import _local
from lib.file_digest import fingerprint
from lib.material_inventory import check_media_inputs
from lib.production_plan import digest
from lib.visual_workflow import _read, _write


class Entry:
    def __init__(self, project, plan, stage, quality, key, signature):
        self.project, self.plan = project, plan
        self.root = project.resolve() / ".director-cache" / quality / stage / key
        if self.root.resolve() != self.root:
            raise ValueError("Use a project cache without symlinks")
        self.signature = digest([stage, quality, key, signature])

    def restore(self, folder=None):
        try:
            row = _read(self.root / "index.json")
            if row["signature"] != self.signature:
                return None
            d._stamp(self.project, "director_cache", row)
            for asset, sha in row["media"].items():
                path = _local(self.project, asset)
                check_media_inputs(self.project, self.plan.animation_tool, {"asset": str(path)})
                if fingerprint(path) != sha:
                    return None
            for name, sha in row["files"].items():
                src = self.root / name
                if src.resolve() != src or fingerprint(src) != sha:
                    return None
            if folder is None:
                return row["media"]
            folder.mkdir(parents=True, exist_ok=True)
            # Backlot uses the publication time to distinguish current evidence.
            with TemporaryDirectory(dir=folder) as tmp:
                for name, sha in row["files"].items():
                    shutil.copyfile(self.root / name, Path(tmp) / name)
                    if fingerprint(Path(tmp) / name) != sha:
                        raise ValueError("Cache changed during copy")
                for name in row["files"]:
                    (Path(tmp) / name).replace(folder / name)
            return row["media"]
        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
            return None

    def publish(self, folder, media):
        self.root.mkdir(parents=True, exist_ok=True)
        files = {}
        with TemporaryDirectory(dir=self.root) as tmp:
            for src in folder.iterdir():
                files[src.name] = fingerprint(src)
                copy = Path(tmp) / src.name
                shutil.copy2(src, copy)
                copy.replace(self.root / src.name)
        row = dict(signature=self.signature, media=media, files=files)
        d._stamp(self.project, "director_cache", row, write=True)
        _write(self.root / "index.json", row)


def compiled_scene(project, plan, entry, signature, build):
    """Never cache executable objects or resolved models/textures. Recheck permissions on reuse."""
    cache = Entry(project, plan, "compiled", "full", entry.id, signature)
    with TemporaryDirectory(dir=project) as tmp:
        folder = Path(tmp)
        path = folder / "scene.json"
        media = cache.restore()
        if media is not None:
            scene = _read(cache.root / "scene.json")
            if media_files(project, plan, scene) == media:
                return scene
        scene = build()
        # Compact JSON avoids indenting thousands of projected vertices in large shots.
        _write(path, json.dumps(scene, allow_nan=False, separators=(",", ":")), script=True)
        cache.publish(folder, scene["media"])
        return scene
