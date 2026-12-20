"""Reuse schema checks without retaining project data or mutable validators."""
from functools import lru_cache
import json

from jsonschema.exceptions import best_match
from jsonschema.validators import validator_for


@lru_cache(maxsize=128)
def _checked_type(source: str):
    schema = json.loads(source)
    validator = validator_for(schema)
    validator.check_schema(schema)
    return validator


def validate(instance, schema):
    """Match jsonschema.validate's error selection for JSON contracts.

    Operation contracts can change between calls. Key by the complete JSON
    definition, not a tool name or object identity. Only cache the class:
    errors expose the caller's schema and must never alias a cached validator.
    """
    validator = _checked_type(json.dumps(schema, allow_nan=False))(schema)
    error = best_match(validator.iter_errors(instance))
    if error is not None:
        raise error
