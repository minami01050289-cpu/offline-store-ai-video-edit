"""Inspect & validate ChatCut Desktop project/timeline structure (multi-track aware), doc parity, and audio RMS."""

from __future__ import annotations

import argparse
import json
import struct
import sys
import wave
from pathlib import Path
from typing import Any

from mcp_client import (
    ChatCutMcpClient,
    project_dir,
    read_json,
    resolve_timeline_uuid,
    sha256_file,
)


def _scan_contiguous(items: list[dict[str, Any]]) -> tuple[int, int, int]:
    pos_f = 0
    g = 0
    ov = 0
    for it in items:
        if it["startFrame"] > pos_f:
            g += 1
        elif it["startFrame"] < pos_f:
            ov += 1
        pos_f = max(pos_f, it["startFrame"] + it["durationFrames"])
    return pos_f, g, ov


def _scan_overlaps_only(items: list[dict[str, Any]]) -> int:
    pos_f = 0
    ov = 0
    for it in items:
        if it["startFrame"] < pos_f:
            ov += 1
        pos_f = max(pos_f, it["startFrame"] + it["durationFrames"])
    return ov


def inspect_timeline_disk(project_id: str, timeline_id: str, fps: int = 30) -> dict[str, Any]:
    pdir = project_dir(project_id)
    full_tid = resolve_timeline_uuid(project_id, timeline_id)
    tl_file = pdir / "timelines" / f"{full_tid}.json"
    tl = read_json(tl_file)

    tracks = tl.get("tracks", [])
    track_by_id = {t["id"]: t for t in tracks}
    video_tracks = [t for t in tracks if t.get("type") == "video"]
    audio_tracks = [t for t in tracks if t.get("type") == "audio"]

    v_all = sorted(tl.get("videoItems", []), key=lambda x: x["startFrame"])
    a_all = sorted(tl.get("audioItems", []), key=lambda x: x["startFrame"])

    rels = tl.get("relations", [])
    rel_pairs: set[tuple[str, str]] = set()
    for r in rels:
        m = r.get("memberIds") or r.get("itemIds") or []
        for x in m:
            for y in m:
                if x != y:
                    rel_pairs.add((x, y))
        if r.get("sourceId") and r.get("targetId"):
            rel_pairs.add((r["sourceId"], r["targetId"]))
            rel_pairs.add((r["targetId"], r["sourceId"]))
        if r.get("videoItemId") and r.get("audioItemId"):
            rel_pairs.add((r["videoItemId"], r["audioItemId"]))

    v_ids = {v["id"] for v in v_all}
    if video_tracks:
        v1_tid = video_tracks[0]["id"]
        v_items = [v for v in v_all if v.get("trackId") == v1_tid] or v_all
    else:
        v_items = v_all

    a_by_track: dict[str, list[dict[str, Any]]] = {}
    for a in a_all:
        a_by_track.setdefault(a.get("trackId", ""), []).append(a)
    for lst in a_by_track.values():
        lst.sort(key=lambda x: x["startFrame"])

    a1_tid = None
    best_linked = -1
    for tid_cand, lst in a_by_track.items():
        cnt = sum(1 for a in lst if any((vid, a["id"]) in rel_pairs for vid in v_ids))
        if cnt > best_linked:
            best_linked = cnt
            a1_tid = tid_cand
    if a1_tid is None and audio_tracks:
        a1_tid = audio_tracks[0]["id"]

    a1_items = a_by_track.get(a1_tid, []) if a1_tid is not None else []
    extra_audio_tracks: list[dict[str, Any]] = []
    extra_audio_overlaps = 0
    for tid_cand, lst in a_by_track.items():
        if tid_cand == a1_tid:
            continue
        ov = _scan_overlaps_only(lst)
        extra_audio_overlaps += ov
        tmeta = track_by_id.get(tid_cand, {})
        extra_audio_tracks.append(
            {
                "trackId": tid_cand,
                "name": tmeta.get("name"),
                "itemCount": len(lst),
                "overlaps": ov,
            }
        )

    pos, gaps, overlaps = _scan_contiguous(v_items)
    _, audio_gaps, audio_overlaps = _scan_contiguous(a1_items)
    av_sync_mismatches = 0
    av_asset_mismatches = 0
    av_source_in_mismatches = 0
    linked_ok = 0

    if len(v_items) == len(a1_items):
        for v, a in zip(v_items, a1_items):
            if v["startFrame"] != a["startFrame"] or v["durationFrames"] != a["durationFrames"]:
                av_sync_mismatches += 1
            if v.get("assetId") != a.get("assetId"):
                av_asset_mismatches += 1
            if abs(int(v.get("sourceIn", 0)) - int(a.get("sourceIn", 0))) > 1:
                av_source_in_mismatches += 1
            if (v["id"], a["id"]) in rel_pairs:
                linked_ok += 1
    else:
        av_sync_mismatches = abs(len(v_items) - len(a1_items))

    cs = tl.get("captionSettings") or {}
    cap_cards = 0
    cap_tracks_info: list[dict[str, Any]] = []
    all_cap_spans: list[tuple[int, int, str]] = []
    cap_same_track_overlaps = 0
    cap_cross_track_overlaps = 0
    if cs.get("enabled") and cs.get("captionModelPath"):
        mp = pdir / cs["captionModelPath"]
        if mp.exists():
            md = read_json(mp)
            for tr in md.get("tracks", []):
                cards = sorted(tr.get("cards", []), key=lambda c: c.get("start", 0))
                cap_cards += len(cards)
                prev_e = 0
                for c in cards:
                    s_us, e_us = int(c.get("start", 0)), int(c.get("end", 0))
                    if s_us < prev_e:
                        cap_same_track_overlaps += 1
                    prev_e = max(prev_e, e_us)
                    all_cap_spans.append((s_us, e_us, tr.get("id", "")))
                st = tr.get("style") or {}
                cap_tracks_info.append(
                    {
                        "trackId": tr.get("id"),
                        "name": tr.get("name"),
                        "cardCount": len(cards),
                        "fontFamily": st.get("fontFamily"),
                        "color": st.get("color"),
                    }
                )
            all_cap_spans.sort(key=lambda x: (x[0], x[1]))
            for i in range(len(all_cap_spans) - 1):
                if all_cap_spans[i][1] > all_cap_spans[i + 1][0] and all_cap_spans[i][2] != all_cap_spans[i + 1][2]:
                    cap_cross_track_overlaps += 1

    svg_count = len(tl.get("svgItems", []))
    pixel_fx = tl.get("pixelEffectItems", [])
    zoom_count = sum(1 for fx in pixel_fx if "zoom" in str(fx.get("assetId", "")).lower())
    blur_count = sum(1 for fx in pixel_fx if "blur" in str(fx.get("assetId", "")).lower() or "face" in str(fx.get("assetId", "")).lower())

    dur_f = tl.get("durationFrames", pos)
    return {
        "projectId": project_id,
        "timelineId": full_tid,
        "timelineName": tl.get("name"),
        "timelineSha256": sha256_file(tl_file),
        "dimensions": [tl.get("compositionWidth"), tl.get("compositionHeight")],
        "durationFrames": dur_f,
        "durationSeconds": round(dur_f / float(fps), 3),
        "videoCount": len(v_items),
        "audioA1Count": len(a1_items),
        "audioTotalCount": len(a_all),
        "extraAudioTracks": extra_audio_tracks,
        "linkedPairCount": linked_ok,
        "gaps": gaps,
        "overlaps": overlaps,
        "audioA1Gaps": audio_gaps,
        "audioA1Overlaps": audio_overlaps,
        "extraAudioOverlaps": extra_audio_overlaps,
        "avSyncMismatches": av_sync_mismatches,
        "avAssetMismatches": av_asset_mismatches,
        "avSourceInMismatches": av_source_in_mismatches,
        "svgCount": svg_count,
        "zoomEffectCount": zoom_count,
        "blurEffectCount": blur_count,
        "captionsEnabled": bool(cs.get("enabled")),
        "captionCards": cap_cards,
        "captionTracks": cap_tracks_info,
        "captionSameTrackOverlaps": cap_same_track_overlaps,
        "captionCrossTrackOverlaps": cap_cross_track_overlaps,
        "structurePass": (
            gaps == 0
            and overlaps == 0
            and audio_gaps == 0
            and audio_overlaps == 0
            and extra_audio_overlaps == 0
            and av_sync_mismatches == 0
            and av_asset_mismatches == 0
            and av_source_in_mismatches == 0
            and len(v_items) == len(a1_items) == linked_ok
        ),
    }


def check_state_parity(disk_info: dict[str, Any], state_path: Path) -> dict[str, Any]:
    state = read_json(state_path)
    cc = state.get("chatcut") or {}
    checks = {
        "timeline_id": (cc.get("timeline_id"), disk_info["timelineId"]),
        "timeline_name": (cc.get("timeline_name"), disk_info["timelineName"]),
        "timeline_sha256": (cc.get("timeline_sha256"), disk_info["timelineSha256"]),
        "duration_frames": (cc.get("duration_frames"), disk_info["durationFrames"]),
        "video_count": (cc.get("video_count"), disk_info["videoCount"]),
        "linked_pair_count": (cc.get("linked_pair_count"), disk_info["linkedPairCount"]),
        "caption_cards": (cc.get("caption_cards"), disk_info["captionCards"]),
    }
    if "audio_total_count" in cc:
        checks["audio_total_count"] = (cc.get("audio_total_count"), disk_info["audioTotalCount"])
    elif "audio_count" in cc:
        checks["audio_count"] = (cc.get("audio_count"), disk_info["audioA1Count"])
    mismatches = {k: {"state": sv, "disk": dv} for k, (sv, dv) in checks.items() if sv != dv}
    return {"statePath": str(state_path), "parityPass": len(mismatches) == 0, "mismatches": mismatches}


def rms_probe(wav_path: Path, lo: float, hi: float, step: float = 0.05) -> None:
    with wave.open(str(wav_path), "rb") as w:
        sr = w.getframerate()
        sw = w.getsampwidth()
        nframes = w.getnframes()
        dur = nframes / sr
        hi = min(hi, dur)
        print(f"=== RMS {wav_path.name} [{lo:.2f}s - {hi:.2f}s] (dur={dur:.2f}s, sr={sr}) ===")
        t = lo
        while t < hi - 1e-6:
            f0 = max(0, int(t * sr))
            f1 = min(int((t + step) * sr), nframes)
            w.setpos(f0)
            raw = w.readframes(f1 - f0)
            if sw == 2 and raw:
                samples = struct.unpack(f"<{len(raw)//2}h", raw)
                rms = (sum(x * x for x in samples) / len(samples)) ** 0.5
                bar = "#" * min(40, int(rms / 250))
                print(f"  {t:7.2f}-{t+step:7.2f}: {rms:6.0f} {bar}")
            t += step


def main() -> None:
    ap = argparse.ArgumentParser(description="Validate ChatCut project/timeline & probe WAV RMS")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ls = sub.add_parser("list", help="List ChatCut projects or timelines in a project")
    p_ls.add_argument("--project-id", help="If provided, list timelines in this project")

    p_val = sub.add_parser("check", help="Validate project via MCP + inspect multi-track timeline structure on disk")
    p_val.add_argument("--project-id", required=True)
    p_val.add_argument("--timeline-id", required=True)
    p_val.add_argument("--fps", type=int, default=30)
    p_val.add_argument("--state-json", type=Path, help="Optional STATE.json to verify disk-vs-doc parity")
    p_val.add_argument("--skip-mcp", action="store_true", help="Disk-only structural check without calling MCP")

    p_rms = sub.add_parser("rms", help="Print 50ms RMS energy profile of a WAV window")
    p_rms.add_argument("--wav", required=True, type=Path)
    p_rms.add_argument("--start", required=True, type=float)
    p_rms.add_argument("--end", required=True, type=float)
    p_rms.add_argument("--step", type=float, default=0.05)

    args = ap.parse_args()
    if args.cmd == "list":
        with ChatCutMcpClient("edit-kit-list") as cc:
            if args.project_id:
                res = cc.call_tool("manage_timelines", {"projectId": args.project_id, "action": "list"})
            else:
                res = cc.call_tool("list_projects", {})
            print(res["texts"][0])
    elif args.cmd == "check":
        info = inspect_timeline_disk(args.project_id, args.timeline_id, fps=args.fps)
        parity = check_state_parity(info, args.state_json) if args.state_json else None
        mcp_valid = None
        if not args.skip_mcp:
            with ChatCutMcpClient("edit-kit-validate") as cc:
                v = cc.call_tool("validate_project", {"projectId": args.project_id})
                mcp_valid = json.loads(v["texts"][0])
        out: dict[str, Any] = {"disk": info, "mcpValidate": mcp_valid}
        if parity is not None:
            out["stateParity"] = parity
        print(json.dumps(out, ensure_ascii=False, indent=2))
        if (
            not info["structurePass"]
            or (mcp_valid and mcp_valid.get("status") != "valid")
            or (parity is not None and not parity["parityPass"])
        ):
            sys.exit(2)
    elif args.cmd == "rms":
        rms_probe(args.wav, args.start, args.end, args.step)


if __name__ == "__main__":
    main()
