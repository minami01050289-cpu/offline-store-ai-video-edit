"""Render native ChatCut contact sheets & audio mixes (auto-encoded to MP3 for direct multimodal review)."""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
from pathlib import Path

from mcp_client import (
    ChatCutMcpClient,
    get_ffmpeg_bin,
    project_dir,
    read_json,
    resolve_timeline_uuid,
    write_json,
)


def pick_junction_frames(project_id: str, full_tid: str, max_frames: int = 25) -> list[int]:
    tl_file = project_dir(project_id) / "timelines" / f"{full_tid}.json"
    tl = read_json(tl_file)
    v_items = sorted(tl.get("videoItems", []), key=lambda x: x["startFrame"])
    total = int(tl.get("durationFrames", 0))
    if not v_items or total <= 0:
        raise RuntimeError(f"Timeline {full_tid} has no renderable video items.")
    frames: set[int] = {0, max(0, total - 1)}
    for v in v_items:
        frames.add(int(v["startFrame"]))
        frames.add(int(v["startFrame"] + v["durationFrames"] // 2))
    ordered = sorted(f for f in frames if 0 <= f < total)
    if len(ordered) <= max_frames:
        return ordered
    step = (len(ordered) - 1) / float(max_frames - 1)
    return sorted({ordered[round(i * step)] for i in range(max_frames)})


def main() -> None:
    ap = argparse.ArgumentParser(description="Render ChatCut native viewer contact sheet and/or audio mix MP3")
    ap.add_argument("--project-id", required=True)
    ap.add_argument("--timeline-id", required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--views", choices=["viewer", "sound", "both"], default="viewer")
    ap.add_argument("--frames", help="Comma-separated exact frame numbers (overrides auto junction frames)")
    ap.add_argument("--from-frame", type=int, help="Optional start frame for sound range")
    ap.add_argument("--to-frame", type=int, help="Optional exclusive end frame for sound range")
    ap.add_argument("--prefix", default="preview")
    args = ap.parse_args()

    full_tid = resolve_timeline_uuid(args.project_id, args.timeline_id)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, object] = {"projectId": args.project_id, "timelineId": full_tid}

    with ChatCutMcpClient("edit-kit-preview") as cc:
        if args.views in ("viewer", "both"):
            if args.frames:
                f_list = sorted({int(x.strip()) for x in args.frames.split(",") if x.strip()})[:25]
            else:
                f_list = pick_junction_frames(args.project_id, full_tid, max_frames=25)
            vr = cc.call_tool(
                "preview_timeline",
                {
                    "projectId": args.project_id,
                    "timelineId": full_tid,
                    "views": ["viewer"],
                    "viewerFrames": f_list,
                },
            )
            saved_imgs = []
            for idx, img in enumerate(vr["images"]):
                ext = img.get("mimeType", "image/jpeg").split("/")[-1]
                suffix = f"_{idx+1}" if len(vr["images"]) > 1 else ""
                p = args.out_dir / f"{args.prefix}_frames{suffix}.{ext}"
                p.write_bytes(base64.b64decode(img["data"]))
                saved_imgs.append(str(p))
            summary["viewer"] = {"frames": f_list, "images": saved_imgs, "texts": vr["texts"]}

        if args.views in ("sound", "both"):
            s_args: dict[str, object] = {
                "projectId": args.project_id,
                "timelineId": full_tid,
                "views": ["sound"],
            }
            if args.from_frame is not None:
                s_args["fromFrame"] = args.from_frame
            if args.to_frame is not None:
                s_args["toFrame"] = args.to_frame
            sr = cc.call_tool("preview_timeline", s_args)
            full_txt = "\n".join(sr["texts"])
            m = re.search(r"files in (.+?) mix (\S+)", full_txt)
            mp3_path = None
            mix_wav = None
            if m:
                mix_wav = Path(m.group(1).strip()) / m.group(2).strip()
                if mix_wav.exists():
                    mp3_path = args.out_dir / f"{args.prefix}_mix.mp3"
                    subprocess.run(
                        [
                            get_ffmpeg_bin(), "-y", "-i", str(mix_wav),
                            "-ac", "1", "-ar", "24000", "-b:a", "96k", str(mp3_path),
                        ],
                        check=True,
                        capture_output=True,
                    )
            summary["sound"] = {
                "mixWav": str(mix_wav) if mix_wav else None,
                "mp3": str(mp3_path) if mp3_path else None,
                "texts": sr["texts"],
            }

    write_json(args.out_dir / f"{args.prefix}_receipt.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
