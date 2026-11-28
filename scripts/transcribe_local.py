"""Cross-platform local video/audio transcription CLI powered by faster-whisper.

Features:
- Works on Windows, macOS, and Linux (automatic CUDA float16 -> CPU int8 fallback)
- Accepts a single media file OR an entire folder of clips (batch mode)
- Optional loudness boost (`--boost-db 18`) via ffmpeg for quiet B-camera tracks
- Outputs per-clip `.transcript.json` (word timestamps), `.transcript.txt`, `.srt`,
  plus a merged `transcript_all.txt` in batch mode.

Install optional ASR dependency:
  pip install faster-whisper
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

MEDIA_EXTS = {".mov", ".mp4", ".m4v", ".mkv", ".wav", ".mp3", ".m4a"}


def timestamp(seconds: float, srt: bool = False) -> str:
    millis = max(0, round(seconds * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    sep = "," if srt else "."
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{millis:03d}"


def prepare_audio(src: Path, boost_db: float, tmp_dir: Path, ffmpeg_bin: str) -> Path:
    if abs(boost_db) < 1e-6:
        return src
    wav = tmp_dir / f"{src.stem}_boost.wav"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-af",
            f"volume={boost_db}dB,alimiter=limit=0.95",
            str(wav),
        ],
        check=True,
    )
    return wav


def load_model(model_name_or_path: str, device: str, local_only: bool):
    from faster_whisper import WhisperModel  # lazy import so `--help` works without faster-whisper

    if device in ("auto", "cuda"):
        try:
            return WhisperModel(model_name_or_path, device="cuda", compute_type="float16", local_files_only=local_only), "cuda-float16"
        except Exception as err:
            if device == "cuda":
                raise
            print(f"[info] CUDA unavailable ({err}); falling back to CPU int8.", flush=True)
    return WhisperModel(model_name_or_path, device="cpu", compute_type="int8", local_files_only=local_only), "cpu-int8"


def transcribe_one(model, backend: str, src: Path, out_dir: Path, language: str, boost_db: float, ffmpeg_bin: str) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="asr_") as td:
        media_in = prepare_audio(src, boost_db, Path(td), ffmpeg_bin)
        segments_iter, info = model.transcribe(
            str(media_in),
            language=None if language == "auto" else language,
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 450},
            word_timestamps=True,
            condition_on_previous_text=True,
        )
        raw_segments = list(segments_iter)

    segments = []
    for seg in raw_segments:
        words = [
            {"start": w.start, "end": w.end, "word": w.word, "probability": w.probability}
            for w in (seg.words or [])
        ]
        segments.append(
            {
                "id": seg.id,
                "start": seg.start,
                "end": seg.end,
                "text": seg.text.strip(),
                "avg_logprob": seg.avg_logprob,
                "no_speech_prob": seg.no_speech_prob,
                "words": words,
            }
        )

    payload = {
        "source": str(src.resolve()),
        "language": info.language,
        "language_probability": info.language_probability,
        "duration": info.duration,
        "backend": backend,
        "boostDb": boost_db,
        "segments": segments,
    }
    stem = src.stem
    (out_dir / f"{stem}.transcript.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    text_lines = [f"[{timestamp(s['start'])} - {timestamp(s['end'])}] {s['text']}" for s in segments]
    (out_dir / f"{stem}.transcript.txt").write_text("\n".join(text_lines) + ("\n" if text_lines else ""), encoding="utf-8")
    srt_blocks = [
        f"{idx}\n{timestamp(s['start'], True)} --> {timestamp(s['end'], True)}\n{s['text']}"
        for idx, s in enumerate(segments, start=1)
    ]
    (out_dir / f"{stem}.srt").write_text("\n\n".join(srt_blocks) + ("\n" if srt_blocks else ""), encoding="utf-8")
    return text_lines


def main() -> None:
    ap = argparse.ArgumentParser(description="Cross-platform local video/audio transcription (faster-whisper)")
    ap.add_argument("input", type=Path, help="Input media file OR directory of media files")
    ap.add_argument("--output-dir", type=Path, required=True, help="Directory for transcript outputs")
    ap.add_argument(
        "--model",
        default=os.environ.get("ASR_MODEL", "large-v3-turbo"),
        help="Model name (e.g. large-v3-turbo, base) or local CTranslate2 model directory",
    )
    ap.add_argument("--language", default="zh", help="Language code (default: zh; use 'auto' for auto-detect)")
    ap.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    ap.add_argument("--local-only", action="store_true", help="Do not download weights from HuggingFace Hub")
    ap.add_argument("--boost-db", type=float, default=0.0, help="Optional ffmpeg audio gain boost in dB for quiet B-cams")
    ap.add_argument("--ffmpeg", default=os.environ.get("FFMPEG_BIN") or shutil.which("ffmpeg") or "ffmpeg")
    args = ap.parse_args()

    if args.input.is_dir():
        files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTS)
    elif args.input.is_file():
        files = [args.input]
    else:
        raise FileNotFoundError(f"Input not found: {args.input}")

    if not files:
        raise RuntimeError(f"No supported media files found in {args.input}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    model, backend = load_model(args.model, args.device, args.local_only)

    merged: list[str] = []
    for idx, f in enumerate(files, 1):
        print(f"[{idx}/{len(files)}] Transcribing {f.name} ({backend})...", flush=True)
        lines = transcribe_one(model, backend, f, args.output_dir, args.language, args.boost_db, args.ffmpeg)
        merged.append(f"=== {f.name} ===")
        merged.extend(lines if lines else ["(no speech detected)"])
        merged.append("")

    if len(files) > 1:
        (args.output_dir / "transcript_all.txt").write_text("\n".join(merged), encoding="utf-8")
    print(f"Done: {len(files)} file(s) -> {args.output_dir}")


if __name__ == "__main__":
    main()
