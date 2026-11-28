"""Declarative A-roll assembly / timeline creation tool for ChatCut Desktop."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mcp_client import (
    ChatCutMcpClient,
    map_project_video_assets,
    normalize_media_path,
    project_dir,
    read_json,
    resolve_timeline_uuid,
    resolve_video_asset,
    sha256_file,
    write_json,
)


def main() -> None:
    ap = argparse.ArgumentParser(description="Build a ChatCut timeline from a standard plan.json")
    ap.add_argument("--project-id", required=True)
    ap.add_argument("--plan", required=True, type=Path, help="JSON array of {seg_id, id|source_path, start_f, dur_f, speed?, source_in_us?, status, label}")
    ap.add_argument("--timeline-name", help="Create a new timeline with this name (e.g. '1128-demo v1')")
    ap.add_argument("--timeline-id", help="Target an existing EMPTY timeline UUID/prefix")
    ap.add_argument("--ratio", default="9:16")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--source-index", type=Path, help="Optional JSON array [{id, path}] for auto-importing missing assets")
    ap.add_argument("--smooth-frames", type=int, default=0, help="Optional smooth_audio fade/crossfade frames (e.g. 2)")
    ap.add_argument("--activate", action="store_true", help="Switch active timeline to this timeline after edit")
    ap.add_argument("--receipt", type=Path, help="Optional path to save execution receipt JSON")
    args = ap.parse_args()

    if not args.timeline_name and not args.timeline_id:
        ap.error("Provide either --timeline-name (create new) or --timeline-id (existing empty).")

    plan: list[dict[str, Any]] = read_json(args.plan)
    src_map: dict[str, list[str]] = {}
    if args.source_index and args.source_index.exists():
        for item in read_json(args.source_index):
            if str(item.get("name", item.get("path", ""))).lower().endswith((".mov", ".mp4", ".m4v", ".mkv")):
                if item.get("id") and item.get("path"):
                    sid = str(item["id"])
                    p_str = str(item["path"])
                    norm_list = [normalize_media_path(x) for x in src_map.get(sid, [])]
                    if normalize_media_path(p_str) not in norm_list:
                        src_map.setdefault(sid, []).append(p_str)

    def pick_import_path(seg: dict[str, Any]) -> str:
        if seg.get("source_path"):
            return str(seg["source_path"])
        sid = str(seg.get("id", ""))
        hits = src_map.get(sid, [])
        if len(hits) > 1:
            raise ValueError(
                f"Ambiguous short id={sid!r} in source-index matches multiple files: {hits}. "
                "Specify explicit source_path or asset_id in plan.json."
            )
        if len(hits) == 1:
            return hits[0]
        return ""

    with ChatCutMcpClient("edit-kit-cut") as cc:
        assets = map_project_video_assets(args.project_id)
        for seg in plan:
            hit = resolve_video_asset(
                assets,
                asset_id=seg.get("asset_id"),
                source_path=seg.get("source_path"),
                short_id=None if (seg.get("asset_id") or seg.get("source_path")) else seg.get("id"),
            )
            if hit is None:
                import_path = pick_import_path(seg)
                if not import_path:
                    raise KeyError(
                        f"Asset for segment {seg.get('seg_id')!r} missing from project and no unambiguous source_path/source-index provided."
                    )
                cc.call_tool(
                    "push_asset",
                    {
                        "projectId": args.project_id,
                        "filePath": import_path,
                        "type": "video",
                        "skipTranscription": True,
                    },
                )
        assets = map_project_video_assets(args.project_id)

        if args.timeline_name:
            cr = cc.call_tool(
                "manage_timelines",
                {
                    "projectId": args.project_id,
                    "action": "create",
                    "name": args.timeline_name,
                    "ratio": args.ratio,
                    "activate": args.activate,
                },
            )
            short_id = json.loads(cr["texts"][0])["created"]["id"]
            full_tid = resolve_timeline_uuid(args.project_id, short_id)
        else:
            full_tid = resolve_timeline_uuid(args.project_id, args.timeline_id)

        tl_file = project_dir(args.project_id) / "timelines" / f"{full_tid}.json"
        tl_before = read_json(tl_file)
        if tl_before.get("videoItems") or tl_before.get("audioItems"):
            raise RuntimeError(
                f"Refusing to overwrite non-empty timeline {full_tid}. Create a new vN timeline instead."
            )

        pos = 0
        adds = []
        mapped_plan = []
        for seg in plan:
            asset = resolve_video_asset(
                assets,
                asset_id=seg.get("asset_id"),
                source_path=seg.get("source_path"),
                short_id=None if (seg.get("asset_id") or seg.get("source_path")) else seg.get("id"),
            )
            if asset is None:
                raise KeyError(f"Asset still unresolved after push_asset for segment {seg.get('seg_id')!r}")
            start_f = int(seg["start_f"])
            dur_f = int(seg["dur_f"])
            speed = float(seg.get("speed", 1.0))
            if seg.get("source_in_us") is not None:
                source_in_us = int(seg["source_in_us"])
                lo_sec = source_in_us / 1_000_000.0
            else:
                lo_sec = start_f / float(args.fps)
                source_in_us = round(lo_sec * 1_000_000)
            hi_sec = lo_sec + (dur_f / float(args.fps)) * speed
            add_entry: dict[str, Any] = {
                "type": "video",
                "media": "audio-video",
                "assetId": asset["assetId"],
                "trackId": "V1",
                "sourceIn": source_in_us,
                "startFrame": pos,
                "durationFrames": dur_f,
            }
            if abs(speed - 1.0) > 1e-6:
                add_entry["playbackRate"] = speed
            adds.append(add_entry)
            mapped_plan.append(
                {
                    **seg,
                    "assetId": asset["assetId"],
                    "sourcePath": asset["path"],
                    "sourceInSec": round(lo_sec, 6),
                    "sourceOutSec": round(hi_sec, 6),
                    "speed": speed,
                    "timelineStartFrame": pos,
                    "timelineEndFrame": pos + dur_f,
                    "timelineStartSec": round(pos / float(args.fps), 6),
                    "timelineEndSec": round((pos + dur_f) / float(args.fps), 6),
                }
            )
            pos += dur_f

        cc.call_tool(
            "edit_item",
            {"projectId": args.project_id, "timelineId": full_tid, "adds": adds},
        )

        smooth_res = None
        if args.smooth_frames > 0:
            sm = cc.call_tool(
                "smooth_audio",
                {
                    "projectId": args.project_id,
                    "timelineId": full_tid,
                    "crossfadeDurationFrames": max(2, args.smooth_frames),
                    "fadeDurationFrames": args.smooth_frames,
                },
            )
            smooth_res = json.loads(sm["texts"][0])

        if args.activate:
            cc.call_tool(
                "manage_timelines",
                {"projectId": args.project_id, "action": "switch", "timelineId": full_tid},
            )

        val = json.loads(cc.call_tool("validate_project", {"projectId": args.project_id})["texts"][0])
        receipt = {
            "projectId": args.project_id,
            "timelineId": full_tid,
            "timelineName": read_json(tl_file).get("name"),
            "timelineSha256": sha256_file(tl_file),
            "fps": args.fps,
            "totalFrames": pos,
            "durationSeconds": round(pos / float(args.fps), 3),
            "segmentCount": len(adds),
            "smoothAudio": smooth_res,
            "validate": val,
            "segments": mapped_plan,
        }
        if args.receipt:
            write_json(args.receipt, receipt)
        print(json.dumps({k: v for k, v in receipt.items() if k != "segments"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
