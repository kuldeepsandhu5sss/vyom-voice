"""Zero-dependency stdlib OpenAI-compatible HTTP server (/v1/audio/speech)."""

from __future__ import annotations

import hmac
import ipaddress
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional

from . import __version__
from .downloader import directory_size_mb
from .engine import VoiceEngine
from .voices import VOICE_ALIASES, get_voice_dir, is_voice_installed, list_all_voices

MAX_BODY_BYTES = 64 * 1024


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def create_server(
    engine: VoiceEngine,
    host: str = "127.0.0.1",
    port: int = 3900,
    api_key: Optional[str] = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer serving OpenAI-compatible TTS."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            sys.stderr.write(f"[vyom-voice] {self.address_string()} - {format % args}\n")

        def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if not api_key:
                return True
            auth = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not auth.startswith(prefix):
                return False
            token = auth[len(prefix) :].strip()
            return hmac.compare_digest(token, api_key)

        def do_GET(self) -> None:
            if self.path == "/health":
                data = {"status": "ok", "version": __version__}
                data.update(engine.status())
                self._send_json(200, data)
                return

            if not self._authorized():
                self._send_json(401, {"error": {"message": "Unauthorized"}})
                return

            if self.path == "/v1/models":
                self._send_json(
                    200,
                    {
                        "object": "list",
                        "data": [
                            {
                                "id": "vyom-voice-piper",
                                "object": "model",
                                "owned_by": "vyom-voice",
                            }
                        ],
                    },
                )
                return

            if self.path == "/v1/voices":
                voices = []
                for spec in list_all_voices(engine.models_dir):
                    vdir = get_voice_dir(spec.id, engine.models_dir)
                    installed = is_voice_installed(spec, engine.models_dir)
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
                self._send_json(200, {"voices": voices, "aliases": VOICE_ALIASES})
                return

            self._send_json(404, {"error": {"message": "Not found"}})

        def do_POST(self) -> None:
            if not self._authorized():
                self._send_json(401, {"error": {"message": "Unauthorized"}})
                return

            if self.path != "/v1/audio/speech":
                self._send_json(404, {"error": {"message": "Not found"}})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": {"message": "Invalid Content-Length"}})
                return

            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(
                    413 if length > MAX_BODY_BYTES else 400,
                    {
                        "error": {
                            "message": f"Request body must be between 1 and {MAX_BODY_BYTES} bytes."
                        }
                    },
                )
                return

            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object.")
            except Exception as exc:
                self._send_json(400, {"error": {"message": f"Invalid JSON: {exc}"}})
                return

            fmt = str(payload.get("response_format", "wav")).lower()
            if fmt != "wav":
                self._send_json(
                    400,
                    {
                        "error": {
                            "message": "Only response_format='wav' is supported (no ffmpeg bloat)."
                        }
                    },
                )
                return

            text = str(payload.get("input", ""))
            voice = str(payload.get("voice", "auto"))
            style = str(payload.get("style", "natural"))
            try:
                raw_speed = payload.get("speed")
                speed = None if raw_speed is None else float(raw_speed)
                wav_bytes, sr, used_voice = engine.synthesize(
                    text, voice=voice, speed=speed, style=style
                )
            except FileNotFoundError as exc:
                self._send_json(404, {"error": {"message": str(exc)}})
                return
            except ValueError as exc:
                self._send_json(400, {"error": {"message": str(exc)}})
                return
            except Exception as exc:
                self._send_json(500, {"error": {"message": str(exc)}})
                return

            eff_style = engine.status().get("last_style") or style
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav_bytes)))
            self.send_header("X-Vyom-Voice", used_voice)
            self.send_header("X-Vyom-Sample-Rate", str(sr))
            self.send_header("X-Vyom-Style", eff_style)
            self.end_headers()
            self.wfile.write(wav_bytes)

    return ThreadingHTTPServer((host, port), Handler)


def serve_http(
    engine: VoiceEngine,
    host: str = "127.0.0.1",
    port: int = 3900,
    api_key: Optional[str] = None,
) -> None:
    if not _is_loopback(host) and not api_key:
        sys.stderr.write(
            "[vyom-voice] WARNING: Binding to non-loopback address without "
            "--api-key / VYOM_VOICE_API_KEY exposes this endpoint without auth.\n"
        )
    server = create_server(engine, host=host, port=port, api_key=api_key)
    sys.stderr.write(
        f"[vyom-voice] Listening on http://{host}:{port} "
        f"(OpenAI endpoint: POST /v1/audio/speech)\n"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        engine.unload()
