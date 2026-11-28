"""Cross-platform ChatCut Desktop MCP stdio client & local project helpers.

Zero third-party dependencies (Python 3.10+ standard library only).
All host-specific paths can be configured via environment variables or a `.env`
file in the current working directory / repository root:

  CHATCUT_PROJECTS_ROOT   Path to ChatCut `projects/` directory
  CHATCUT_MCP_CMD         Path or JSON array for ChatCut MCP launcher
  FFMPEG_BIN              Path to `ffmpeg` executable (default: PATH lookup)
  WORKSPACE_ROOT          Default workspace root
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _load_dotenv_once() -> None:
    """Minimal stdlib .env loader (never overwrites already-set env vars)."""
    candidates = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[2] / ".env",
    ]
    for env_path in candidates:
        if not env_path.is_file():
            continue
        for raw in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


_load_dotenv_once()


def get_workspace_root() -> Path:
    env_val = os.environ.get("WORKSPACE_ROOT")
    return Path(env_val).expanduser().resolve() if env_val else Path.cwd().resolve()


def get_chatcut_projects_root() -> Path:
    env_val = os.environ.get("CHATCUT_PROJECTS_ROOT")
    if env_val:
        return Path(env_val).expanduser()
    sys_name = platform.system()
    if sys_name == "Windows":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "ChatCut" / "projects"
    if sys_name == "Darwin":
        return Path.home() / "Library" / "Application Support" / "ChatCut" / "projects"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "ChatCut" / "projects"


def get_chatcut_mcp_cmd() -> list[str]:
    env_val = os.environ.get("CHATCUT_MCP_CMD", "").strip()
    if env_val:
        if env_val.startswith("["):
            parsed = json.loads(env_val)
            if isinstance(parsed, list) and all(isinstance(x, str) for x in parsed):
                return parsed
        p = Path(env_val).expanduser()
        if platform.system() == "Windows" and p.suffix.lower() in (".cmd", ".bat"):
            return ["cmd.exe", "/c", str(p)]
        return shlex.split(env_val, posix=(platform.system() != "Windows"))

    if platform.system() == "Windows":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        cmd_file = base / "ChatCut" / "chatcut-mcp.cmd"
        return ["cmd.exe", "/c", str(cmd_file)]

    which_cmd = shutil.which("chatcut-mcp")
    if which_cmd:
        return [which_cmd]
    if platform.system() == "Darwin":
        mac_bin = Path.home() / "Library" / "Application Support" / "ChatCut" / "chatcut-mcp"
        if mac_bin.exists():
            return [str(mac_bin)]
    return ["chatcut-mcp"]


def get_ffmpeg_bin() -> str:
    env_val = os.environ.get("FFMPEG_BIN", "").strip()
    if env_val:
        return env_val
    return shutil.which("ffmpeg") or "ffmpeg"


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def project_dir(project_id: str) -> Path:
    return get_chatcut_projects_root() / project_id / "project.chatcutproject"


def resolve_timeline_uuid(project_id: str, id_or_prefix: str) -> str:
    """Resolve full timeline UUID from either a full UUID or a unique hex prefix."""
    tl_dir = project_dir(project_id) / "timelines"
    target = id_or_prefix.replace("-", "").lower()
    matches = [
        f.stem
        for f in tl_dir.glob("*.json")
        if f.stem.replace("-", "").lower().startswith(target)
    ]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(f"No timeline matching '{id_or_prefix}' in {tl_dir}")
    raise ValueError(f"Ambiguous timeline prefix '{id_or_prefix}': {matches}")


def normalize_media_path(path: str | Path) -> str:
    norm = os.path.normpath(str(path))
    return norm.lower() if platform.system() == "Windows" else norm


def _register_asset_key(
    by_key: dict[str, dict[str, Any]], key: str, info: dict[str, Any]
) -> None:
    existing = by_key.get(key)
    if existing is None:
        by_key[key] = info
    elif existing.get("__ambiguous__"):
        if info["assetId"] not in [c["assetId"] for c in existing["candidates"]]:
            existing["candidates"].append(info)
    elif existing.get("assetId") != info["assetId"]:
        by_key[key] = {"__ambiguous__": True, "candidates": [existing, info]}


def map_project_video_assets(project_id: str) -> dict[str, dict[str, Any]]:
    """Index project video assets by assetId, normalized path, stem, and 4-char suffix (flagging collisions)."""
    adir = project_dir(project_id) / "assets" / "video"
    by_key: dict[str, dict[str, Any]] = {}
    if not adir.exists():
        return by_key
    for f in sorted(adir.glob("*.json")):
        data = read_json(f)
        p = str(data.get("path", ""))
        info = {
            "assetId": f.stem,
            "path": p,
            "name": Path(p).name if p else f.stem,
            "sizeBytes": data.get("sizeBytes"),
            "hasAudio": data.get("hasAudio"),
        }
        _register_asset_key(by_key, f.stem, info)
        if p:
            _register_asset_key(by_key, normalize_media_path(p), info)
            stem = Path(p).stem
            _register_asset_key(by_key, stem, info)
            if len(stem) >= 4:
                _register_asset_key(by_key, stem[-4:], info)
    return by_key


def resolve_video_asset(
    assets: dict[str, dict[str, Any]],
    *,
    asset_id: str | None = None,
    source_path: str | None = None,
    short_id: str | None = None,
) -> dict[str, Any] | None:
    """Resolve a unique video asset; raise ValueError on ambiguous short key collisions."""
    candidates_order: list[tuple[str, str]] = []
    if asset_id:
        candidates_order.append(("asset_id", str(asset_id)))
    if source_path:
        candidates_order.append(("source_path", normalize_media_path(source_path)))
    if short_id:
        candidates_order.append(("id", str(short_id)))
    for kind, key in candidates_order:
        hit = assets.get(key)
        if hit is None:
            continue
        if hit.get("__ambiguous__"):
            paths = [c.get("path") or c.get("assetId") for c in hit.get("candidates", [])]
            raise ValueError(
                f"Ambiguous video asset {kind}={key!r} matches multiple project assets: {paths}. "
                "Specify explicit source_path or asset_id in plan.json."
            )
        return hit
    return None


class ChatCutMcpClient:
    """Persistent JSON-RPC stdio client for ChatCut Desktop MCP."""

    def __init__(self, client_name: str = "ai-video-edit-kit"):
        self.client_name = client_name
        self.proc: subprocess.Popen[bytes] | None = None
        self.req_id = 0

    def __enter__(self) -> "ChatCutMcpClient":
        env = os.environ.copy()
        env.setdefault("CHATCUT_MCP_CLIENT", self.client_name)
        self.proc = subprocess.Popen(
            get_chatcut_mcp_cmd(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            bufsize=0,
        )
        self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": "1.0.0"},
            },
        )
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def send(self, msg: dict[str, Any]) -> None:
        assert self.proc and self.proc.stdin
        self.proc.stdin.write(
            (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        )
        self.proc.stdin.flush()

    def recv(self) -> dict[str, Any]:
        assert self.proc and self.proc.stdout and self.proc.stderr
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"EOF from ChatCut MCP server.\nstderr:\n{err}")
            text = line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                continue

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self.req_id += 1
        rid = self.req_id
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)
        while True:
            resp = self.recv()
            if resp.get("id") == rid:
                return resp

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        resp = self.request("tools/call", {"name": name, "arguments": arguments})
        if "error" in resp:
            raise RuntimeError(f"MCP tool '{name}' JSON-RPC error: {resp['error']}")
        res = resp["result"]
        if res.get("isError"):
            raise RuntimeError(f"MCP tool '{name}' returned error: {res}")
        texts = [
            c["text"]
            for c in res.get("content", [])
            if c.get("type") == "text"
            and "<memory>" not in c.get("text", "")
            and "<assets>" not in c.get("text", "")
        ]
        images = [c for c in res.get("content", []) if c.get("type") == "image"]
        return {"raw": res, "texts": texts, "images": images}

    def close(self) -> None:
        if not self.proc:
            return
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        except Exception:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.proc = None
