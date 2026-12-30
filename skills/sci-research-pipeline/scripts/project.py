"""Shared file handling. All project paths are relative to the project root."""

import csv
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(value):
    require(
        isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", value),
        f"invalid stable id: {value!r}",
    )
    return value


def field(record, key):
    value = record.get(key)
    require(isinstance(value, str) and value.strip(), f"missing text: {key}")
    return value.strip()


def inside(root, name):
    require(
        isinstance(name, str) and name and not Path(name).is_absolute(),
        f"relative path required: {name}",
    )
    path = (root / name).resolve()
    require(root in path.parents, f"path outside project: {name}")
    return path


def read(path):
    return path.read_text(encoding="utf-8-sig")


def load(path):
    obj = json.loads(read(path))
    require(isinstance(obj, dict), f"{path}: expected a JSON object")
    return obj


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def now():
    return datetime.now(timezone.utc).isoformat()


def hash_file(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for buf in iter(lambda: src.read(1024 * 1024), b""):
            h.update(buf)
    return h.hexdigest()


def write(path, content, archive=False):
    """Atomic replacement. Archive superseded generated documents, never delete raw inputs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, (dict, list)):
        content = (
            json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        )
    if isinstance(content, str):
        content = content.encode("utf-8")
    if archive and path.exists():
        original = path.read_bytes()
        if original == content:
            return
        dest = path.parent / ".history" / (hash_file(path)[:16] + "-" + path.name)
        if not dest.exists():
            write(dest, original)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def emit(root, name, content):
    write(inside(root, name), content, archive=True)


def fingerprint(root, names):
    return {name: hash_file(inside(root, name)) for name in sorted(set(names))}


def changed(root, checks):
    stale = []
    for name, old in checks.items():
        path = inside(root, name)
        if not path.is_file() or hash_file(path) != old:
            stale.append(name)
    return stale
