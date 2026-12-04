"""Minimal JSON Schema checker (stdlib only) for the subset our schemas use.

Supports: type, const, enum, required, properties, additionalProperties: false, pattern, minLength,
maxLength, minimum, maximum, exclusiveMinimum, minItems, maxItems, items, $ref to #/$defs/... .
Usage: from schema_lite import check; errs = check(value, schema)  # [{code: "schema", path, msg}]
"""
import re

TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


def _same(a, b):
    """Equality that doesn't treat True as 1."""
    return type(a) is type(b) and a == b if isinstance(a, bool) or isinstance(b, bool) else a == b


def _check(value, schema, root, path, errs):
    if "$ref" in schema:
        node = root
        for key in schema["$ref"].lstrip("#/").split("/"):
            node = node[key]
        schema = {**node, **{k: v for k, v in schema.items() if k != "$ref"}}

    def err(msg):
        errs.append({"code": "schema", "path": path, "msg": msg})

    if "const" in schema and not _same(value, schema["const"]):
        return err(f"must be {schema['const']!r}")
    if "enum" in schema and not any(_same(value, e) for e in schema["enum"]):
        return err(f"must be one of {schema['enum']}, got {value!r}")
    t = schema.get("type")
    if t and not TYPES[t](value):
        return err(f"must be {t}, got {type(value).__name__}")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            err(f"{value!r} does not match {schema['pattern']}")
        if len(value) < schema.get("minLength", 0):
            err(f"shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            err(f"longer than {schema['maxLength']}")
    if TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            err(f"must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            err(f"must be <= {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            err(f"must be > {schema['exclusiveMinimum']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            err(f"needs at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            err(f"allows at most {schema['maxItems']} items")
        if "items" in schema:
            for i, item in enumerate(value):
                _check(item, schema["items"], root, f"{path}[{i}]", errs)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                err(f"missing required field '{key}'")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    err(f"unknown field '{key}' (allowed: {', '.join(props)})")
        for key, sub in props.items():
            if key in value:
                _check(value[key], sub, root, f"{path}.{key}", errs)


def check(value, schema):
    errs = []
    _check(value, schema, schema, "$", errs)
    return errs
