"""Install or sync the portable `offline-store-ai-video-edit` skill into Antigravity, Codex, Claude Code, Cursor, or a custom workspace."""

from __future__ import annotations

import argparse
import hashlib
import shutil
from pathlib import Path

SKILL_NAME = "offline-store-ai-video-edit"
REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_SRC = REPO_ROOT / "skills" / SKILL_NAME


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def resolve_targets(args: argparse.Namespace) -> list[Path]:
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
    if args.dest:
        targets.append(Path(args.dest).expanduser().resolve())
    return targets


def install_to(dst: Path, dry_run: bool = False) -> None:
    if dry_run:
        print(f"[dry-run] Would copy {SKILL_SRC} -> {dst}")
        return
    if dst.exists():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL_SRC, dst)
    for src_file in sorted(SKILL_SRC.rglob("*")):
        if src_file.is_file():
            dst_file = dst / src_file.relative_to(SKILL_SRC)
            assert sha256(src_file) == sha256(dst_file), f"Hash mismatch: {dst_file}"
    print(f"[installed] {dst} (SHA256 verified)")


def main() -> None:
    ap = argparse.ArgumentParser(description=f"Install `{SKILL_NAME}` skill into your AI agent host(s)")
    ap.add_argument("--antigravity", action="store_true", help=f"Install into ~/.gemini/antigravity/skills/{SKILL_NAME}")
    ap.add_argument("--codex", action="store_true", help=f"Install into ~/.codex/skills/{SKILL_NAME}")
    ap.add_argument("--claude", action="store_true", help=f"Install into ~/.claude/skills/{SKILL_NAME}")
    ap.add_argument("--cursor", action="store_true", help=f"Install into ~/.cursor/skills/{SKILL_NAME}")
    ap.add_argument("--workspace", type=Path, help=f"Install into <workspace>/.agents/skills/{SKILL_NAME}")
    ap.add_argument("--dest", type=Path, help="Install into an explicit custom directory")
    ap.add_argument("--dry-run", action="store_true", help="Preview installation targets without writing files")
    args = ap.parse_args()

    targets = resolve_targets(args)
    if not targets:
        ap.error("Specify at least one target: --antigravity, --codex, --claude, --cursor, --workspace DIR, or --dest DIR.")

    for t in targets:
        install_to(t, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
