"""Timecoded comments are creative inputs and never confer approval."""

from uuid import uuid4

from pydantic import Field

from lib.artwork import _local
from lib.direct import FILM, Film, _path
from lib.execution_limits import _entries, _event, _journal
from lib.file_digest import fingerprint
from lib.production_plan import Contract, Name, Text
from lib.visual_workflow import _read


class Note(Contract):
    scene: Name
    revision: Text
    at: float = Field(ge=0)
    text: Text = Field(max_length=1600)


def notes(project):
    if not (project / "execution.sqlite3").is_file():
        return []
    with _journal(project, readonly=True) as db:
        return _entries(db, "director_note")


def annotate(project, note):
    film = Film.model_validate(_read(_local(project, FILM)))
    scene = next((s for s in film.scenes if s.id == note.scene), None)
    if film.workflow != "director" or not scene or note.at >= scene.duration:
        raise ValueError("Use a local time in a director scene")
    if fingerprint(_path(project, scene.id, "design.json")) != note.revision:
        raise ValueError("Stale design")
    row = note.model_dump()
    with _journal(project) as db:
        _event(db, uuid4().hex, "director_note", row)
    return row
