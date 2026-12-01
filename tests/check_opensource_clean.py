"""Automated open-source release hygiene & portability verification suite.

Checks:
1. Generic leak patterns: absolute Windows drive paths, UNC shares, real (non-placeholder)
   UUIDs, personal e-mail addresses, mainland phone numbers and API-key-like secrets.
2. Optional private patterns (brand names, people, internal project IDs, internal tool names)
   loaded from a LOCAL, UNTRACKED file so that the deny-list itself is never published:
     - env var ``OSS_PRIVATE_PATTERNS_FILE``, or
     - ``tests/private_patterns.local.txt`` (git-ignored)
   One regex per line; blank lines and lines starting with ``#`` are ignored.
3. Zero Python syntax errors across every ``.py`` script (compiled in memory, no ``__pycache__``).
4. Every CLI script cleanly runs ``--help`` with exit code 0 (zero third-party dependency crash).
5. JSON validity for every ``.json`` file in the repository.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRIVATE_FILE = REPO_ROOT / "tests" / "private_patterns.local.txt"

GENERIC_PATTERNS: dict[str, str] = {
    "absolute_drive_path": r"(?<![A-Za-z0-9])[A-Za-z]:[\\/](?!/)",
    "unc_share": r"\\\\[A-Za-z0-9._-]+\\",
    "real_uuid": r"\b(?!0{8}-0{4}-0{4}-0{4}-)[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
    "personal_email": r"(?i)\b[a-z0-9._%+-]+@(?!example\.(?:com|org)\b|users\.noreply\.github\.com\b)[a-z0-9-]+\.[a-z.]{2,}\b",
    "cn_mobile": r"(?<!\d)1[3-9]\d{9}(?!\d)",
    "secret_like": r"(?i)(?:api[_-]?key|secret|token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{12,}['\"]|\bsk-[A-Za-z0-9]{16,}",
}

TEXT_EXTS = {".md", ".py", ".json", ".txt", ".srt", ".example", ".yml", ".yaml", ".toml"}
CLI_SCRIPTS = [
    "scripts/install_skill.py",
    "scripts/transcribe_local.py",
    "scripts/edit_kit/cc_backup.py",
    "scripts/edit_kit/cc_cut.py",
    "scripts/edit_kit/cc_captions.py",
    "scripts/edit_kit/cc_validate.py",
    "scripts/edit_kit/cc_preview.py",
]


def load_private_patterns() -> tuple[list[str], str | None]:
    env_path = os.environ.get("OSS_PRIVATE_PATTERNS_FILE")
    path = Path(env_path) if env_path else DEFAULT_PRIVATE_FILE
    if not path.is_file():
        return [], None
    pats = [
        ln.strip()
        for ln in path.read_text(encoding="utf-8-sig").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]
    return pats, str(path)


def iter_repo_files():
    for f in sorted(REPO_ROOT.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts or ".git" in f.parts:
            continue
        yield f


def main() -> int:
    errors: list[str] = []
    self_path = Path(__file__).resolve()
    private_patterns, private_source = load_private_patterns()
    private_file = Path(private_source).resolve() if private_source else None

    scanned = 0
    for f in iter_repo_files():
        rf = f.resolve()
        if rf == self_path or (private_file and rf == private_file) or f.name.endswith(".local.txt"):
            continue
        if f.suffix.lower() in TEXT_EXTS or f.name in {"LICENSE", ".gitignore", ".env.example"}:
            scanned += 1
            text = f.read_text(encoding="utf-8-sig")
            rel = f.relative_to(REPO_ROOT)
            for name, pat in GENERIC_PATTERNS.items():
                m = re.search(pat, text)
                if m:
                    line = text.count("\n", 0, m.start()) + 1
                    errors.append(f"LEAK_GENERIC[{name}]: {rel}:{line}")
            for idx, pat in enumerate(private_patterns, 1):
                m = re.search(pat, text)
                if m:
                    line = text.count("\n", 0, m.start()) + 1
                    # Never echo the private pattern itself, only its index.
                    errors.append(f"LEAK_PRIVATE[#{idx}]: {rel}:{line}")

    json_count = 0
    for jf in iter_repo_files():
        if jf.suffix.lower() != ".json":
            continue
        json_count += 1
        try:
            json.loads(jf.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            errors.append(f"INVALID_JSON: {jf.relative_to(REPO_ROOT)}: {exc}")

    py_files = [f for f in iter_repo_files() if f.suffix == ".py"]
    for pf in py_files:
        try:
            compile(pf.read_text(encoding="utf-8-sig"), str(pf), "exec")
        except SyntaxError as exc:
            errors.append(f"SYNTAX_ERROR: {pf.relative_to(REPO_ROOT)}: {exc}")

    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    for rel in CLI_SCRIPTS:
        script_path = REPO_ROOT / rel
        res = subprocess.run(
            [sys.executable, "-B", str(script_path), "--help"],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
        if res.returncode != 0:
            errors.append(f"CLI_HELP_FAIL: {rel} exit={res.returncode} stderr={res.stderr.strip()}")

    print(
        json.dumps(
            {
                "repoRoot": REPO_ROOT.name,
                "scannedTextFiles": scanned,
                "genericPatterns": len(GENERIC_PATTERNS),
                "privatePatterns": len(private_patterns),
                "privatePatternSource": "local file" if private_source else None,
                "validatedJsonFiles": json_count,
                "compiledPyFiles": len(py_files),
                "smokeTestedClis": len(CLI_SCRIPTS),
                "errorCount": len(errors),
                "errors": errors,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if not private_source:
        print(
            "NOTE: no private pattern file found; only generic checks ran. "
            "Maintainers should provide tests/private_patterns.local.txt or OSS_PRIVATE_PATTERNS_FILE.",
            file=sys.stderr,
        )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
