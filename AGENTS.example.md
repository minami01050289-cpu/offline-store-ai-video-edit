# Video Editing Workspace Agent Instructions (Template)

Copy this file to your own editing workspace root as `AGENTS.md` and adjust as needed.

- **Onboarding Order**: Read `README.md` and `HANDOFF.md` (if present) first. Only work inside the active task folder under `analysis/YYYYMMDD_<task>/`; never scan unrelated archives or recycle directories.
- **Single Source of Truth**: Install and read `.agents/skills/offline-store-ai-video-edit/SKILL.md` together with `references/editing-rules.md` and `references/workflow-and-delivery.md` before starting any substantive edit.
- **Native Multimodal Review**: Directly inspect rendered contact sheets (`.jpeg`) and audio mixes (`.mp3`/`.wav`) using native multimodal `read_file` — never route audio audition through external third-party APIs.
- **Standard Toolkit Discipline**: Always use `scripts/edit_kit/` CLIs (`cc_backup.py`, `cc_cut.py`, `cc_captions.py`, `cc_validate.py`, `cc_preview.py`). Do not write ad-hoc one-off timeline scripts inside task folders.
- **Optional Store Profiles**: Load a store profile under `profiles/<store_name>/` only when requested or configured for that task; keep the default workflow minimal and general-purpose.
- **Hard Guardrails**: Always create a SHA256-verified baseline backup before editing; protect user manual edits; never fabricate facts or mix speakers; verify disk-vs-doc parity with `cc_validate.py check --state-json`; never export final video or publish unless explicitly requested.
