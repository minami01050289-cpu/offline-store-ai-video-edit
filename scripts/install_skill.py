"""Install or sync the portable `offline-store-ai-video-edit` skill into Antigravity, Codex, Claude Code, Cursor, or a custom workspace."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import stat
import tempfile
from pathlib import Path

SKILL_NAME = "offline-store-ai-video-edit"
REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_SRC = REPO_ROOT / "skills" / SKILL_NAME


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def resolve_targets(args: argparse.Namespace) -> list[tuple[Path, bool]]:
    home = Path.home()
    targets: list[Path] = []
    if args.antigravity:
        targets.append(home / ".gemini" / "antigravity" / "skills" / SKILL_NAME)
    if args.codex:
        targets.append(home / ".codex" / "skills" / SKILL_NAME)
    if args.claude:
        targets.append(home / ".claude" / "skills" / SKILL_NAME)
    if args.cursor:
        targets.append(home / ".cursor" / "skills" / SKILL_NAME)
    if args.workspace:
        targets.append(Path(args.workspace).expanduser().resolve() / ".agents" / "skills" / SKILL_NAME)
    # Resolve the parent, not the final path, so symlinks cannot hide an
    # existing destination. A custom target never gets update permission.
    result = {p.parent.resolve() / p.name: True for p in targets}
    if args.dest is not None:
        custom = args.dest.expanduser()
        result[custom.parent.resolve() / custom.name] = False
    return list(result.items())


def is_this_skill(directory: Path) -> bool:
    marker = directory / "SKILL.md"
    if not marker.is_file() or marker.is_symlink():
        return False
    lines = marker.read_text(encoding="utf-8-sig").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return False
    frontmatter = lines[1:lines.index("---", 1)]
    return f"name: {SKILL_NAME}" in frontmatter


def check_target(dst: Path, allow_update: bool) -> bool:
    """Return whether a verified existing installation can be updated."""
    try:
        info = dst.lstat()
    except FileNotFoundError:
        info = None
    if info is not None:
        # Windows junctions are reparse points and need not be symlinks.
        attrs = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Refusing linked destination: {dst}")
        if not allow_update:
            raise FileExistsError(f"Custom destination already exists; choose a new path: {dst}")
        if not stat.S_ISDIR(info.st_mode) or dst.name != SKILL_NAME or not is_this_skill(dst):
            raise ValueError(f"Destination is not a recognized {SKILL_NAME} installation: {dst}")
    source = SKILL_SRC.resolve()
    if dst == source or dst in source.parents or source in dst.parents:
        raise ValueError(f"Destination overlaps the source skill: {dst}")
    return info is not None


def install_to(dst: Path, dry_run: bool = False, *, allow_update: bool = False) -> None:
    updating = check_target(dst, allow_update)
    if dry_run:
        action = "update and keep a backup of" if updating else "install to"
        print(f"[dry-run] Would {action} {dst}")
        return
    if not is_this_skill(SKILL_SRC):
        raise ValueError(f"Missing or invalid source skill: {SKILL_SRC}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix=f".{SKILL_NAME}-stage-", dir=dst.parent) as tmp:
        staged = Path(tmp) / "new"
        shutil.copytree(SKILL_SRC, staged)
        for src_file in sorted(SKILL_SRC.rglob("*")):
            if src_file.is_file():
                dst_file = staged / src_file.relative_to(SKILL_SRC)
                if sha256(src_file) != sha256(dst_file):
                    raise ValueError(f"Hash mismatch: {dst_file}")

        # Verify again after staging; a new path may have appeared meanwhile.
        if check_target(dst, allow_update) != updating:
            raise ValueError(f"Destination changed during installation: {dst}")
        if updating:
            backup_dir = Path(tempfile.mkdtemp(prefix=f".{SKILL_NAME}-backup-", dir=dst.parent))
            backup = backup_dir / "previous"
            dst.rename(backup)
        try:
            staged.rename(dst)
        except BaseException:
            if backup is not None:
                try:
                    if dst.exists() or dst.is_symlink():
                        raise FileExistsError(dst)
                    backup.rename(dst)
                except OSError as exc:
                    raise RuntimeError(f"Could not restore automatically; previous version is at {backup}") from exc
                backup.parent.rmdir()
            raise
    print(f"[installed] {dst} (SHA256 verified)")
    if backup is not None:
        print(f"[backup] Previous installation kept at {backup}")


def main() -> None:
    ap = argparse.ArgumentParser(description=f"Install `{SKILL_NAME}` skill into your AI agent host(s)")
    ap.add_argument("--antigravity", action="store_true", help=f"Install into ~/.gemini/antigravity/skills/{SKILL_NAME}")
    ap.add_argument("--codex", action="store_true", help=f"Install into ~/.codex/skills/{SKILL_NAME}")
    ap.add_argument("--claude", action="store_true", help=f"Install into ~/.claude/skills/{SKILL_NAME}")
    ap.add_argument("--cursor", action="store_true", help=f"Install into ~/.cursor/skills/{SKILL_NAME}")
    ap.add_argument("--workspace", type=Path, help=f"Install into <workspace>/.agents/skills/{SKILL_NAME}")
    ap.add_argument("--dest", type=Path, help="Install into a new directory (must not already exist)")
    ap.add_argument("--dry-run", action="store_true", help="Preview installation targets without writing files")
    args = ap.parse_args()

    targets = resolve_targets(args)
    if not targets:
        ap.error("Specify at least one target: --antigravity, --codex, --claude, --cursor, --workspace DIR, or --dest DIR.")

    try:
        # Reject an invalid target before writing to any of the destinations.
        for target, allow_update in targets:
            check_target(target, allow_update)
        for target, allow_update in targets:
            install_to(target, dry_run=args.dry_run, allow_update=allow_update)
    except (OSError, ValueError, RuntimeError) as exc:
        ap.exit(1, f"Installation refused or failed: {exc}\n")


if __name__ == "__main__":
    main()
