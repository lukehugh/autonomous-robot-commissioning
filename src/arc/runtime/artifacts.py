"""Receive bounded file trees as data. Never unpack archives or follow client paths."""

import base64
import hashlib
from pathlib import Path

MAX_FILES = 128
MAX_BYTES = 16 * 1024 * 1024


def decode_files(files):
    if not isinstance(files, dict) or len(files) > MAX_FILES:
        raise ValueError("File count limit")
    decoded = {}
    budget = MAX_BYTES
    for name, b64 in files.items():
        if (
            not isinstance(name, str)
            or not name
            or len(name.encode()) > 220
            or "\\" in name
            or any(ord(c) < 32 for c in name)
            or len(name.split("/")) > 12
            or any(part in {"", ".", ".."} for part in name.split("/"))
            or not isinstance(b64, str)
        ):
            raise ValueError("Invalid path or data")
        data = base64.b64decode(b64, validate=True)
        budget -= len(data)
        if budget < 0:
            raise ValueError("File size limit")
        decoded[name] = data
    for name in decoded:
        if any(str(parent) in decoded for parent in Path(name).parents):
            raise ValueError("Conflicting paths")
    return decoded


def save_files(path, files):
    path.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(content)


def manifest(path):
    return {
        str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def freeze(root, files, report):
    contents = decode_files(files)
    if "main.py" not in contents:
        raise ValueError("The program directory must contain main.py")
    if not isinstance(report, str) or not 1 <= len(report) <= 80_000:
        raise ValueError("A delivery report is required (up to 80,000 characters)")
    save_files(root / "program", contents)
    (root / "report.md").write_text(report)
    fingerprints = manifest(root)
    return fingerprints


def copy_project(source: Path, target: Path):
    """Snapshot a participant-supplied folder without adding VCS metadata or dotfiles."""
    if source.is_symlink() or not (source / "main.py").is_file():
        raise ValueError(f"Expected a project directory with main.py at {source}")
    files = {}
    size = 0
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if any(p.startswith(".") or p in {"__pycache__", "node_modules"} for p in rel.parts):
            continue
        if path.is_symlink():
            raise ValueError("Remove symbolic links from the participant folder")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("Only regular input files are accepted")
        size += path.stat().st_size
        if size > MAX_BYTES or len(files) >= MAX_FILES:
            raise ValueError(
                "Project exceeds 128 files or 16 MiB. Use a custom image for dependencies."
            )
        files[str(rel)] = path.read_bytes()
    save_files(target, files)
    return manifest(target)
