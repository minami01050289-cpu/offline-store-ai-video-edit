# `scripts/edit_kit` — Standard ChatCut Desktop CLI Toolkit

Zero third-party Python dependencies (Python 3.10+ stdlib only). Connects to local ChatCut Desktop via MCP stdio and reads/writes project timelines with SHA256 safety verification.

All paths auto-detect across Windows / macOS / Linux and can be overridden via `.env` (see repository `.env.example`).

---

## CLI Reference

### 1. Baseline Backup & Tamper Verification (`cc_backup.py`)
```bash
# Snapshot the project package & record SHA256 of every timeline before editing
python scripts/edit_kit/cc_backup.py create --project-id <PROJECT_UUID> --out-dir ./analysis/YYYYMMDD_task/backup

# Verify preserved timelines remain untouched after edits
python scripts/edit_kit/cc_backup.py verify --manifest ./analysis/YYYYMMDD_task/backup/baseline_manifest.json --timeline-id <V1_UUID>
```

### 2. Multi-Track Structural Validation, State Parity & RMS Probe (`cc_validate.py`)
```bash
# List projects or timelines
python scripts/edit_kit/cc_validate.py list
python scripts/edit_kit/cc_validate.py list --project-id <PROJECT_UUID>

# Validate V1/A1 media-link (0 gaps/overlaps), A2+ SFX/BGM tracks, captions, MCP schema & STATE.json parity
python scripts/edit_kit/cc_validate.py check \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --state-json ./analysis/YYYYMMDD_task/STATE.json

# Probe 50ms WAV audio RMS energy to find clean silence cut points
python scripts/edit_kit/cc_validate.py rms --wav ./preview/sample.wav --start 12.0 --end 16.0
```

### 3. Declarative A-Roll Assembly (`cc_cut.py`)
```bash
# Assemble linked A/V clips from plan.json (supports playbackRate & microsecond source_in_us)
python scripts/edit_kit/cc_cut.py \
  --project-id <PROJECT_UUID> \
  --plan ./analysis/YYYYMMDD_task/preview/plan_v1.json \
  --timeline-name "1128-demo v1" \
  --smooth-frames 2 --activate \
  --receipt ./analysis/YYYYMMDD_task/preview/cut_receipt_v1.json
```

### 4. Native Single-Track & Optional Dual-Speaker Captions (`cc_captions.py`)
```bash
# Default single-track caption import + optional forbidden-word guard
python scripts/edit_kit/cc_captions.py import \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --srt ./analysis/YYYYMMDD_task/preview/v1_captions.srt \
  --preset plain-readable \
  --forbidden-file ./profiles/offline-store-template/forbidden-words.txt

# Optional dual-speaker caption import (Host/Staff white vs Guest/Customer warm yellow)
python scripts/edit_kit/cc_captions.py import-dual \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --primary-srt ./analysis/YYYYMMDD_task/preview/v1_staff.srt \
  --secondary-srt ./analysis/YYYYMMDD_task/preview/v1_customer.srt \
  --caption-profile ./profiles/offline-store-template/caption-style.json \
  --forbidden-file ./profiles/offline-store-template/forbidden-words.txt

# Explicit --primary-name / --secondary-name and per-track --*-style-json override profile values.
# Omit --caption-profile to use the built-in presets.

# Inspect caption tracks & card counts on disk
python scripts/edit_kit/cc_captions.py inspect --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID>
```

### 5. Native Contact Sheet & Audio Mix Preview (`cc_preview.py`)
```bash
# Render frame contact sheet (.jpeg) + full/ranged audio mix (.mp3) for direct multimodal agent inspection
python scripts/edit_kit/cc_preview.py \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --out-dir ./analysis/YYYYMMDD_task/preview \
  --views both --prefix v1_qa
```
