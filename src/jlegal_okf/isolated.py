"""Compile and export trusted inputs in resource-limited child processes.

This is not a sandbox. Output parents and private roots must not be moved or
replaced during processing. Only competition for the final name is handled.
No network isolation, RSS bound, aggregate descendant limit or power-loss
durability is provided. Ordinary compile/export APIs are unchanged.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

from . import resources
from ._isolated_worker import (
    REQUEST_MAX_BYTES, RESULT_MAX_BYTES, REQUEST_SCHEMA, RESULT_SCHEMA,
    _encode_json, _parse_json, _read_bounded, _validate_arguments, _write_exclusive,
)
from .errors import JLegalError
from .input_limits import validate_options
from .publication import publish_directory_noreplace


def _refuse(code: str) -> None:
    raise JLegalError(code) from None


def _input_path(value, *, optional: bool = False):
    if optional and value is None:
        return None
    try:
        value = os.fspath(value)
        if type(value) is not str or "\x00" in value:
            _refuse("ISOLATED_INPUT_REFUSED")
        if not os.path.isabs(value):
            value = os.path.join(os.getcwd(), value)
    except Exception:
        _refuse("ISOLATED_INPUT_REFUSED")
    return value


def _arguments(operation: str, arguments: dict) -> dict:
    paths = ("input_path", "mapping_path") if operation == "compile" else ("corpus", "manifest", "source")
    for name in paths:
        arguments[name] = _input_path(arguments[name], optional=name in {"mapping_path", "source"})
    try:
        _validate_arguments(operation, arguments)
    except ValueError:
        _refuse("ISOLATED_INPUT_REFUSED")
    # Refuse definitely oversized requests before JSON allocation. Options
    # have their own, smaller byte budget in validate_options.
    strings = paths + (("adapter", "corpus_id", "converted_at") if operation == "compile" else ())
    if sum(len(arguments[name]) for name in strings if arguments[name] is not None) > REQUEST_MAX_BYTES:
        _refuse("ISOLATED_PROTOCOL_INVALID")
    if operation == "compile":
        for name in ("mapping", "acquisition", "rights"):
            if arguments[name] is not None:
                try:
                    validate_options(arguments[name])
                except JLegalError as exc:
                    raise JLegalError(str(exc)) from None
    return arguments


def _destination(out_dir) -> Path:
    try:
        raw = os.fspath(out_dir)
        if not isinstance(raw, str):
            _refuse("PUBLICATION_PATH_INVALID")
        raw = raw.rstrip("/")
        if not raw or "\x00" in raw or raw.rsplit("/", 1)[-1] in {"", ".", ".."}:
            _refuse("PUBLICATION_PATH_INVALID")
    except Exception:
        _refuse("PUBLICATION_PATH_INVALID")
    try:
        path = Path(raw)
        path.parent.mkdir(parents=True, exist_ok=True)
        parent = path.parent.resolve(strict=True)
        if not parent.is_dir():
            _refuse("PUBLICATION_PATH_INVALID")
    except (OSError, RuntimeError, ValueError):
        _refuse("PUBLICATION_PATH_INVALID")
    destination = parent / path.name
    if os.path.lexists(destination):
        _refuse("PUBLICATION_DESTINATION_EXISTS")
    return destination


def _result(root: Path, operation: str) -> dict:
    try:
        result = _parse_json(_read_bounded(root / "result.json", RESULT_MAX_BYTES), 4)
        if (type(result) is not dict or result.get("schema") != RESULT_SCHEMA
                or result.get("operation") != operation):
            raise ValueError
        if result.get("status") == "error":
            if (set(result) != {"schema", "operation", "status", "code"}
                    or result["code"] not in (
                        "ISOLATED_INPUT_REFUSED", "ISOLATED_MEMORY_LIMIT", "ISOLATED_WORKER_FAILED")):
                raise ValueError
        elif result.get("status") == "ok":
            if set(result) != {"schema", "operation", "status", "data"}:
                raise ValueError
            data = result["data"]
            keys = {"nodes"} if operation == "compile" else {"nodes", "corpus_sha256", "profile", "relations"}
            if type(data) is not dict or set(data) != keys:
                raise ValueError
            if type(data["nodes"]) is not int or not 0 <= data["nodes"] <= 2**63 - 1:
                raise ValueError
            if operation == "export":
                from .legal_okf import PROFILE
                from .relations_index import RULESET, RULESET_PROVISIONAL

                if (type(data["corpus_sha256"]) is not str
                        or re.fullmatch(r"[0-9a-f]{64}", data["corpus_sha256"]) is None
                        or data["profile"] != PROFILE):
                    raise ValueError
                relations = data["relations"]
                counts = ("definitions", "resolved", "external", "unresolved")
                if (type(relations) is not dict or set(relations) != {"ruleset", "ruleset_provisional", *counts}
                        or relations["ruleset"] != RULESET
                        or type(relations["ruleset_provisional"]) is not bool
                        or relations["ruleset_provisional"] != RULESET_PROVISIONAL):
                    raise ValueError
                if any(type(relations[key]) is not int or not 0 <= relations[key] <= 2**63 - 1
                       for key in counts):
                    raise ValueError
        else:
            raise ValueError
    except (OSError, ValueError, RecursionError):
        _refuse("ISOLATED_PROTOCOL_INVALID")
    if result["status"] == "error":
        _refuse(result["code"])
    return result["data"]


def _cleanup(root) -> tuple[bool, BaseException | None]:
    """Record errors, retry once after an interruption, and check for residue."""
    failed = False
    interruption = None
    for attempt in range(2):
        interrupted = False
        try:
            shutil.rmtree(root)
        except BaseException as exc:
            failed = True
            if not isinstance(exc, Exception):
                interrupted = True
                if interruption is None:
                    interruption = exc
        try:
            if os.path.lexists(root):
                failed = True
        except BaseException as exc:
            failed = True
            if not isinstance(exc, Exception):
                interrupted = True
                if interruption is None:
                    interruption = exc
        if not interrupted or attempt == 1:
            break
    return failed, interruption


def _run(operation: str, arguments: dict, out_dir, limits) -> dict:
    root = None
    failure = interruption = None
    answer = None
    try:
        if limits is None:
            limits = resources.ResourceLimits()
        if type(limits) is not resources.ResourceLimits:
            _refuse("ISOLATED_LIMITS_INVALID")
        resources._check_supported()
        arguments = _arguments(operation, arguments)
        destination = _destination(out_dir)
        try:
            root = tempfile.mkdtemp(prefix=destination.name + ".isolated.", dir=destination.parent)
        except Exception:
            _refuse("ISOLATED_STAGING_FAILED")
        try:
            raw = _encode_json({"schema": REQUEST_SCHEMA, "operation": operation, "arguments": arguments})
        except Exception:
            _refuse("ISOLATED_INPUT_REFUSED")
        if len(raw) > REQUEST_MAX_BYTES:
            _refuse("ISOLATED_PROTOCOL_INVALID")
        try:
            _write_exclusive(Path(root) / "request.json", raw)
        except Exception:
            _refuse("ISOLATED_STAGING_FAILED")
        resources.run_limited_python("jlegal_okf._isolated_worker", root, limits)
        data = _result(Path(root), operation)
        product = Path(root) / "product"
        try:
            if not stat.S_ISDIR(os.lstat(product).st_mode):
                _refuse("ISOLATED_PRODUCT_INVALID")
        except OSError:
            _refuse("ISOLATED_PRODUCT_INVALID")
        publish_directory_noreplace(product, destination)
        if operation == "compile":
            answer = {"out_dir": str(destination), "nodes": data["nodes"], "corpus_id": arguments["corpus_id"]}
            answer.update({key: str(destination / name) for key, name in (
                ("corpus", "corpus.jsonl"), ("crosswalk", "crosswalk.jsonl"),
                ("projection", "projection.jsonl"), ("manifest", "manifest.json"),
            )})
        else:
            answer = {"bundle": str(destination), **data}
    except BaseException as exc:
        if not isinstance(exc, Exception):
            interruption = exc
        elif isinstance(exc, JLegalError):
            failure = exc
        else:
            failure = JLegalError("ISOLATED_CHILD_FAILED")
    cleanup_failed, late = _cleanup(root) if root is not None else (False, None)
    if interruption is not None:
        raise interruption from None
    if late is not None:
        raise late from None
    if failure is not None:
        raise failure from None
    if cleanup_failed:
        _refuse("ISOLATED_CLEANUP_FAILED")
    return answer


def compile_isolated(input_path, *, adapter, out_dir, corpus_id, mapping=None,
                     mapping_path=None, acquisition=None, converted_at=None, rights=None, limits=None) -> dict:
    """Compile in a limited child, then publish to an unoccupied final name."""
    return _run("compile", {
        "input_path": input_path, "adapter": adapter, "corpus_id": corpus_id,
        "mapping": mapping, "mapping_path": mapping_path, "acquisition": acquisition,
        "converted_at": converted_at, "rights": rights,
    }, out_dir, limits)


def export_isolated(corpus, manifest, out_dir, *, source=None, limits=None) -> dict:
    """Export in a limited child, then publish to an unoccupied final name."""
    return _run("export", {"corpus": corpus, "manifest": manifest, "source": source}, out_dir, limits)
