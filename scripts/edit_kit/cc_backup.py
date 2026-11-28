"""Backup a ChatCut Desktop project package & verify timeline SHA256 hashes."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

from mcp_client import project_dir, read_json, sha256_file, write_json


def snapshot_timelines(pdir: Path) -> dict[str, dict[str, object]]:
    out: dict[str, dict[str, object]] = {}
    tl_dir = pdir / "timelines"
    if not tl_dir.exists():
        return out
    for tf in sorted(tl_dir.glob("*.json")):
        data = read_json(tf)
        out[tf.stem] = {
            "name": data.get("name"),
            "durationFrames": data.get("durationFrames"),
            "videoCount": len(data.get("videoItems", [])),
            "audioCount": len(data.get("audioItems", [])),
            "captionsEnabled": bool((data.get("captionSettings") or {}).get("enabled")),
            "sha256": sha256_file(tf),
        }
    return out


def do_backup(project_id: str, out_dir: Path, force: bool = False) -> None:
    pdir = project_dir(project_id)
    if not pdir.exists():
        raise FileNotFoundError(f"Project package not found: {pdir}")
    pkg_dest = out_dir / "project.chatcutproject"
    if pkg_dest.exists():
        if not force:
            raise FileExistsError(
                f"Backup already exists at {pkg_dest}. Use a new independent backup directory per edit round (or pass --force to explicitly replace)."
            )
        shutil.rmtree(pkg_dest)
    shutil.copytree(
        pdir,
        pkg_dest,
        ignore=shutil.ignore_patterns(".render-previews", "*.tmp"),
    )
    src_snap = snapshot_timelines(pdir)
    bak_snap = snapshot_timelines(pkg_dest)
    if src_snap != bak_snap:
        raise RuntimeError(
            f"Backup verification failed: copied package timeline hashes differ from live source package ({pkg_dest})."
        )
    manifest = {
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "projectId": project_id,
        "sourcePackage": str(pdir),
        "backupPackage": str(pkg_dest),
        "backupVerified": True,
        "timelines": bak_snap,
    }
    write_json(out_dir / "baseline_manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


def do_verify(manifest_path: Path, timeline_ids: list[str] | None = None) -> None:
    m = read_json(manifest_path)
    pdir = Path(m["sourcePackage"])
    bdir = Path(m["backupPackage"])
    current = snapshot_timelines(pdir)
    backup_now = snapshot_timelines(bdir) if bdir.exists() else {}
    baseline = m["timelines"]
    targets = timeline_ids or list(baseline.keys())
    ok = True
    report = []
    for tid in targets:
        b = baseline.get(tid)
        c = current.get(tid)
        bk = backup_now.get(tid)
        if not b:
            report.append({"timelineId": tid, "status": "not_in_baseline"})
            ok = False
        elif not bk or bk["sha256"] != b["sha256"]:
            report.append(
                {
                    "timelineId": tid,
                    "name": b.get("name"),
                    "status": "BACKUP_CORRUPT_OR_STALE",
                    "manifestSha": b["sha256"],
                    "backupCopySha": bk["sha256"] if bk else None,
                }
            )
            ok = False
        elif not c:
            report.append({"timelineId": tid, "status": "missing_now"})
            ok = False
        elif b["sha256"] != c["sha256"]:
            report.append(
                {
                    "timelineId": tid,
                    "name": c.get("name"),
                    "status": "CHANGED",
                    "baselineSha": b["sha256"],
                    "currentSha": c["sha256"],
                }
            )
            ok = False
        else:
            report.append(
                {
                    "timelineId": tid,
                    "name": c.get("name"),
                    "status": "UNCHANGED",
                    "sha256": c["sha256"],
                    "backupCopyMatch": True,
                }
            )
    print(json.dumps({"ok": ok, "timelines": report}, ensure_ascii=False, indent=2))
    if not ok:
        sys.exit(2)


def main() -> None:
    ap = argparse.ArgumentParser(description="ChatCut project backup & hash verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_bak = sub.add_parser("create", help="Create baseline backup + manifest")
    p_bak.add_argument("--project-id", required=True)
    p_bak.add_argument("--out-dir", required=True, type=Path)
    p_bak.add_argument("--force", action="store_true")

    p_ver = sub.add_parser("verify", help="Verify timeline SHA256 against baseline_manifest.json")
    p_ver.add_argument("--manifest", required=True, type=Path)
    p_ver.add_argument("--timeline-id", action="append", help="Check specific timeline UUID(s)")

    args = ap.parse_args()
    if args.cmd == "create":
        do_backup(args.project_id, args.out_dir, args.force)
    elif args.cmd == "verify":
        do_verify(args.manifest, args.timeline_id)


if __name__ == "__main__":
    main()
