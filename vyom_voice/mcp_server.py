"""Zero-dependency JSON-RPC 2.0 MCP stdio server for AI coding agents."""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, Optional

from . import __version__
from .downloader import directory_size_mb
from .engine import VoiceEngine
from .expressive import VALID_STYLES
from .voices import (
    PUNJABI_SCRIPT_RULE,
    get_voice_dir,
    is_voice_installed,
    list_all_voices,
)

PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "speak",
        "description": (
            "Speak text aloud offline in Hindi, Punjabi, or English using vyom-voice "
            "(auto-detects script when voice='auto'). IMPORTANT: "
            + PUNJABI_SCRIPT_RULE
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": (
                        "Text to speak. For Punjabi voices (diljot-vyom / simrat-vyom), "
                        "MUST be pure Punjabi written in Gurmukhi script (NOT Devanagari or Romanized)."
                    ),
                },
                "voice": {
                    "type": "string",
                    "description": (
                        "Voice ID or alias: 'auto' (default), 'deep-vyom' (HI male), "
                        "'deepanshi-vyom' (HI female), 'veer-vyom' (HI male alt), "
                        "'diljot-vyom' (PA male), 'simrat-vyom' (PA female), "
                        "'emma-vyom' (EN female), 'jack-vyom' (EN male)."
                    ),
                    "default": "auto",
                },
                "speed": {
                    "type": "number",
                    "description": "Speech speed between 0.5 and 2.0 (omit to use style default; 1.18 for natural).",
                },
                "style": {
                    "type": "string",
                    "enum": list(VALID_STYLES),
                    "description": (
                        "Delivery style (DSP + VITS pacing/warmth presets). Use 'auto' to let "
                        "vyom-voice's zero-bloat Auto-Director pick from script mood, or specify "
                        "'natural' (default), 'motivational', 'bollywood_dramatic', 'bold_reel', "
                        "'sad', 'warm', 'conversational', 'dramatic', or 'neutral'."
                    ),
                    "default": "natural",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "synthesize_wav",
        "description": (
            "Synthesize offline Hindi, Punjabi, or English speech to a local .wav file. "
            "IMPORTANT: " + PUNJABI_SCRIPT_RULE
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": (
                        "Text to convert to speech. For Punjabi voices, supply pure "
                        "Gurmukhi Punjabi script only."
                    ),
                },
                "output_path": {
                    "type": "string",
                    "description": "Destination .wav file path.",
                },
                "voice": {"type": "string", "default": "auto"},
                "speed": {
                    "type": "number",
                    "description": "Optional speech speed (0.5 to 2.0). Omit to use the selected style's default pace.",
                },
                "style": {
                    "type": "string",
                    "enum": list(VALID_STYLES),
                    "description": (
                        "Delivery style: 'auto' (Auto-Director from script), 'natural' (default), "
                        "'motivational', 'bollywood_dramatic', 'bold_reel', 'sad', 'warm', "
                        "'conversational', 'dramatic', or 'neutral'."
                    ),
                    "default": "natural",
                },
            },
            "required": ["text", "output_path"],
        },
    },
    {
        "name": "list_voices",
        "description": "List available preset and custom drop-in voices and install status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "unload_model",
        "description": "Immediately unload the cached TTS model to free RAM.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _text_result(text: str, is_error: bool = False) -> Dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def handle_tool_call(
    engine: VoiceEngine, name: str, arguments: Dict[str, Any]
) -> Dict[str, Any]:
    try:
        if name == "speak":
            text = str(arguments.get("text", ""))
            voice = str(arguments.get("voice", "auto"))
            raw_speed = arguments.get("speed")
            speed = None if raw_speed is None else float(raw_speed)
            style = str(arguments.get("style", "natural"))
            sr, used_voice = engine.speak(text, voice=voice, speed=speed, style=style)
            eff = engine.status().get("last_style") or style
            style_note = f"auto->{eff}" if style.strip().lower() == "auto" else eff
            return _text_result(
                f"Spoke {len(text.strip())} chars using voice '{used_voice}' ({sr} Hz, style={style_note})."
            )

        if name == "synthesize_wav":
            text = str(arguments.get("text", ""))
            output_path = str(arguments.get("output_path", "")).strip()
            if not output_path:
                return _text_result("output_path is required.", is_error=True)
            voice = str(arguments.get("voice", "auto"))
            raw_speed = arguments.get("speed")
            speed = None if raw_speed is None else float(raw_speed)
            style = str(arguments.get("style", "natural"))
            out, sr, used_voice = engine.save_wav(
                text, output_path, voice=voice, speed=speed, style=style
            )
            eff = engine.status().get("last_style") or style
            style_note = f"auto->{eff}" if style.strip().lower() == "auto" else eff
            return _text_result(
                f"Saved WAV to '{out}' using voice '{used_voice}' ({sr} Hz, style={style_note})."
            )

        if name == "list_voices":
            items = []
            for spec in list_all_voices(engine.models_dir):
                vdir = get_voice_dir(spec.id, engine.models_dir)
                installed = is_voice_installed(spec, engine.models_dir)
                items.append(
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
            return _text_result(json.dumps({"voices": items}, ensure_ascii=False, indent=2))

        if name == "unload_model":
            freed = engine.unload()
            msg = "Model unloaded from RAM." if freed else "No model was loaded."
            return _text_result(msg)

        return _text_result(f"Unknown tool: {name}", is_error=True)
    except Exception as exc:
        return _text_result(f"Error: {exc}", is_error=True)


def handle_request(engine: VoiceEngine, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC 2.0 message; return None for notifications."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if "id" not in msg or msg_id is None:
        return None

    if method == "initialize":
        client_version = params.get("protocolVersion") or PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": client_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "vyom-voice", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": "arguments must be an object"},
            }
        result = handle_tool_call(engine, tool_name, args)
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(engine: VoiceEngine) -> None:
    """Run the MCP server loop over stdin/stdout."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    try:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
                if not isinstance(msg, dict):
                    raise ValueError("JSON-RPC payload must be an object.")
            except Exception as exc:
                err = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                }
                sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue

            resp = handle_request(engine, msg)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        engine.unload()
