"""One-command zero-bloat MCP setup for AI coding agents (CodeVyom, Claude Code,
OpenCode, Antigravity / Antigravity IDE, Codex CLI, Cursor, Windsurf, VS Code).

Safely merges `vyom-voice` into existing config files without deleting other MCP servers,
creates a `.bak` backup before overwriting an existing file, and always resolves a working
executable path (works even inside a virtualenv not added to global PATH).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

SUPPORTED_CLIENTS = (
    "codevyom",
    "claude-code",
    "opencode",
    "antigravity",
    "antigravity-ide",
    "codex",
    "cursor",
    "windsurf",
    "vscode",
)


@dataclass(frozen=True)
class SetupResult:
    client: str
    path: Path
    action: str  # "wrote" | "merged" | "updated" | "dry-run" | "unchanged"
    content: str
    backup_path: Optional[Path] = None
    note: str = ""


def resolve_mcp_invocation(explicit_cmd: Optional[str] = None) -> Tuple[str, List[str]]:
    """Return (command, args) that reliably launches `vyom-voice mcp`."""
    if explicit_cmd:
        return explicit_cmd, ["mcp"]
    exe = shutil.which("vyom-voice")
    if exe:
        return str(Path(exe).resolve()), ["mcp"]
    # Check right next to the active Python interpreter (venv Scripts/ or bin/)
    py_path = Path(sys.executable).resolve()
    for candidate_name in ("vyom-voice.exe", "vyom-voice"):
        sibling = py_path.parent / candidate_name
        if sibling.is_file():
            return str(sibling), ["mcp"]
    # Guaranteed fallback via vyom_voice/__main__.py
    return str(py_path), ["-m", "vyom_voice", "mcp"]


def _client_target_path(client: str, home: Path, cwd: Path) -> Path:
    if client == "codevyom":
        return home / ".codevyom" / "mcp.json"
    if client == "claude-code":
        return home / ".claude.json"
    if client == "opencode":
        return home / ".config" / "opencode" / "opencode.json"
    if client in ("antigravity", "antigravity-ide"):
        return home / ".gemini" / "config" / "mcp_config.json"
    if client == "codex":
        return home / ".codex" / "config.toml"
    if client == "cursor":
        return home / ".cursor" / "mcp.json"
    if client == "windsurf":
        return home / ".codeium" / "windsurf" / "mcp_config.json"
    if client == "vscode":
        return cwd / ".vscode" / "mcp.json"
    raise ValueError(
        f"Unknown client {client!r}. Valid clients: {', '.join(SUPPORTED_CLIENTS)}, auto, all"
    )


def _client_entry_json(client: str, cmd: str, args: List[str]) -> Tuple[str, Dict[str, Any]]:
    if client == "opencode":
        return "mcp", {
            "type": "local",
            "command": [cmd, *args],
            "enabled": True,
        }
    if client == "vscode":
        return "servers", {
            "type": "stdio",
            "command": cmd,
            "args": args,
        }
    return "mcpServers", {
        "command": cmd,
        "args": args,
    }


def _client_note(client: str) -> str:
    if client == "codevyom":
        return (
            "OpenAI HTTP API also ready: `vyom-voice serve --host 127.0.0.1 --port 3900` "
            "(POST /v1/audio/speech)."
        )
    if client == "claude-code":
        return (
            "Optional Stop hook template: examples/claude-code.json "
            "(auto-speaks finished replies)."
        )
    if client in ("antigravity", "antigravity-ide"):
        return "Inspect active tools via Additional Options (...) > MCP Servers."
    if client == "vscode":
        return "Workspace-local .vscode/mcp.json written for VS Code / Copilot."
    return ""


def _toml_quote(val: str) -> str:
    return json.dumps(val, ensure_ascii=False)


def _render_codex_block(cmd: str, args: List[str]) -> str:
    args_toml = ", ".join(_toml_quote(a) for a in args)
    return (
        "[mcp_servers.vyom-voice]\n"
        f"command = {_toml_quote(cmd)}\n"
        f"args = [{args_toml}]\n"
    )


def _merge_codex_toml(existing: str, block: str) -> str:
    pattern = re.compile(
        r"(?ms)^\[mcp_servers\.vyom-voice\]\s*\n.*?(?=^\[|\Z)"
    )
    if pattern.search(existing):
        return pattern.sub(block, existing, count=1)
    sep = "" if (not existing or existing.endswith("\n\n")) else ("\n" if existing.endswith("\n") else "\n\n")
    return existing + sep + block


def detect_installed_clients(home: Optional[Path] = None) -> List[str]:
    """Detect AI coding clients that already have config files/dirs on this machine."""
    base = (home or Path.home()).resolve()
    checks = [
        ("codevyom", base / ".codevyom"),
        ("claude-code", base / ".claude.json"),
        ("claude-code", base / ".claude"),
        ("opencode", base / ".config" / "opencode"),
        ("antigravity", base / ".gemini" / "config"),
        ("codex", base / ".codex"),
        ("cursor", base / ".cursor"),
        ("windsurf", base / ".codeium" / "windsurf"),
    ]
    found: List[str] = []
    for client, marker in checks:
        if marker.exists() and client not in found:
            found.append(client)
    return found


def render_client_snippet(
    client: str, command: Optional[str] = None
) -> str:
    """Return a ready-to-copy JSON or TOML configuration snippet for client."""
    norm = client.strip().lower()
    if norm not in SUPPORTED_CLIENTS:
        raise ValueError(
            f"Unknown client {client!r}. Valid clients: {', '.join(SUPPORTED_CLIENTS)}"
        )
    cmd, args = resolve_mcp_invocation(command)
    if norm == "codex":
        return _render_codex_block(cmd, args)
    root_key, entry = _client_entry_json(norm, cmd, args)
    return json.dumps({root_key: {"vyom-voice": entry}}, indent=2, ensure_ascii=False) + "\n"


def _write_with_backup(path: Path, text: str) -> Optional[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup: Optional[Path] = None
    if path.exists():
        backup = path.with_suffix(path.suffix + ".vyom-voice.bak")
        shutil.copy2(path, backup)
    path.write_text(text, encoding="utf-8")
    return backup


def setup_client(
    client: str,
    *,
    home: Optional[Path] = None,
    cwd: Optional[Path] = None,
    command: Optional[str] = None,
    dry_run: bool = False,
) -> SetupResult:
    """Safely configure one AI coding client to launch `vyom-voice mcp`."""
    norm = client.strip().lower()
    base_home = (home or Path.home()).resolve()
    base_cwd = (cwd or Path.cwd()).resolve()
    target = _client_target_path(norm, base_home, base_cwd)
    cmd, args = resolve_mcp_invocation(command)
    note = _client_note(norm)

    if norm == "codex":
        block = _render_codex_block(cmd, args)
        if target.exists():
            existing = target.read_text(encoding="utf-8")
            updated = _merge_codex_toml(existing, block)
            if updated == existing:
                return SetupResult(norm, target, "unchanged", block, note=note)
            action = "updated" if "[mcp_servers.vyom-voice]" in existing else "merged"
        else:
            updated = block
            action = "wrote"
        if dry_run:
            return SetupResult(norm, target, "dry-run", updated, note=note)
        backup = _write_with_backup(target, updated)
        return SetupResult(norm, target, action, block, backup_path=backup, note=note)

    root_key, entry = _client_entry_json(norm, cmd, args)
    if target.exists():
        raw = target.read_text(encoding="utf-8").strip()
        if raw:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError(f"Expected JSON object in {target}")
        else:
            data = {}
        existing_section = data.get(root_key)
        if existing_section is None:
            data[root_key] = {}
        elif not isinstance(existing_section, dict):
            raise ValueError(f"Expected JSON object for key {root_key!r} in {target}")
        already = data[root_key].get("vyom-voice")
        data[root_key]["vyom-voice"] = entry
        serialized = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        if already == entry:
            return SetupResult(norm, target, "unchanged", serialized, note=note)
        action = "updated" if already is not None else "merged"
    else:
        data = {root_key: {"vyom-voice": entry}}
        serialized = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        action = "wrote"

    if dry_run:
        return SetupResult(norm, target, "dry-run", serialized, note=note)
    backup = _write_with_backup(target, serialized)
    return SetupResult(norm, target, action, serialized, backup_path=backup, note=note)


def setup_targets(
    targets: List[str],
    *,
    home: Optional[Path] = None,
    cwd: Optional[Path] = None,
    command: Optional[str] = None,
    dry_run: bool = False,
    log: Optional[Callable[[str], None]] = None,
) -> List[SetupResult]:
    """Resolve 'auto', 'all', or explicit client names and configure them cleanly."""
    emit = log or (lambda msg: None)
    base_home = (home or Path.home()).resolve()
    raw_list = [t.strip().lower() for t in targets if t.strip()]
    if not raw_list:
        raw_list = ["auto"]

    resolved: List[str] = []
    seen = set()
    for item in raw_list:
        if item == "auto":
            detected = detect_installed_clients(base_home)
            # Always include codevyom if nothing was detected so users get a usable starting config.
            if not detected:
                detected = ["codevyom"]
            for c in detected:
                if c not in seen:
                    seen.add(c)
                    resolved.append(c)
        elif item == "all":
            # Global user-level configs only (vscode is workspace-local; antigravity-ide shares antigravity's file).
            for c in SUPPORTED_CLIENTS:
                if c in ("vscode", "antigravity-ide"):
                    continue
                if c not in seen:
                    seen.add(c)
                    resolved.append(c)
        else:
            if item not in SUPPORTED_CLIENTS:
                raise ValueError(
                    f"Unknown client {item!r}. Valid clients: {', '.join(SUPPORTED_CLIENTS)}, auto, all"
                )
            # antigravity and antigravity-ide share ~/.gemini/config/mcp_config.json
            dedupe_key = "antigravity" if item in ("antigravity", "antigravity-ide") else item
            if dedupe_key not in seen:
                seen.add(dedupe_key)
                resolved.append(item)

    results: List[SetupResult] = []
    for client in resolved:
        res = setup_client(
            client, home=base_home, cwd=cwd, command=command, dry_run=dry_run
        )
        results.append(res)
        tag = res.action.upper()
        emit(f"[{tag}] {res.client}: {res.path}")
        if res.backup_path:
            emit(f"  backup: {res.backup_path}")
        if res.note:
            emit(f"  note:   {res.note}")
    return results
