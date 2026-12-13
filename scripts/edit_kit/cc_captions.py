"""Import, style (single-track or dual-speaker), and verify native ChatCut Desktop captions."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from mcp_client import (
    ChatCutMcpClient,
    project_dir,
    read_json,
    resolve_timeline_uuid,
    sha256_file,
    write_json,
)

DATA_SYMBOLS = frozenset("%‰/-")
DECIMAL_POINT = re.compile(r"(?<=\d)\.(?=\d)")

STYLE_PRESETS: dict[str, dict[str, Any]] = {
    "plain-readable": {
        "fontFamily": "Noto Sans SC",
        "fontSize": "54px",
        "fontWeight": 600,
        "color": "#FFFFFF",
        "strokeColor": "#000000",
        "strokeWidth": 6,
        "textShadow": "0 3px 10px rgba(0,0,0,0.85)",
        "displayMode": "single",
        "highlightUnit": "off",
        "align": "center",
        "lineHeight": 1.3,
    },
    "plain-subtle": {
        "fontFamily": "Noto Sans SC",
        "fontSize": "50px",
        "fontWeight": 500,
        "color": "#FFFFFF",
        "strokeColor": "#1A1A1A",
        "strokeWidth": 4,
        "textShadow": "0 2px 8px rgba(0,0,0,0.7)",
        "displayMode": "single",
        "highlightUnit": "off",
        "align": "center",
        "lineHeight": 1.3,
    },
    "guest-warm": {
        "fontFamily": "Xinqingnian Ti",
        "fontSize": "54px",
        "fontWeight": 400,
        "color": "#FFF0A6",
        "strokeColor": "#000000",
        "strokeWidth": 6,
        "textShadow": "0 3px 10px rgba(0,0,0,0.85)",
        "displayMode": "single",
        "highlightUnit": "off",
        "align": "center",
        "lineHeight": 1.3,
    },
}


SRT_TIME_RE = re.compile(
    r"^\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2}),(\d{3})\s*$"
)


def _to_us(h: str, m: str, s: str, ms: str) -> int:
    return ((int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(ms)) * 1000


def parse_and_validate_srt(
    srt_text: str,
    *,
    allow_punctuation: bool = False,
    allow_multiline: bool = False,
    timeline_duration_us: int | None = None,
    video_cuts_us: list[int] | None = None,
    allow_cross_cut: bool = False,
    forbidden_words: list[str] | None = None,
    max_chars: int | None = None,
) -> list[tuple[int, int, str]]:
    blocks = [b.strip() for b in re.split(r"\r?\n\r?\n+", srt_text.strip()) if b.strip()]
    if not blocks:
        raise ValueError("SRT content is empty.")
    prev_end_us = 0
    cuts = sorted(video_cuts_us or [])
    parsed: list[tuple[int, int, str]] = []
    for i, blk in enumerate(blocks, 1):
        lines = blk.splitlines()
        if len(lines) < 3:
            raise ValueError(f"Malformed SRT block #{i}: {blk!r}")
        if not allow_multiline and len(lines) != 3:
            raise ValueError(
                f"SRT block #{i} has {len(lines) - 2} text lines (must be strictly single-line): {lines[2:]!r}"
            )
        m = SRT_TIME_RE.match(lines[1])
        if not m:
            raise ValueError(f"Malformed SRT timestamp in block #{i}: {lines[1]!r}")
        start_us = _to_us(*m.groups()[:4])
        end_us = _to_us(*m.groups()[4:])
        if start_us < 0 or end_us <= start_us:
            raise ValueError(f"Invalid SRT timing in block #{i}: {start_us}..{end_us}")
        if i > 1 and start_us < prev_end_us:
            raise ValueError(f"Overlapping SRT block #{i}: start={start_us}us < prev_end={prev_end_us}us")
        if timeline_duration_us is not None and end_us > timeline_duration_us + 1000:
            raise ValueError(
                f"SRT block #{i} extends past timeline duration: end={end_us}us > timeline={timeline_duration_us}us"
            )
        if not allow_cross_cut and cuts:
            for c_us in cuts:
                if start_us + 2000 < c_us < end_us - 2000:
                    raise ValueError(
                        f"SRT block #{i} ({lines[2].strip()!r}) crosses video cut at {c_us/1_000_000:.3f}s "
                        f"[{start_us/1_000_000:.3f}s -> {end_us/1_000_000:.3f}s]"
                    )
        prev_end_us = end_us
        body = "".join(l.strip() for l in lines[2:])
        if not body:
            raise ValueError(f"SRT block #{i} has empty caption text.")
        if max_chars is not None and len(body) > max_chars:
            raise ValueError(f"SRT block #{i} exceeds {max_chars} chars ({len(body)}): {body!r}")
        if not allow_punctuation:
            bad = [
                ch for line in lines[2:] for ch in DECIMAL_POINT.sub("", line.strip())
                if ch.isspace() or unicodedata.category(ch).startswith("C")
                or (unicodedata.category(ch).startswith("P") and ch not in DATA_SYMBOLS)
            ]
            if bad:
                raise ValueError(
                    f"SRT block #{i} contains disallowed punctuation/space {bad!r}: {body!r}"
                )
        for fw in forbidden_words or []:
            if fw and fw in body:
                raise ValueError(f"SRT block #{i} contains forbidden term {fw!r}: {body!r}")
        parsed.append((start_us, end_us, body))
    return parsed


def load_forbidden_words(path: Path | None, inline: str | None) -> list[str]:
    words: list[str] = []
    if path and path.exists():
        for raw in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.split("#", 1)[0].strip()
            if line:
                words.extend([w.strip() for w in re.split(r"[,，、\s]+", line) if w.strip()])
    if inline:
        words.extend([w.strip() for w in re.split(r"[,，、\s]+", inline) if w.strip()])
    return list(dict.fromkeys(words))


def count_disk_caption_cards(project_id: str, full_tid: str) -> dict[str, Any]:
    pdir = project_dir(project_id)
    tl_file = pdir / "timelines" / f"{full_tid}.json"
    tl = read_json(tl_file)
    cs = tl.get("captionSettings") or {}
    tracks_summary = []
    total = 0
    if cs.get("captionModelPath"):
        mp = pdir / cs["captionModelPath"]
        if mp.exists():
            md = read_json(mp)
            for t in md.get("tracks", []):
                n = len(t.get("cards", []))
                total += n
                st = t.get("style") or {}
                tracks_summary.append(
                    {
                        "trackId": t.get("id"),
                        "name": t.get("name"),
                        "cardCount": n,
                        "fontFamily": st.get("fontFamily"),
                        "color": st.get("color"),
                    }
                )
    return {
        "enabled": bool(cs.get("enabled")),
        "captionModelPath": cs.get("captionModelPath"),
        "totalCards": total,
        "tracks": tracks_summary,
        "style": {
            k: cs.get(k)
            for k in ("fontFamily", "fontSize", "color", "strokeColor", "strokeWidth", "textShadow", "highlightUnit", "top", "left", "width")
        },
        "timelineSha256": sha256_file(tl_file),
    }


def dual_track_settings(args):
    """Resolve both tracks before opening the editor or replacing captions."""
    profile = read_json(args.caption_profile) if args.caption_profile else {}
    if not isinstance(profile, dict):
        raise ValueError("Caption profile must be a JSON object")

    def track(key, name, default_name, override, preset):
        entry = profile.get(key) if args.caption_profile else STYLE_PRESETS[preset]
        if not isinstance(entry, dict):
            raise ValueError(f"Missing or invalid caption profile entry: {key}")
        style = dict(entry)
        profile_name = style.pop("trackName", default_name)
        if name is None:
            name = profile_name
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Invalid track name: {key}")
        if override:
            style = read_json(override)
        if not isinstance(style, dict) or not style:
            raise ValueError(f"Empty or invalid caption style: {key}")
        return name, style

    primary = track("primary_host_or_staff", args.primary_name, "Host_Primary",
                    args.primary_style_json, "plain-readable")
    secondary = track("secondary_guest_or_customer", args.secondary_name, "Guest_Secondary",
                      args.secondary_style_json, "guest-warm")
    if primary[0] == secondary[0]:
        raise ValueError("Caption track names must be distinct")
    return primary, secondary


def imported_track_id(tracks, name):
    matches = [t for t in tracks if t.get("name") == name]
    if not matches:
        matches = [t for t in tracks if name in (t.get("name") or "")]
    if len(matches) != 1 or not matches[0].get("trackId"):
        raise ValueError(f"Cannot uniquely identify imported caption track: {name}")
    return matches[0]["trackId"]


def main() -> None:
    ap = argparse.ArgumentParser(description="Import, style (single or dual-speaker), and verify native ChatCut captions")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_common_import_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--project-id", required=True)
        p.add_argument("--timeline-id", required=True)
        p.add_argument("--language", default="zh-CN")
        p.add_argument("--allow-punctuation", action="store_true")
        p.add_argument("--allow-multiline", action="store_true")
        p.add_argument("--allow-cross-cut", action="store_true")
        p.add_argument("--forbidden-file", type=Path, help="Optional text file with forbidden words/terms")
        p.add_argument("--forbidden", help="Optional inline comma/dunhao-separated forbidden terms")
        p.add_argument("--max-chars", type=int, default=14, help="Max single-line chars (0 to disable)")
        p.add_argument("--fps", type=int, default=30)
        p.add_argument("--receipt", type=Path)

    p_imp = sub.add_parser("import", help="Import single-track SRT into native captions & apply readable style")
    add_common_import_args(p_imp)
    p_imp.add_argument("--srt", required=True, type=Path)
    p_imp.add_argument("--preset", choices=list(STYLE_PRESETS.keys()), default="plain-readable")
    p_imp.add_argument("--style-json", type=Path, help="Optional custom style JSON overriding preset")

    p_dual = sub.add_parser("import-dual", help="Import dual-speaker SRTs (Host/Staff + Guest/Customer) onto distinct styled tracks")
    add_common_import_args(p_dual)
    p_dual.add_argument("--primary-srt", required=True, type=Path, help="SRT for primary speaker (e.g. Host/Staff)")
    p_dual.add_argument("--secondary-srt", required=True, type=Path, help="SRT for secondary speaker (e.g. Guest/Customer)")
    p_dual.add_argument("--caption-profile", type=Path, help="Dual-track caption-style.json")
    p_dual.add_argument("--primary-name")
    p_dual.add_argument("--secondary-name")
    p_dual.add_argument("--primary-style-json", type=Path, help="Optional custom style JSON for primary track")
    p_dual.add_argument("--secondary-style-json", type=Path, help="Optional custom style JSON for secondary track")

    p_chk = sub.add_parser("inspect", help="Inspect native caption count & styles on disk")
    p_chk.add_argument("--project-id", required=True)
    p_chk.add_argument("--timeline-id", required=True)

    args = ap.parse_args()
    full_tid = resolve_timeline_uuid(args.project_id, args.timeline_id)

    if args.cmd == "inspect":
        print(json.dumps(count_disk_caption_cards(args.project_id, full_tid), ensure_ascii=False, indent=2))
        return

    tl_data = read_json(project_dir(args.project_id) / "timelines" / f"{full_tid}.json")
    v_items = sorted(tl_data.get("videoItems", []), key=lambda x: x["startFrame"])
    tl_dur_f = int(tl_data.get("durationFrames") or (v_items[-1]["startFrame"] + v_items[-1]["durationFrames"] if v_items else 0))
    tl_dur_us = round(tl_dur_f * 1_000_000 / float(args.fps)) if tl_dur_f > 0 else None
    cuts_us = [round((v["startFrame"] + v["durationFrames"]) * 1_000_000 / float(args.fps)) for v in v_items[:-1]]
    forbidden = load_forbidden_words(args.forbidden_file, args.forbidden)
    max_chars = args.max_chars if args.max_chars > 0 else None

    if args.cmd == "import":
        srt_text = args.srt.read_text(encoding="utf-8-sig")
        expected_cards = len(
            parse_and_validate_srt(
                srt_text,
                allow_punctuation=args.allow_punctuation,
                allow_multiline=args.allow_multiline,
                timeline_duration_us=tl_dur_us,
                video_cuts_us=cuts_us,
                allow_cross_cut=args.allow_cross_cut,
                forbidden_words=forbidden,
                max_chars=max_chars,
            )
        )
        style = read_json(args.style_json) if args.style_json else STYLE_PRESETS[args.preset]
        with ChatCutMcpClient("edit-kit-captions") as cc:
            imp = json.loads(
                cc.call_tool(
                    "edit_captions",
                    {
                        "projectId": args.project_id,
                        "timelineId": full_tid,
                        "action": "import_subtitles",
                        "subtitleContent": srt_text,
                        "json": json.dumps({"format": "srt", "languageCode": args.language, "replaceExisting": True}, ensure_ascii=False),
                    },
                )["texts"][0]
            )
            st_payload: dict[str, Any] = {"style": style}
            if imp.get("revision"):
                st_payload["revision"] = imp["revision"]
            st = json.loads(
                cc.call_tool(
                    "edit_captions",
                    {"projectId": args.project_id, "timelineId": full_tid, "action": "style", "json": json.dumps(st_payload, ensure_ascii=False)},
                )["texts"][0]
            )
            rb = json.loads(
                cc.call_tool("read_captions", {"projectId": args.project_id, "timelineId": full_tid, "json": json.dumps({"limit": 1, "offset": 0})})["texts"][0]
            )
            val = json.loads(cc.call_tool("validate_project", {"projectId": args.project_id})["texts"][0])
            disk = count_disk_caption_cards(args.project_id, full_tid)
            out = {
                "projectId": args.project_id,
                "timelineId": full_tid,
                "expectedCards": expected_cards,
                "mcpReadbackTotalCards": int((rb.get("page") or {}).get("total", -1)),
                "captionRevision": st.get("revision"),
                "disk": disk,
                "validate": val,
            }
            if args.receipt:
                write_json(args.receipt, out)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            if out["mcpReadbackTotalCards"] != expected_cards or disk["totalCards"] != expected_cards:
                raise RuntimeError(f"Caption readback mismatch: expected={expected_cards}, disk={disk['totalCards']}")
        return

    # Dual-speaker import
    p_srt = args.primary_srt.read_text(encoding="utf-8-sig")
    s_srt = args.secondary_srt.read_text(encoding="utf-8-sig")
    p_parsed = parse_and_validate_srt(
        p_srt,
        allow_punctuation=args.allow_punctuation,
        allow_multiline=args.allow_multiline,
        timeline_duration_us=tl_dur_us,
        video_cuts_us=cuts_us,
        allow_cross_cut=args.allow_cross_cut,
        forbidden_words=forbidden,
        max_chars=max_chars,
    )
    s_parsed = parse_and_validate_srt(
        s_srt,
        allow_punctuation=args.allow_punctuation,
        allow_multiline=args.allow_multiline,
        timeline_duration_us=tl_dur_us,
        video_cuts_us=cuts_us,
        allow_cross_cut=args.allow_cross_cut,
        forbidden_words=forbidden,
        max_chars=max_chars,
    )
    # Verify zero cross-track overlaps between primary and secondary speakers
    combined = sorted([(s, e, "primary", t) for s, e, t in p_parsed] + [(s, e, "secondary", t) for s, e, t in s_parsed])
    for i in range(len(combined) - 1):
        if combined[i][1] > combined[i + 1][0]:
            raise ValueError(
                f"Cross-track caption overlap between {combined[i][2]} ({combined[i][3]!r}) and {combined[i+1][2]} ({combined[i+1][3]!r})"
            )

    (args.primary_name, p_style), (args.secondary_name, s_style) = dual_track_settings(args)
    expected_total = len(p_parsed) + len(s_parsed)

    with ChatCutMcpClient("edit-kit-captions-dual") as cc:
        cc.call_tool(
            "edit_captions",
            {
                "projectId": args.project_id,
                "timelineId": full_tid,
                "action": "import_subtitles",
                "subtitleContent": p_srt,
                "json": json.dumps({"format": "srt", "name": args.primary_name, "languageCode": args.language, "replaceExisting": True}, ensure_ascii=False),
            },
        )
        imp2 = json.loads(
            cc.call_tool(
                "edit_captions",
                {
                    "projectId": args.project_id,
                    "timelineId": full_tid,
                    "action": "import_subtitles",
                    "subtitleContent": s_srt,
                    "json": json.dumps({"format": "srt", "name": args.secondary_name, "languageCode": args.language, "replaceExisting": False}, ensure_ascii=False),
                },
            )["texts"][0]
        )
        disk_mid = count_disk_caption_cards(args.project_id, full_tid)
        t1_id = imported_track_id(disk_mid["tracks"], args.primary_name)
        t2_id = imported_track_id(disk_mid["tracks"], args.secondary_name)
        if t1_id == t2_id:
            raise ValueError("Both captions resolved to the same track")
        st = json.loads(
            cc.call_tool(
                "edit_captions",
                {
                    "projectId": args.project_id,
                    "timelineId": full_tid,
                    "action": "batch",
                    "revision": imp2["revision"],
                    "edits": [
                        {"action": "style", "style": p_style},
                        {"action": "set_track_style", "trackId": t1_id, "style": p_style, "mode": "replace"},
                        {"action": "set_track_style", "trackId": t2_id, "style": s_style, "mode": "replace"},
                    ],
                },
            )["texts"][0]
        )
        val = json.loads(cc.call_tool("validate_project", {"projectId": args.project_id})["texts"][0])
        disk = count_disk_caption_cards(args.project_id, full_tid)
        out = {
            "projectId": args.project_id,
            "timelineId": full_tid,
            "expectedTotalCards": expected_total,
            "primaryTrackId": t1_id,
            "secondaryTrackId": t2_id,
            "captionRevision": st.get("revision"),
            "disk": disk,
            "validate": val,
        }
        if args.receipt:
            write_json(args.receipt, out)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        if disk["totalCards"] != expected_total:
            raise RuntimeError(f"Dual caption mismatch: expected={expected_total}, disk={disk['totalCards']}")


if __name__ == "__main__":
    main()
