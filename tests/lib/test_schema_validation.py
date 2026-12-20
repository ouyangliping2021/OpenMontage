"""Schema checks are reusable. Validation of each new instance is mandatory."""
import jsonschema
import pytest

from schemas.validation import _checked_type, validate


def test_schema_cache_tracks_definition_and_does_not_cache_instance_results():
    schema = {"properties": {"start": {"type": "integer", "minimum": 1}}}
    validate({"start": 1}, schema)
    before = _checked_type.cache_info().hits
    with pytest.raises(jsonschema.ValidationError) as error:
        validate({"start": 0}, schema)
    assert error.value.json_path == "$.start"
    assert _checked_type.cache_info().hits == before + 1

    schema["properties"]["start"]["minimum"] = 2
    with pytest.raises(jsonschema.ValidationError):
        validate({"start": 1}, schema)
    schema["properties"]["start"]["type"] = "unknown"
    with pytest.raises(jsonschema.SchemaError):
        validate({"start": 1}, schema)


def test_draft_and_error_match_jsonschema():
    schema = {"$schema": "http://json-schema.org/draft-04/schema#",
              "properties": {"cut": {"anyOf": [{"type": "string"},
                                               {"minimum": 1, "exclusiveMinimum": True}]}}}
    with pytest.raises(jsonschema.ValidationError) as expected:
        jsonschema.validate({"cut": 1}, schema)
    with pytest.raises(jsonschema.ValidationError) as actual:
        validate({"cut": 1}, schema)
    assert str(actual.value) == str(expected.value)
