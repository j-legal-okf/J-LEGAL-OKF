"""Private worker and bounded JSON protocol for resource-limited conversion.

Only the standard library and diagnostic class are imported before a request
is checked. The bootstrap installs resource limits before importing this module.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import stat
import sys

from .errors import JLegalError


REQUEST_MAX_BYTES = 4194304
RESULT_MAX_BYTES = 65536
REQUEST_SCHEMA = "jlegal-isolated-request/v1"
RESULT_SCHEMA = "jlegal-isolated-result/v1"
COMPILE_KEYS = {
    "input_path", "adapter", "corpus_id", "mapping", "mapping_path",
    "acquisition", "converted_at", "rights",
}
EXPORT_KEYS = {"corpus", "manifest", "source"}


def _read_bounded(path, limit: int) -> bytes:
    """Check and read the same nonblocking, non-symlink regular descriptor."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError
        raw = bytearray()
        with os.fdopen(descriptor, "rb", buffering=0, closefd=False) as source:
            while len(raw) <= limit:
                chunk = source.read(limit + 1 - len(raw))
                if not chunk:
                    break
                raw.extend(chunk)
    finally:
        os.close(descriptor)
    if len(raw) > limit:
        raise ValueError
    return bytes(raw)


def _json_integer(text: str) -> int:
    if len(text) - int(text.startswith("-")) > 1300:
        raise ValueError
    return int(text)


def _json_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _json_constant(text: str):
    raise ValueError


def _unique_object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _parse_json(raw: bytes, max_depth: int):
    text = raw.decode("utf-8")
    # Preflight before json.loads can recurse; JSON grammar is checked below.
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "{[":
            depth += 1
            if depth > max_depth:
                raise ValueError
        elif char in "}]":
            depth -= 1
    value = json.loads(text, object_pairs_hook=_unique_object,
                       parse_int=_json_integer, parse_float=_json_float,
                       parse_constant=_json_constant)
    # Escaped lone surrogates are valid JSON syntax, but not protocol strings.
    pending = [value]
    while pending:
        item = pending.pop()
        if type(item) is str:
            item.encode("utf-8")
        elif type(item) is dict:
            pending.extend(item.keys())
            pending.extend(item.values())
        elif type(item) is list:
            pending.extend(item)
    return value


def _encode_json(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _write_exclusive(path, raw: bytes) -> None:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as target:
            target.write(raw)
    finally:
        os.close(descriptor)


def _validate_arguments(operation: str, arguments: dict) -> None:
    if type(arguments) is not dict:
        raise ValueError
    if operation == "compile":
        if set(arguments) != COMPILE_KEYS:
            raise ValueError
        if type(arguments["corpus_id"]) is not str:
            raise ValueError
        for name in ("adapter", "converted_at"):
            if arguments[name] is not None and type(arguments[name]) is not str:
                raise ValueError
        paths = ("input_path", "mapping_path")
    elif operation == "export":
        if set(arguments) != EXPORT_KEYS:
            raise ValueError
        paths = ("corpus", "manifest", "source")
    else:
        raise ValueError
    for name in paths:
        value = arguments[name]
        if value is None and name in {"mapping_path", "source"}:
            continue
        if type(value) is not str or "\x00" in value or not os.path.isabs(value):
            raise ValueError
    # Option shape and budgets belong to compile_corpus, not the transport.


def _request(root: Path) -> dict:
    request = _parse_json(_read_bounded(root / "request.json", REQUEST_MAX_BYTES), 34)
    if (type(request) is not dict or set(request) != {"schema", "operation", "arguments"}
            or request["schema"] != REQUEST_SCHEMA
            or type(request["operation"]) is not str):
        raise ValueError
    _validate_arguments(request["operation"], request["arguments"])
    return request


def main() -> int:
    try:
        root = Path(sys.argv[1])
        request = _request(root)
    except (OSError, ValueError, RecursionError, IndexError):
        return 3
    operation = request["operation"]
    arguments = request["arguments"]
    result = {"schema": RESULT_SCHEMA, "operation": operation}
    try:
        if operation == "compile":
            from . import pipeline

            converted = pipeline.compile_corpus(**arguments, out_dir=root / "product")
            if converted["corpus_id"] != arguments["corpus_id"]:
                raise ValueError
            data = {"nodes": converted["nodes"]}
        else:
            from . import legal_okf

            converted = legal_okf.export_okf(**arguments, out_dir=root / "product")
            data = {key: converted[key] for key in ("nodes", "corpus_sha256", "profile", "relations")}
        result.update(status="ok", data=data)
    except MemoryError:
        raise
    except JLegalError:
        result.update(status="error", code="ISOLATED_INPUT_REFUSED")
    except Exception:
        result.update(status="error", code="ISOLATED_WORKER_FAILED")
    try:
        _write_exclusive(root / "result.json", _encode_json(result))
    except MemoryError:
        raise
    except Exception:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
