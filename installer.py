"""Preview, install or restore the four SCI skills as a batch (Python 3.9+)."""
import argparse
import hashlib
import json
import re
import shutil
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

NAMES = ("sci-research-pipeline", "my-sci-paper", "sci-method-figures", "codex-architect-loop")
SOURCE = Path(__file__).resolve().parent / "skills"
BACKUPS = ".sci-skill-backups"


def destinations(target, project):
    if target == "project":
        if not project or not project.strip() or not Path(project).is_dir():
            raise ValueError("--project-dir must name an existing project directory")
        return [Path(project).resolve() / ".agents" / "skills"]
    if project is not None:
        raise ValueError("--project-dir requires --target project")
    roots = {"antigravity": Path.home() / ".gemini" / "config" / "skills",
             "codex": Path.home() / ".codex" / "skills"}
    return list(roots.values()) if target == "both" else [roots[target]]


def check_path(path):
    """Reject symlinks and Windows reparse points, including dangling links."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Linked path requires manual review: {path}")


def inventory(root, package=False):
    check_path(root)
    if not root.exists():
        if package:
            raise ValueError(f"Missing skill: {root}")
        return None
    if not root.is_dir():
        raise ValueError(f"Expected directory: {root}")
    result = {}
    for entry in sorted(root.rglob("*")):
        check_path(entry)
        rel = entry.relative_to(root)
        if package and ("__pycache__" in rel.parts or entry.suffix in {".pyc", ".pyo"}):
            continue
        if entry.is_file():
            result[rel.as_posix()] = hashlib.sha256(entry.read_bytes()).hexdigest()
        elif not entry.is_dir():
            raise ValueError(f"Unexpected filesystem object: {entry}")
    if package:
        body = (root / "SKILL.md").read_text(encoding="utf-8-sig")
        sections = re.split(r"^---\s*$", body, flags=re.M)
        if len(sections) < 3 or sections[0].strip() or not sections[2].strip() or not (
            re.search(r"^name:\s*" + re.escape(root.name) + r"\s*$", sections[1], re.M)
            and re.search(r"^description:\s*\S", sections[1], re.M)
        ):
            raise ValueError(f"Invalid SKILL.md: {root}")
    return result


def plan(dest, restore):
    for path in [*reversed(dest.parents), dest, dest.parent / BACKUPS]:
        check_path(path)
    if dest.exists() and not dest.is_dir():
        raise ValueError(f"Not a directory: {dest}")
    if dest == SOURCE or SOURCE in dest.parents or dest in SOURCE.parents:
        raise ValueError(f"Source and destination overlap: {dest}")
    source = SOURCE
    manifest = {}
    if restore is not None:
        if not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{12}", restore):
            raise ValueError("Invalid backup ID")
        old = dest.parent / BACKUPS / restore
        source = old / "old"
        for path in [old, source, old / "manifest.json"]:
            check_path(path)
        doc = json.loads((old / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("state") != "complete" or doc.get("target") != str(dest):
            raise ValueError(f"Invalid backup for {dest}")
        manifest = doc["previous"]
        if not isinstance(manifest, dict) or set(manifest) - set(NAMES):
            raise ValueError(f"Unexpected entries in {old}")
    else:
        check_path(source)
    changes = []
    for name in NAMES:
        if restore and name not in manifest:
            continue
        src, dst = source / name, dest / name
        before = inventory(dst)
        after = inventory(src, package=not restore)
        if restore and after != manifest[name]:
            raise ValueError(f"Backup incomplete or modified: {src}")
        if before == after:
            continue
        changes.append((src, dst, before, after))
        print(f"{'RESTORE' if restore else 'INSTALL'} {dst}")
        left, right = before or {}, after or {}
        for file in sorted(set(left) | set(right)):
            if left.get(file) != right.get(file):
                sign = '+' if file not in left else '-' if file not in right else '~'
                print(f"  {sign} {file}")
    return changes


def save_state(dest, backup, changes, state):
    payload = {"target": str(dest), "state": state,
               "previous": {dst.name: before for _, dst, before, _ in changes}}
    temporary = backup / "manifest.tmp"
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(backup / "manifest.json")


def install(targets, dry_run=False, restore=None):
    plans = [(dest, plan(dest, restore)) for dest in targets]
    if not any(changes for _, changes in plans):
        print("No changes.")
        return
    if dry_run:
        print("Dry run only. No files written.")
        return
    token = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12]
    entries, applied = [], []
    try:
        # Stage every destination before switching any live directory.
        for dest, changes in plans:
            backup = dest.parent / BACKUPS / token
            backup.mkdir(parents=True, mode=0o700)
            print(f"Backup: {backup}")
            entries.append((dest, backup, changes))
            (backup / "old").mkdir()
            (backup / "stage").mkdir()
            save_state(dest, backup, changes, "staging")
            for src, dst, _, expected in changes:
                if expected is not None:
                    staged = backup / "stage" / dst.name
                    omit = None if restore else shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
                    shutil.copytree(src, staged, ignore=omit)
                    if inventory(staged) != expected:
                        raise ValueError(f"Staged files differ: {staged}")
        for dest, backup, changes in entries:
            dest.mkdir(exist_ok=True)
            for _, dst, before, expected in changes:
                staged = backup / "stage" / dst.name
                previous = backup / "old" / dst.name
                if inventory(dst) != before:
                    raise ValueError(f"Changed during installation: {dst}")
                if before is not None:
                    dst.rename(previous)
                applied.append((dst, previous, staged))
                if expected is not None:
                    staged.rename(dst)
                if inventory(dst) != expected:
                    raise ValueError(f"Verification failed: {dst}")
        for dest, backup, changes in entries:
            save_state(dest, backup, changes, "complete")
    except BaseException:
        # Never delete the only copy of a live directory during recovery.
        for dst, previous, staged in reversed(applied):
            try:
                if dst.exists():
                    dst.rename(staged)
                if previous.exists():
                    previous.rename(dst)
            except OSError as exc:
                print(f"Manual recovery needed at {previous}: {exc}", file=sys.stderr)
        for dest, backup, changes in entries:
            try:
                save_state(dest, backup, changes, "interrupted")
            except OSError:
                pass
        raise
    print(f"Done. Backup ID: {token}")
    print("Start a new session to pick up the changes.")
    return token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=["both", "codex", "antigravity", "project"], default="both")
    parser.add_argument("--project-dir")
    parser.add_argument("--dry-run", action="store_true", help="show added, changed and removed files only")
    parser.add_argument("--restore", metavar="ID", help="restore the changed skills from one backup ID")
    args = parser.parse_args()
    try:
        install(destinations(args.target, args.project_dir), args.dry_run, args.restore)
    except (OSError, ValueError, KeyError, TypeError, shutil.Error) as exc:
        print(f"Installation stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
