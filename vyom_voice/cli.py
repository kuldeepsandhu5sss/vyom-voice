"""Command-line interface for vyom-voice."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .downloader import directory_size_mb, download_voice, remove_voice
from .engine import VoiceEngine, clean_for_speech, detect_audio_player
from .expressive import VALID_STYLES
from .http_server import serve_http
from .mcp_server import serve_stdio
from .voices import (
    PRESET_VOICES,
    get_models_dir,
    get_voice_dir,
    is_voice_installed,
    list_all_voices,
)


def _extract_hook_text(raw: str) -> str:
    """Extract spoken summary text from agent hook JSON or plain stdin."""
    stripped = raw.strip()
    if not stripped:
        return ""
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            return stripped
        if isinstance(data, dict):
            for key in ("last_assistant_message", "message", "text", "summary", "content"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            return ""
    return stripped


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vyom-voice",
        description="Ultra-tiny offline Hindi + English TTS for AI coding agents.",
    )
    parser.add_argument("--version", action="version", version=f"vyom-voice {__version__}")
    parser.add_argument(
        "--models-dir",
        default=None,
        help="Override models directory (default: VYOM_VOICE_MODELS_DIR or ./models).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_speak = sub.add_parser("speak", help="Speak text aloud immediately.")
    p_speak.add_argument("text", help="Text to speak (Hindi or English).")
    p_speak.add_argument("--voice", default="auto", help="Voice ID, alias, or 'auto'.")
    p_speak.add_argument("--speed", type=float, default=None, help="Speed (0.5 to 2.0; default auto per style, 1.18 for natural).")
    p_speak.add_argument(
        "--style",
        choices=VALID_STYLES,
        default="natural",
        help="Delivery style: natural (default), auto (Auto-Director), motivational, bollywood_dramatic, bold_reel, sad, warm, conversational, dramatic, or neutral.",
    )

    p_save = sub.add_parser("save", help="Synthesize speech to a WAV file.")
    p_save.add_argument("text", help="Text to synthesize.")
    p_save.add_argument("-o", "--output", required=True, help="Output .wav path.")
    p_save.add_argument("--voice", default="auto", help="Voice ID, alias, or 'auto'.")
    p_save.add_argument("--speed", type=float, default=None, help="Speed (0.5 to 2.0; default auto per style, 1.18 for natural).")
    p_save.add_argument(
        "--style",
        choices=VALID_STYLES,
        default="natural",
        help="Delivery style: natural (default), auto (Auto-Director), motivational, bollywood_dramatic, bold_reel, sad, warm, conversational, dramatic, or neutral.",
    )

    p_list = sub.add_parser("list", help="List preset and custom drop-in voices.")
    p_list.add_argument("--json", action="store_true", help="Output machine-readable JSON for AI agents.")

    p_dl = sub.add_parser("download", help="Download ready-to-use Piper voice models.")
    p_dl.add_argument(
        "voices",
        nargs="*",
        help="Voice IDs to download (default: 2 Hindi + 2 English core voices).",
    )
    p_dl.add_argument("--all", action="store_true", help="Download all preset voices.")
    p_dl.add_argument("--force", action="store_true", help="Re-download even if installed.")

    p_rm = sub.add_parser("remove", help="Remove an installed voice directory.")
    p_rm.add_argument("voice", help="Voice ID to delete.")

    p_mcp = sub.add_parser("mcp", help="Run zero-dependency MCP server over stdio.")
    p_mcp.add_argument("--idle-seconds", type=float, default=None)
    p_mcp.add_argument("--threads", type=int, default=None)

    p_srv = sub.add_parser("serve", help="Run OpenAI-compatible HTTP API (/v1/audio/speech).")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=3900)
    p_srv.add_argument("--api-key", default=os.environ.get("VYOM_VOICE_API_KEY"))
    p_srv.add_argument("--idle-seconds", type=float, default=None)
    p_srv.add_argument("--threads", type=int, default=None)

    p_hook = sub.add_parser(
        "hook", help="Read agent hook JSON/text from stdin, clean markdown, and speak."
    )
    p_hook.add_argument("--voice", default="auto")
    p_hook.add_argument("--speed", type=float, default=None)
    p_hook.add_argument(
        "--style",
        choices=VALID_STYLES,
        default="natural",
    )
    p_hook.add_argument("--max-chars", type=int, default=280)

    p_setup = sub.add_parser(
        "setup",
        help="Auto-configure MCP for CodeVyom, Claude Code, OpenCode, Antigravity, Codex, Cursor, Windsurf, or VS Code.",
    )
    p_setup.add_argument(
        "clients",
        nargs="*",
        help=(
            "Targets: auto (default), all, or any of: codevyom, claude-code, opencode, "
            "antigravity, antigravity-ide, codex, cursor, windsurf, vscode."
        ),
    )
    p_setup.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview config paths/changes without writing files.",
    )
    p_setup.add_argument(
        "--print",
        dest="print_snippet",
        action="store_true",
        help="Print ready-to-copy JSON/TOML config for the requested client(s) to stdout.",
    )
    p_setup.add_argument(
        "--command",
        dest="mcp_command",
        default=None,
        help="Override vyom-voice executable path written into client configs.",
    )

    sub.add_parser("doctor", help="Check runtime, audio player, and installed models.")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    models_dir = get_models_dir(args.models_dir)

    try:
        if args.command == "speak":
            engine = VoiceEngine(models_dir=models_dir, idle_seconds=0)
            sr, used = engine.speak(
                args.text, voice=args.voice, speed=args.speed, style=args.style
            )
            eff = engine.status().get("last_style") or args.style
            style_note = f"auto->{eff}" if args.style == "auto" else eff
            engine.unload()
            print(f"Spoke using {used} ({sr} Hz, style={style_note})")
            return 0

        if args.command == "save":
            engine = VoiceEngine(models_dir=models_dir, idle_seconds=0)
            out, sr, used = engine.save_wav(
                args.text,
                args.output,
                voice=args.voice,
                speed=args.speed,
                style=args.style,
            )
            eff = engine.status().get("last_style") or args.style
            style_note = f"auto->{eff}" if args.style == "auto" else eff
            engine.unload()
            print(f"Saved {out} using {used} ({sr} Hz, style={style_note})")
            return 0

        if args.command == "list":
            voices = []
            for spec in list_all_voices(models_dir):
                vdir = get_voice_dir(spec.id, models_dir)
                installed = is_voice_installed(spec, models_dir)
                voices.append(
                    {
                        "id": spec.id,
                        "name": spec.name,
                        "language": spec.language,
                        "gender": spec.gender,
                        "installed": installed,
                        "disk_mb": directory_size_mb(vdir) if installed else 0.0,
                        "custom": spec.custom,
                    }
                )
            if args.json:
                print(json.dumps({"models_dir": str(models_dir), "voices": voices}, ensure_ascii=False, indent=2))
                return 0
            print(f"Models dir: {models_dir}")
            print(f"{'ID':<16} {'LANG':<7} {'GENDER':<8} {'STATUS':<12} {'DISK':<9} NAME")
            for v in voices:
                status = "installed" if v["installed"] else "missing"
                disk = f"{v['disk_mb']:.1f} MB" if v["installed"] else "-"
                print(
                    f"{v['id']:<16} {v['language']:<7} {v['gender']:<8} "
                    f"{status:<12} {disk:<9} {v['name']}"
                )
            return 0

        if args.command == "download":
            if args.all:
                targets = list(PRESET_VOICES.keys())
            elif args.voices:
                targets = args.voices
            else:
                targets = [k for k, v in PRESET_VOICES.items() if v.default]
            for vid in targets:
                download_voice(vid, models_dir=models_dir, force=args.force, log=print)
            return 0

        if args.command == "remove":
            removed = remove_voice(args.voice, models_dir=models_dir)
            print(f"Removed {args.voice}" if removed else f"Voice {args.voice} not installed.")
            return 0

        if args.command == "mcp":
            engine = VoiceEngine(
                models_dir=models_dir,
                idle_seconds=args.idle_seconds,
                num_threads=args.threads,
            )
            serve_stdio(engine)
            return 0

        if args.command == "serve":
            engine = VoiceEngine(
                models_dir=models_dir,
                idle_seconds=args.idle_seconds,
                num_threads=args.threads,
            )
            serve_http(engine, host=args.host, port=args.port, api_key=args.api_key)
            return 0

        if args.command == "hook":
            if hasattr(sys.stdin, "reconfigure"):
                sys.stdin.reconfigure(encoding="utf-8")
            raw = sys.stdin.read()
            extracted = _extract_hook_text(raw)
            spoken = clean_for_speech(extracted, max_chars=args.max_chars)
            if not spoken:
                return 0
            engine = VoiceEngine(models_dir=models_dir, idle_seconds=0)
            engine.speak(spoken, voice=args.voice, speed=args.speed, style=args.style)
            engine.unload()
            return 0

        if args.command == "setup":
            from .setup_agents import render_client_snippet, setup_targets

            if args.print_snippet:
                targets = args.clients or ["codevyom"]
                for t in targets:
                    if t in ("auto", "all"):
                        raise ValueError("Use explicit client name(s) with --print.")
                    print(f"# {t}")
                    print(render_client_snippet(t, command=args.mcp_command))
                return 0
            results = setup_targets(
                args.clients,
                command=args.mcp_command,
                dry_run=args.dry_run,
                log=print,
            )
            if args.dry_run:
                for res in results:
                    print(f"--- {res.client} ({res.path}) ---")
                    print(res.content.rstrip())
            return 0

        if args.command == "doctor":
            print(f"vyom-voice: {__version__}")
            print(f"Python:     {sys.version.split()[0]} ({platform.system()} {platform.machine()})")
            print(f"Models dir: {models_dir}")
            print(f"Audio out:  {detect_audio_player()}")
            try:
                import sherpa_onnx

                ver = getattr(sherpa_onnx, "__version__", "installed")
                print(f"sherpa-onnx: {ver}")
                if str(ver).startswith("2."):
                    print(
                        "WARNING: sherpa-onnx 2.x removed built-in espeak-ng. "
                        "Install sherpa-onnx>=1.12.0,<2.0.0"
                    )
            except ImportError:
                print("sherpa-onnx: MISSING (run: pip install 'sherpa-onnx>=1.12.0,<2.0.0')")
            seen_dirs = set()
            installed_count = 0
            total_mb = 0.0
            for spec in list_all_voices(models_dir):
                if is_voice_installed(spec, models_dir):
                    installed_count += 1
                    vdir = get_voice_dir(spec.id, models_dir)
                    if vdir not in seen_dirs:
                        seen_dirs.add(vdir)
                        total_mb += directory_size_mb(vdir)
            print(f"Voices:     {installed_count} ready ({total_mb:.1f} MB total on disk)")
            return 0

    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
